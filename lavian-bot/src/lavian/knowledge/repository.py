"""Queries on `documents` for administrators and for the worker.

The caller checks the rights and commits.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Final

from sqlalchemy import ColumnElement, Select, delete, exists, false, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from lavian.core import clock
from lavian.db.models import Document as DocumentRow
from lavian.db.models import DocumentPassage as PassageRow
from lavian.db.models import DocumentStatus, Role
from lavian.knowledge.passages import PassageText
from lavian.knowledge.types import RETRY_PERIOD, RejectReason, Scope

_MAX_BIGINT: Final = 2**63 - 1
# Any numbers that no other advisory lock in this database uses.
_COUNT_LOCK: Final = 2_002_015
_PAGES_LOCK: Final = 2_002_005


def scope_of(row: DocumentRow) -> Scope:
    return Scope(row.scope, tuple(row.department_ids), tuple(Role(role) for role in row.roles))


def can_retry(row: DocumentRow) -> bool:
    last_attempt = row.claimed_at or row.created_at
    return (
        row.status == DocumentStatus.FAILED
        and row.failure == RejectReason.SYSTEM
        and clock.now() - last_attempt <= RETRY_PERIOD
    )


def _has_id(document_id: int) -> ColumnElement[bool]:
    """IDs come from a button; the driver raises for one that is not a bigint."""
    return DocumentRow.id == document_id if 0 < document_id <= _MAX_BIGINT else false()


def _select_with_replacement() -> Select[DocumentRow, bool]:
    """Select each document, newest first, and whether another one would replace it."""
    replacement = aliased(DocumentRow)
    has_replacement = exists().where(replacement.replaces_id == DocumentRow.id)
    return select(DocumentRow, has_replacement).order_by(
        DocumentRow.created_at.desc(), DocumentRow.id.desc()
    )


async def _read(
    session: AsyncSession, statement: Select[DocumentRow, bool]
) -> list[tuple[DocumentRow, bool]]:
    rows = await session.execute(statement)
    return [(document, has_replacement) for document, has_replacement in rows]


async def read_document(session: AsyncSession, document_id: int) -> tuple[DocumentRow, bool] | None:
    found = await _read(session, _select_with_replacement().where(_has_id(document_id)))
    return found[0] if found else None


async def read_by_title(session: AsyncSession, title: str) -> list[tuple[DocumentRow, bool]]:
    same_title = func.lower(DocumentRow.title) == func.lower(title)
    return await _read(session, _select_with_replacement().where(same_title))


async def read_page(
    session: AsyncSession, offset: int, limit: int
) -> tuple[list[tuple[DocumentRow, bool]], int]:
    """Return one page and the number of documents on all pages."""
    page = await _read(session, _select_with_replacement().offset(offset).limit(limit))
    total = await session.scalar(select(func.count(DocumentRow.id)))
    return page, total or 0


async def lock_document(session: AsyncSession, document_id: int) -> DocumentRow | None:
    """Keep others from changing or deleting the document until the transaction ends.

    None if there is no such document, also if it disappears while this waits for its lock.
    """
    return await session.scalar(select(DocumentRow).where(_has_id(document_id)).with_for_update())


async def lock_with_replacement(
    session: AsyncSession, document_id: int
) -> tuple[DocumentRow | None, DocumentRow | None]:
    """Lock the document and then the one that would replace it, if any.

    Every transaction that needs both rows must lock them in this order, or two of them could
    wait for each other. It takes two statements: a single one would lock the rows in the order
    of its scan, and miss a replacement added by the transaction that it waited for.
    """
    document = await lock_document(session, document_id)
    if document is None:
        return None, None
    replacement = await session.scalar(
        select(DocumentRow).where(DocumentRow.replaces_id == document_id).with_for_update()
    )
    return document, replacement


async def lock_count(session: AsyncSession) -> int:
    """Return how many documents count towards the limit, which no replacement does.

    Whoever makes this number grow must call this first: one transaction at a time gets past
    it, and the next one waits until that one has ended. Documents must be locked before, never
    after, so that the one that got past it waits for nobody and there is no deadlock.
    """
    # In its own statement: the count sees only what was committed before it started.
    await session.execute(select(func.pg_advisory_xact_lock(_COUNT_LOCK)))
    total = await session.scalar(
        select(func.count(DocumentRow.id)).where(
            DocumentRow.status != DocumentStatus.FAILED, DocumentRow.replaces_id.is_(None)
        )
    )
    return total or 0


async def lock_page_total(session: AsyncSession, *, without: int | None) -> int:
    """Return how many pages the documents in use have, not counting the document `without`.

    Whoever adds pages must call this first. As with `lock_count`, documents must be locked
    before. The lock is another one, so that administrators need not wait while the passages of a
    long document are stored.
    """
    await session.execute(select(func.pg_advisory_xact_lock(_PAGES_LOCK)))
    total = await session.scalar(
        select(func.sum(DocumentRow.page_units)).where(
            DocumentRow.status == DocumentStatus.READY, DocumentRow.id.is_distinct_from(without)
        )
    )
    return total or 0


async def claim(session: AsyncSession, document_id: int, now: datetime) -> DocumentRow | None:
    """Mark the document as taken at `now`; None if there is nothing to do or somebody has it."""
    return await session.scalar(
        update(DocumentRow)
        .where(
            _has_id(document_id),
            DocumentRow.status == DocumentStatus.PROCESSING,
            DocumentRow.claimed_at.is_(None),
        )
        .values(claimed_at=now)
        .returning(DocumentRow)
    )


async def read_unclaimed(session: AsyncSession, created_before: datetime) -> Sequence[int]:
    """Return the documents that no worker has taken, oldest first."""
    ids = await session.scalars(
        select(DocumentRow.id)
        .where(
            DocumentRow.status == DocumentStatus.PROCESSING,
            DocumentRow.claimed_at.is_(None),
            DocumentRow.created_at < created_before,
        )
        .order_by(DocumentRow.created_at, DocumentRow.id)
    )
    return ids.all()


async def lock_abandoned(session: AsyncSession, claimed_before: datetime) -> Sequence[DocumentRow]:
    """Lock the documents that a worker took and never finished, except those locked by others."""
    rows = await session.scalars(
        select(DocumentRow)
        .where(
            DocumentRow.status == DocumentStatus.PROCESSING, DocumentRow.claimed_at < claimed_before
        )
        .order_by(DocumentRow.id)
        .with_for_update(skip_locked=True)
    )
    return rows.all()


async def delete_old_failures(session: AsyncSession, attempted_before: datetime) -> Sequence[int]:
    """Delete documents that failed long ago, except those locked by others. Return their IDs."""
    last_attempt = func.coalesce(DocumentRow.claimed_at, DocumentRow.created_at)
    old = (
        select(DocumentRow.id)
        .where(DocumentRow.status == DocumentStatus.FAILED, last_attempt < attempted_before)
        .with_for_update(skip_locked=True)
    )
    ids = (await session.scalars(old)).all()
    if ids:
        await session.execute(delete(DocumentRow).where(DocumentRow.id.in_(ids)))
    return ids


async def add_passages(
    session: AsyncSession,
    document_id: int,
    passages: Sequence[PassageText],
    vectors: Sequence[list[float]],
) -> None:
    """Store the passages, in this order, with the vector of each."""
    rows = [
        {
            "document_id": document_id,
            "ordinal": ordinal,
            "place_kind": passage.place.kind.value if passage.place else None,
            "place": passage.place.value if passage.place else None,
            "content": passage.content,
            "embedding": vector,
        }
        for ordinal, (passage, vector) in enumerate(zip(passages, vectors, strict=True), start=1)
    ]
    await session.execute(insert(PassageRow), rows)


async def delete_document(session: AsyncSession, document_id: int) -> None:
    """Delete the document. The database also deletes its passages and its replacement."""
    await session.execute(delete(DocumentRow).where(DocumentRow.id == document_id))
