"""Turning an uploaded file into passages that employees can find (AC-2, 3, 5, 17 and 20).

A document goes from `processing` to `ready` or `failed`. The worker takes it in one short
transaction and ends it in another. In between, while the file is loaded, read and embedded, no
transaction is open, and anybody may delete the document or retry it. So whatever is written at the
end depends on the mark that this attempt left (`claimed_at`), and on whether the person responsible
is still an administrator, both read after the last lock.
"""

import asyncio
import time
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import timedelta
from itertools import batched
from typing import Final, Protocol

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lavian.core import clock
from lavian.core.config import Settings
from lavian.db.engine import session_scope
from lavian.db.models import Document as DocumentRow
from lavian.identity.repository import is_active_admin
from lavian.knowledge import repository as repo
from lavian.knowledge.parsing.reader import ParsedDocument, Rejected, read_document
from lavian.knowledge.passages import PassageText, split_document, text_to_embed
from lavian.knowledge.queue import IngestionQueue
from lavian.knowledge.types import (
    RETRY_PERIOD,
    DocumentFormat,
    DocumentStatus,
    RejectReason,
    Scope,
)
from lavian.llm.embeddings import EmbeddingGateway, EmbeddingResult
from lavian.llm.gateway import LLMUnavailable
from lavian.llm.litellm_client import TRANSIENT_KINDS

EMBEDDING_BATCH: Final = 64
# `EMBEDDING_TIMEOUT_SECONDS` is for the few words of a question, while somebody waits.
EMBEDDING_BATCH_TIMEOUT_SECONDS: Final = 60
# Together longer than a minute, the period of most quotas.
EMBEDDING_RETRY_DELAYS: Final = (5, 15, 45)

# What counts as a page in a file that has none (Q5).
CHARS_PER_PAGE: Final = 3000
# For one file (B3). As an estimate, it equals the 3,000,000 characters that the reader allows.
MAX_PAGES: Final = 1000
# For one file too. A long text has fewer, unless it consists of tiny sections, whose vectors would
# not be ready in time, and cost the same again with every retry.
MAX_PASSAGES: Final = 10_000

# To record a failure once the time for the document is over.
FAILURE_TIMEOUT_SECONDS: Final = 30
# When a document that no worker has taken is sent to the queue again.
RESEND_AFTER: Final = timedelta(minutes=5)
# For all documents of one sweep. The next sweep starts again with the oldest one.
RESEND_TIMEOUT_SECONDS: Final = 10

log = structlog.get_logger()


class FileSource(Protocol):
    """Where the uploaded files are."""

    async def fetch(self, file_id: str) -> bytes:
        """Return the file, without storing it.

        Raises `Rejected` if the file is to blame, for example because it is too large. Any other
        error counts as a failure of the system, which an administrator can retry.
        """
        ...


@dataclass(frozen=True)
class ProcessingLimits:
    """When the work on one document ends, by whatever is left to end it."""

    # Applied by `DocumentIngestor.ingest`.
    timeout_seconds: int
    # Celery's, a safety net.
    soft_limit_seconds: int
    hard_limit_seconds: int
    # Counted from the start. The worker must have died.
    abandoned_after: timedelta


def processing_limits(settings: Settings) -> ProcessingLimits:
    timeout = settings.document_process_timeout_seconds
    return ProcessingLimits(
        timeout_seconds=timeout,
        soft_limit_seconds=timeout + 60,
        hard_limit_seconds=timeout + 120,
        abandoned_after=timedelta(seconds=timeout + 300),
    )


@dataclass(frozen=True)
class IngestOutcome:
    """How the work on a document ended, for the report to the person responsible."""

    document_id: int
    responsible_id: int
    title: str = field(repr=False)
    file_format: DocumentFormat
    scope: Scope
    # None if the document can be used now. After `ADMIN_REVOKED` it no longer exists.
    failure: RejectReason | None
    # After `SYSTEM`, unless the last attempt is longer than `RETRY_PERIOD` ago.
    can_retry: bool
    # The document that it has replaced, or would have.
    replaced_document_id: int | None
    # Pages, sheets or sections; None if there is nothing to count, or after a failure.
    unit_count: int | None = None
    # Pages whose text is only in a picture. The document is used without it.
    image_pages: tuple[int, ...] = ()
    # What it counts for in the limit of all documents, and how much of that was left. Both are
    # set after `CAPACITY`, the first one also for a document that can be used.
    page_units: int | None = None
    free_page_units: int | None = None


def count_page_units(document: ParsedDocument, file_format: DocumentFormat) -> int:
    """Return the number of pages, estimated from the length for formats without pages."""
    if file_format == DocumentFormat.PDF and document.unit_count is not None:
        return document.unit_count
    chars = sum(len(text) for _, text in document.sections)
    return -(-chars // CHARS_PER_PAGE)


async def embed_texts(gateway: EmbeddingGateway, texts: Sequence[str]) -> EmbeddingResult:
    """Return one vector per text. Raises `LLMUnavailable`, after some retries if they may help."""
    results = [await _embed_batch(gateway, batch) for batch in batched(texts, EMBEDDING_BATCH)]
    return EmbeddingResult(
        vectors=[vector for result in results for vector in result.vectors],
        model=results[0].model,
        tokens=sum(result.tokens for result in results),
    )


async def _embed_batch(gateway: EmbeddingGateway, texts: Sequence[str]) -> EmbeddingResult:
    for delay in EMBEDDING_RETRY_DELAYS:
        try:
            return await gateway.embed(texts, timeout_seconds=EMBEDDING_BATCH_TIMEOUT_SECONDS)
        except LLMUnavailable as error:
            # A wrong key or model is still wrong after a while.
            if error.kind not in TRANSIENT_KINDS:
                raise
        await asyncio.sleep(delay)
    return await gateway.embed(texts, timeout_seconds=EMBEDDING_BATCH_TIMEOUT_SECONDS)


class DocumentIngestor:
    """Processes documents, and cleans up after workers that did not get to the end."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        files: FileSource,
        gateway: EmbeddingGateway,
        queue: IngestionQueue,
        settings: Settings,
    ) -> None:
        self._sessions = sessions
        self._files = files
        self._gateway = gateway
        self._queue = queue
        self._settings = settings
        self._limits = processing_limits(settings)

    async def ingest(self, document_id: int) -> IngestOutcome | None:
        """Process the document and return what to report.

        None if there is nothing to report: the document is not waiting to be processed, or it was
        deleted or retried in the meantime, so that the result is of no use.

        Only an error of the database is raised, if it prevents even the failure from being
        recorded. `sweep` then sees to the document.
        """
        started = time.perf_counter()
        async with session_scope(self._sessions) as session:
            claimed = await repo.claim(session, document_id, clock.now())
            if claimed is None:
                return None
            allowed = await is_active_admin(session, claimed.responsible_id)
        passages: list[PassageText] = []
        try:
            if not allowed:
                raise Rejected(RejectReason.ADMIN_REVOKED)
            async with asyncio.timeout(self._limits.timeout_seconds):
                document = await self._read(claimed)
                passages = split_document(document, claimed.file_format)
                outcome = await self._complete(claimed, document, passages)
        except Rejected as rejected:
            outcome = await self._fail(claimed, rejected.reason)
        except Exception as error:
            # Before the failure is recorded, which may raise an error of its own.
            log.error("documents.ingest_error", document_id=document_id, exc_info=error)
            outcome = await self._fail(claimed, RejectReason.SYSTEM)
        if outcome is None:
            log.info("documents.discarded", document_id=document_id)
            return None
        latency_ms = round((time.perf_counter() - started) * 1000)
        _log_outcome(outcome, passages=len(passages) or None, latency_ms=latency_ms)
        return outcome

    async def _read(self, claimed: DocumentRow) -> ParsedDocument:
        if claimed.telegram_file_id is None:
            raise RuntimeError("a document in process has no file")
        data = await self._files.fetch(claimed.telegram_file_id)
        return await read_document(data, claimed.file_format, self._settings)

    async def _complete(
        self, claimed: DocumentRow, document: ParsedDocument, passages: Sequence[PassageText]
    ) -> IngestOutcome | None:
        """Embed and store the passages, and put the document in the place of the old one."""
        page_units = count_page_units(document, claimed.file_format)
        # Before anything is sent to the provider, which costs money.
        if page_units > MAX_PAGES or len(passages) > MAX_PASSAGES:
            raise Rejected(RejectReason.TOO_LONG)
        texts = [text_to_embed(claimed.title, passage) for passage in passages]
        embedding = await embed_texts(self._gateway, texts)

        async with session_scope(self._sessions) as session:
            row: DocumentRow | None
            if claimed.replaces_id is None:
                old, row = None, await repo.lock_document(session, claimed.id)
            else:
                old, row = await repo.lock_with_replacement(session, claimed.replaces_id)
            if row is None or not _is_same_attempt(row, claimed):
                return None
            used = await repo.lock_page_total(session, without=old.id if old else None)
            if not await is_active_admin(session, row.responsible_id):
                return await _end_failed(session, row, RejectReason.ADMIN_REVOKED)
            free = max(0, self._settings.documents_max_pages - used)
            if page_units > free:
                failed = await _end_failed(session, row, RejectReason.CAPACITY)
                return replace(failed, page_units=page_units, free_page_units=free)

            row.status = DocumentStatus.READY
            row.telegram_file_id = None
            row.unit_count = document.unit_count
            row.page_units = page_units
            row.embedding_model = embedding.model
            # Before the old document is deleted, which deletes whatever would replace it.
            row.replaces_id = None
            await session.flush()
            await repo.add_passages(session, row.id, passages, embedding.vectors)
            if old is not None:
                await repo.delete_document(session, old.id)
            return replace(
                _outcome(row, failure=None),
                replaced_document_id=claimed.replaces_id,
                unit_count=document.unit_count,
                image_pages=document.image_pages,
                page_units=page_units,
            )

    async def _fail(self, claimed: DocumentRow, reason: RejectReason) -> IngestOutcome | None:
        async with (
            asyncio.timeout(FAILURE_TIMEOUT_SECONDS),
            session_scope(self._sessions) as session,
        ):
            row = await repo.lock_document(session, claimed.id)
            if row is None or not _is_same_attempt(row, claimed):
                return None
            return await _end_failed(session, row, reason)

    async def sweep(self) -> list[IngestOutcome]:
        """Take care of documents that were forgotten, and return what to report.

        Documents that no worker has taken go to the queue again, those whose worker died fail, and
        those that failed longer than `RETRY_PERIOD` ago are deleted. This never waits for a worker
        or an administrator: it leaves out what they are changing.
        """
        now = clock.now()
        async with session_scope(self._sessions) as session:
            # First, so that a document does not fail and disappear at once.
            deleted = await repo.delete_old_failures(session, now - RETRY_PERIOD)
            abandoned = await repo.lock_abandoned(session, now - self._limits.abandoned_after)
            outcomes = [await _end_failed(session, row, RejectReason.SYSTEM) for row in abandoned]
            unclaimed = await repo.read_unclaimed(session, now - RESEND_AFTER)
        for document_id in deleted:
            log.info("documents.expired", document_id=document_id)
        for outcome in outcomes:
            _log_outcome(outcome)
        await self._resend(unclaimed)
        return outcomes

    async def _resend(self, document_ids: Sequence[int]) -> None:
        try:
            async with asyncio.timeout(RESEND_TIMEOUT_SECONDS):
                for document_id in document_ids:
                    await self._queue.enqueue(document_id)
        except Exception as error:
            # The others would most likely fail as well. The next sweep tries again.
            log.warning(
                "documents.enqueue_failed",
                document_id=document_id,
                error_type=type(error).__name__,
            )


def _is_same_attempt(row: DocumentRow, claimed: DocumentRow) -> bool:
    """Tell whether the document still waits for the end of the attempt that took it."""
    return (
        row.id == claimed.id
        and row.status == DocumentStatus.PROCESSING
        and row.claimed_at == claimed.claimed_at
    )


async def _end_failed(
    session: AsyncSession, row: DocumentRow, reason: RejectReason
) -> IngestOutcome:
    """Mark the locked document as failed, or delete it if its person is no administrator now.

    The document that it would have replaced stays as it is.
    """
    if not await is_active_admin(session, row.responsible_id):
        reason = RejectReason.ADMIN_REVOKED
    if reason == RejectReason.ADMIN_REVOKED:
        await repo.delete_document(session, row.id)
    else:
        row.status = DocumentStatus.FAILED
        row.failure = reason.value
    return _outcome(row, reason)


def _outcome(row: DocumentRow, failure: RejectReason | None) -> IngestOutcome:
    return IngestOutcome(
        document_id=row.id,
        responsible_id=row.responsible_id,
        title=row.title,
        file_format=row.file_format,
        scope=repo.scope_of(row),
        failure=failure,
        can_retry=repo.can_retry(row),
        replaced_document_id=row.replaces_id,
    )


def _log_outcome(
    outcome: IngestOutcome, *, passages: int | None = None, latency_ms: int | None = None
) -> None:
    outcome_log = log.bind(
        document_id=outcome.document_id,
        replaced_document_id=outcome.replaced_document_id,
        pages=outcome.page_units,
        passages=passages,
        reason=outcome.failure,
        latency_ms=latency_ms,
    )
    if outcome.failure:
        outcome_log.info("documents.failed")
    else:
        outcome_log.info("documents.ready")
