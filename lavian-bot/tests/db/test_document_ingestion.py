"""From an uploaded file to a document in use, also while others change it (AC-2, 3, 5, 17, 20)."""

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import timedelta

import pytest
from alembic import command
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lavian.db.engine import create_engine, create_session_factory
from lavian.db.models import Document as DocumentRow
from lavian.db.models import DocumentPassage
from lavian.identity.types import EmployeeStatus, Role
from lavian.knowledge import ingestion
from lavian.knowledge.access import DocumentAccess
from lavian.knowledge.ingestion import DocumentIngestor, IngestOutcome
from lavian.knowledge.parsing.reader import ParsedDocument, Rejected
from lavian.knowledge.queue import InMemoryIngestionQueue
from lavian.knowledge.repository import lock_page_total
from lavian.knowledge.service import DocumentService
from lavian.knowledge.types import (
    Deletion,
    DocumentFormat,
    DocumentGone,
    DocumentScope,
    DocumentStatus,
    Place,
    PlaceKind,
    RejectReason,
    Scope,
)
from lavian.llm.embeddings import FakeEmbeddingGateway
from lavian.llm.gateway import LLMUnavailable
from tests.db.documents import SYSTEM_FAILURE, Records, StoppingSession, wait_until_blocked

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("frozen_clock")]

COMPANY = Scope(DocumentScope.COMPANY)
DIRECTORS = Scope(DocumentScope.ROLES, roles=(Role.DIRECTOR,))
FILE_ID = "file-id-of-telegram"
WAITING = {"status": DocumentStatus.PROCESSING, "telegram_file_id": FILE_ID}
SECRET = "Bảng lương ban giám đốc"
DEMOTED = {"role": Role.DIRECTOR}
BLOCKED = {"status": EmployeeStatus.BLOCKED}


class Files:
    """Gives every document the same file, after something has happened meanwhile."""

    def __init__(self) -> None:
        self.data = b"file"
        self.error: Exception | None = None
        self.fetched: list[str] = []
        self.meanwhile: Callable[[], Awaitable[object]] | None = None

    async def fetch(self, file_id: str) -> bytes:
        self.fetched.append(file_id)
        if self.meanwhile is not None:
            await self.meanwhile()
        if self.error:
            raise self.error
        return self.data


def pages(count: int = 2, first: str = "Điều") -> ParsedDocument:
    sections = [(Place(PlaceKind.PAGE, str(n)), f"{first} {n}") for n in range(1, count + 1)]
    return ParsedDocument(tuple(sections), count, image_pages=())


class Reader:
    """Stands for the child process."""

    def __init__(self) -> None:
        self.result: ParsedDocument | Exception = pages()

    async def __call__(self, data, file_format, settings) -> ParsedDocument:
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def files() -> Files:
    return Files()


@pytest.fixture
def reader(monkeypatch) -> Reader:
    reader = Reader()
    monkeypatch.setattr(ingestion, "read_document", reader)
    return reader


@pytest.fixture
def gateway() -> FakeEmbeddingGateway:
    return FakeEmbeddingGateway()


@pytest.fixture
def queue() -> InMemoryIngestionQueue:
    return InMemoryIngestionQueue()


@pytest.fixture
def new_ingestor(files, reader, gateway, queue, settings):
    return lambda sessions: DocumentIngestor(sessions, files, gateway, queue, settings)


@pytest.fixture
def ingestor(new_ingestor, db_session_factory) -> DocumentIngestor:
    return new_ingestor(db_session_factory)


@pytest.fixture
def records(db_session_factory) -> Records:
    return Records(db_session_factory)


@pytest.fixture
async def admin(records):
    return await records.add_employee()


@pytest.fixture
def service(db_session_factory, settings) -> DocumentService:
    return DocumentService(db_session_factory, settings)


@pytest.fixture
def passages(db_session_factory):
    async def read() -> dict[int, list[tuple[object, ...]]]:
        """Return the ordinal, place and content of all passages, by document."""
        columns = (
            DocumentPassage.document_id,
            DocumentPassage.ordinal,
            DocumentPassage.place_kind,
            DocumentPassage.place,
            DocumentPassage.content,
        )
        found = defaultdict(list)
        async with db_session_factory() as session:
            for row in await session.execute(select(*columns).order_by(DocumentPassage.id)):
                found[row[0]].append(tuple(row[1:]))
        return dict(found)

    return read


def failed(document_id, responsible, reason, **values) -> IngestOutcome:
    defaults = {
        "title": "Quy định",
        "file_format": DocumentFormat.PDF,
        "scope": COMPANY,
        "can_retry": reason == RejectReason.SYSTEM,
        "replaced_document_id": None,
    }
    return IngestOutcome(
        document_id=document_id,
        responsible_id=responsible.employee_id,
        failure=reason,
        **defaults | values,
    )


async def test_ac2_document_is_ready(
    ingestor, records, admin, files, reader, gateway, passages, frozen_clock
):
    document = await records.add_document(admin, **WAITING)
    reader.result = ParsedDocument(
        (
            (Place(PlaceKind.PAGE, "1"), "Điều 1"),
            (Place(PlaceKind.PAGE, "3"), "x" * 1300),
        ),
        unit_count=4,
        image_pages=(2,),
    )
    before = await records.documents()
    frozen_clock.advance(timedelta(minutes=1))
    assert await ingestor.ingest(document) == IngestOutcome(
        document_id=document,
        responsible_id=admin.employee_id,
        title="Quy định",
        file_format=DocumentFormat.PDF,
        scope=COMPANY,
        failure=None,
        can_retry=False,
        replaced_document_id=None,
        unit_count=4,
        image_pages=(2,),
        page_units=4,
    )
    assert files.fetched == [FILE_ID]
    assert await records.documents() == {
        document: before[document]
        | {
            "status": DocumentStatus.READY,
            "telegram_file_id": None,
            "claimed_at": frozen_clock.current,
            "unit_count": 4,
            "page_units": 4,
            "embedding_model": gateway.model,
        }
    }
    assert await passages() == {
        document: [
            (1, "page", "1", "Điều 1"),
            (2, "page", "3", "x" * 1200),
            (3, "page", "3", "x" * 250),
        ]
    }


async def test_each_passage_has_its_own_vector(
    ingestor, records, admin, gateway, reader, db_session_factory
):
    await records.add_document(admin)
    document = await records.add_document(admin, title="Nghỉ phép", **WAITING)
    reader.result = ParsedDocument(
        ((Place(PlaceKind.SECTION, "Điều 1"), "một"), (Place(PlaceKind.SECTION, "Điều 2"), "hai")),
        unit_count=2,
        image_pages=(),
    )
    await ingestor.ingest(document)
    [call] = gateway.calls
    assert call.texts == ("Nghỉ phép\nĐiều 1\nmột", "Nghỉ phép\nĐiều 2\nhai")
    vectors = (await gateway.embed(call.texts, timeout_seconds=1)).vectors
    async with db_session_factory() as session:
        stored = await session.execute(
            select(DocumentPassage.content, DocumentPassage.embedding).order_by(
                DocumentPassage.ordinal
            )
        )
        found = {content: list(vector) for content, vector in stored}
    assert found == {"một": vectors[0], "hai": vectors[1]}


async def test_ac7_real_file_in_a_child_process(
    db_session_factory, files, gateway, queue, settings, records, admin, passages
):
    ingestor = DocumentIngestor(db_session_factory, files, gateway, queue, settings)
    markdown = await records.add_document(admin, file_format=DocumentFormat.MD, **WAITING)
    files.data = "Lời đầu\n# Điều 1\nNghỉ 12 ngày".encode()
    outcome = await ingestor.ingest(markdown)
    assert (outcome.failure, outcome.unit_count, outcome.page_units) == (None, 1, 1)
    plain = await records.add_document(admin, file_format=DocumentFormat.TXT, **WAITING)
    files.data = "Nội quy".encode()
    assert (await ingestor.ingest(plain)).unit_count is None
    pdf = await records.add_document(admin, **WAITING)
    assert (await ingestor.ingest(pdf)).failure == RejectReason.WRONG_FORMAT
    assert await passages() == {
        markdown: [
            (1, "quote", "Lời đầu", "Lời đầu"),
            (2, "section", "Điều 1", "# Điều 1\nNghỉ 12 ngày"),
        ],
        plain: [(1, None, None, "Nội quy")],
    }


CAUSES = {
    **{f"reader-{reason}": reason for reason in RejectReason if reason != "admin_revoked"},
    "source-too_large": RejectReason.TOO_LARGE,
    "source-error": RejectReason.SYSTEM,
    "reader-error": RejectReason.SYSTEM,
    "embedding-auth": RejectReason.SYSTEM,
    "timeout": RejectReason.SYSTEM,
}


@pytest.fixture(params=CAUSES)
def cause(request, files, reader, gateway, settings) -> RejectReason:
    """Make the processing fail, and return the reason that must be given."""
    reason = CAUSES[request.param]
    match request.param:
        case "source-too_large":
            files.error = Rejected(reason)
        case "source-error":
            files.error = OSError(SECRET)
        case "reader-error":
            reader.result = ValueError(SECRET)
        case "embedding-auth":
            gateway.errors = [LLMUnavailable("auth")]
        case "timeout":
            settings.document_process_timeout_seconds = 1
            files.meanwhile = asyncio.Event().wait
        case _:
            reader.result = Rejected(reason)
    return reason


async def test_ac3_failed_document_leaves_no_passages(
    cause, ingestor, records, admin, passages, frozen_clock, log_capture
):
    document = await records.add_document(admin, **WAITING)
    before = await records.documents()
    async with asyncio.timeout(10):
        assert await ingestor.ingest(document) == failed(document, admin, cause)
    # The file can still be loaded again.
    assert await records.documents() == {
        document: before[document]
        | {
            "status": DocumentStatus.FAILED,
            "failure": cause.value,
            "claimed_at": frozen_clock.current,
        }
    }
    assert await passages() == {}
    assert SECRET not in log_capture.text


async def test_ac5_failed_replacement_keeps_the_old_document(
    cause, ingestor, records, admin, passages, db_session_factory
):
    old = await records.add_document(admin, page_units=1)
    await records.add_passage(old)
    new = await records.add_document(admin, replaces_id=old, **WAITING)
    before, passages_before = await records.documents(), await passages()
    async with asyncio.timeout(10):
        outcome = await ingestor.ingest(new)
    assert outcome == failed(new, admin, cause, replaced_document_id=old)
    after = await records.documents()
    assert after[old] == before[old]
    assert (after[new]["status"], after[new]["replaces_id"]) == (DocumentStatus.FAILED, old)
    assert await passages() == passages_before
    visible = await DocumentAccess(db_session_factory).visible(admin.employee_id)
    assert [document.id for document in visible] == [old]


async def test_ac5_new_document_takes_the_place_of_the_old_one(ingestor, records, admin, passages):
    other = await records.add_document(admin, page_units=1)
    old = await records.add_document(admin, page_units=1)
    for document in (other, old):
        await records.add_passage(document)
    new = await records.add_document(
        admin, replaces_id=old, scope=DIRECTORS.kind, roles=["director"], **WAITING
    )
    outcome = await ingestor.ingest(new)
    assert (outcome.failure, outcome.replaced_document_id) == (None, old)
    assert outcome.scope == DIRECTORS
    rows = await records.documents()
    assert rows.keys() == {other, new}
    assert (rows[new]["status"], rows[new]["replaces_id"]) == (DocumentStatus.READY, None)
    stored = await passages()
    assert stored.keys() == {other, new}
    assert [content for *_, content in stored[new]] == ["Điều 1", "Điều 2"]


@pytest.mark.parametrize(("count", "accepted"), [(100, True), (101, False)])
@pytest.mark.parametrize("replacing", [True, False])
async def test_page_limit_does_not_count_the_replaced_document(
    ingestor, records, admin, reader, settings, passages, replacing, count, accepted
):
    assert settings.documents_max_pages == 10_000
    await records.add_document(admin, page_units=9_900)
    # Only documents in use count.
    await records.add_document(admin, page_units=500, **SYSTEM_FAILURE)
    old = await records.add_document(admin, page_units=100) if replacing else None
    new = await records.add_document(admin, replaces_id=old, **WAITING)
    reader.result = pages(count)
    before = await records.documents()
    outcome = await ingestor.ingest(new)
    after = await records.documents()
    if accepted:
        assert outcome.failure is None
        assert after[new]["status"] == DocumentStatus.READY
        assert old not in after
        return
    limits = {"page_units": 101, "free_page_units": 100}
    assert outcome == failed(new, admin, RejectReason.CAPACITY, replaced_document_id=old, **limits)
    assert after[new]["failure"] == "capacity"
    assert {id_: row for id_, row in after.items() if id_ != new} == {
        id_: row for id_, row in before.items() if id_ != new
    }
    assert await passages() == {}


@pytest.mark.parametrize(("count", "reason"), [(1000, None), (1001, RejectReason.TOO_LONG)])
async def test_ac3_file_with_too_many_pages_is_refused_before_it_is_embedded(
    ingestor, records, admin, reader, gateway, passages, count, reason
):
    document = await records.add_document(admin, **WAITING)
    reader.result = pages(count)
    assert (await ingestor.ingest(document)).failure == reason
    assert bool(gateway.calls) is (reason is None)
    assert len((await passages()).get(document, [])) == (count if reason is None else 0)


@pytest.mark.parametrize(("extra", "reason"), [(0, None), (1, RejectReason.TOO_LONG)])
async def test_ac3_file_with_too_many_passages_is_refused_before_it_is_embedded(
    ingestor, records, admin, reader, gateway, passages, monkeypatch, extra, reason
):
    monkeypatch.setattr(ingestion, "MAX_PASSAGES", 5)
    document = await records.add_document(admin, **WAITING)
    sections = tuple((Place(PlaceKind.SECTION, "Mục"), "Mục") for _ in range(5 + extra))
    reader.result = ParsedDocument(sections, unit_count=len(sections), image_pages=())
    # The page limit is not what refuses it.
    await records.change_document(document, file_format=DocumentFormat.DOCX)
    assert (await ingestor.ingest(document)).failure == reason
    assert bool(gateway.calls) is (reason is None)
    assert bool(await passages()) is (reason is None)


async def test_free_pages_are_never_negative(ingestor, records, admin, settings):
    settings.documents_max_pages = 5
    await records.add_document(admin, page_units=6)
    new = await records.add_document(admin, **WAITING)
    outcome = await ingestor.ingest(new)
    assert (outcome.failure, outcome.free_page_units) == (RejectReason.CAPACITY, 0)


@pytest.mark.parametrize("rights", [DEMOTED, BLOCKED], ids=["demoted", "blocked"])
@pytest.mark.parametrize("ending", ["ready", "corrupt", "capacity"])
@pytest.mark.parametrize("when", ["before", "meanwhile"])
async def test_ac1_nothing_is_kept_of_a_former_administrator(
    ingestor, records, admin, files, reader, settings, passages, when, ending, rights
):
    old = await records.add_document(admin, page_units=1)
    new = await records.add_document(admin, replaces_id=old, **WAITING)
    before = await records.documents()
    if ending == "corrupt":
        reader.result = Rejected(RejectReason.CORRUPT)
    elif ending == "capacity":
        settings.documents_max_pages = 1
    if when == "before":
        await records.change_employee(admin, **rights)
    else:
        files.meanwhile = lambda: records.change_employee(admin, **rights)
    outcome = await ingestor.ingest(new)
    assert (outcome.document_id, outcome.failure) == (new, RejectReason.ADMIN_REVOKED)
    assert files.fetched == ([] if when == "before" else [FILE_ID])
    assert await records.documents() == {old: before[old]}
    assert await passages() == {}


@pytest.mark.parametrize("replacing", [True, False])
@pytest.mark.parametrize("fails", [True, False])
async def test_ac17_document_deleted_meanwhile_leaves_nothing(
    ingestor, service, records, admin, files, reader, passages, log_capture, replacing, fails
):
    old = await records.add_document(admin) if replacing else None
    new = await records.add_document(admin, replaces_id=old, **WAITING)
    files.meanwhile = lambda: service.delete(admin, old or new)
    if fails:
        reader.result = Rejected(RejectReason.CORRUPT)
    assert await ingestor.ingest(new) is None
    assert await records.documents() == {}
    assert await passages() == {}
    assert "documents.ready" not in log_capture.text
    assert "documents.failed" not in log_capture.text


async def test_ac17_deleted_replacement_leaves_the_old_document(
    ingestor, service, records, admin, files
):
    old = await records.add_document(admin)
    before = await records.documents()
    new = await records.add_document(admin, replaces_id=old, **WAITING)
    files.meanwhile = lambda: service.delete(admin, new)
    assert await ingestor.ingest(new) is None
    assert await records.documents() == before


@pytest.mark.parametrize("replacing", [True, False])
@pytest.mark.parametrize("fails", [True, False])
@pytest.mark.parametrize("claimed_again", [True, False])
async def test_late_end_of_an_attempt_changes_nothing_after_a_retry(
    ingestor, service, records, admin, files, reader, passages, frozen_clock, replacing, fails,
    claimed_again,
):  # fmt: skip
    old = await records.add_document(admin) if replacing else None
    document = await records.add_document(admin, replaces_id=old, **WAITING)
    if fails:
        reader.result = Rejected(RejectReason.CORRUPT)

    async def retry():
        await records.change_document(document, **SYSTEM_FAILURE)
        assert await service.retry(admin, document)
        frozen_clock.advance(timedelta(seconds=1))
        if claimed_again:
            await records.change_document(document, claimed_at=frozen_clock.current)

    files.meanwhile = retry
    assert await ingestor.ingest(document) is None
    row = (await records.documents())[document]
    assert (row["status"], row["failure"]) == (DocumentStatus.PROCESSING, None)
    assert row["claimed_at"] == (frozen_clock.current if claimed_again else None)
    assert (old is None) or old in await records.documents()
    assert await passages() == {}


async def test_attempt_that_was_given_up_changes_nothing(ingestor, records, admin, files):
    document = await records.add_document(admin, **WAITING)
    files.meanwhile = lambda: records.change_document(document, **SYSTEM_FAILURE)
    assert await ingestor.ingest(document) is None
    assert (await records.documents())[document]["status"] == DocumentStatus.FAILED


async def test_document_is_not_ready_in_the_place_of_a_newer_replacement(
    ingestor, service, records, admin, files, frozen_clock
):
    old = await records.add_document(admin)
    first = await records.add_document(admin, replaces_id=old, **WAITING)

    async def replace_again():
        await records.change_document(first, **SYSTEM_FAILURE)
        await service.delete(admin, first)
        # Taken at the same moment as the first one.
        claimed_at = frozen_clock.current
        await records.add_document(admin, replaces_id=old, claimed_at=claimed_at, **WAITING)

    files.meanwhile = replace_again
    assert await ingestor.ingest(first) is None
    rows = await records.documents()
    assert first not in rows
    assert [row["status"] for row in rows.values()] == [
        DocumentStatus.READY,
        DocumentStatus.PROCESSING,
    ]


async def test_after_a_retry_the_presser_counts(ingestor, service, records, admin):
    document = await records.add_document(admin, telegram_file_id=FILE_ID, **SYSTEM_FAILURE)
    presser = await records.add_employee()
    assert await service.retry(presser, document)
    await records.change_employee(admin, **DEMOTED)
    outcome = await ingestor.ingest(document)
    assert (outcome.failure, outcome.responsible_id) == (None, presser.employee_id)


async def test_document_is_processed_once(ingestor, records, admin, files):
    document = await records.add_document(admin, **WAITING)
    files.meanwhile = lambda: ingestor.ingest(document)
    assert (await ingestor.ingest(document)).failure is None
    after = await records.documents()
    assert await ingestor.ingest(document) is None
    assert files.fetched == [FILE_ID]
    assert await records.documents() == after


@pytest.mark.parametrize("status", [DocumentStatus.READY, DocumentStatus.FAILED])
async def test_only_a_waiting_document_is_processed(ingestor, records, admin, files, status):
    document = await records.add_document(admin, status=status, telegram_file_id=FILE_ID)
    before = await records.documents()
    for document_id in (document, 0, 10**18, 2**63):
        assert await ingestor.ingest(document_id) is None
    assert files.fetched == []
    assert await records.documents() == before


async def test_database_error_does_not_hide_the_first_one(
    new_ingestor, db_session_factory, records, admin, files, log_capture
):
    document = await records.add_document(admin, **WAITING)
    files.error = OSError(SECRET)
    opened = []

    def sessions():
        opened.append(True)
        if len(opened) > 1:
            raise DBAPIError("UPDATE", {}, Exception(SECRET))
        return db_session_factory()

    with pytest.raises(DBAPIError):
        await new_ingestor(sessions).ingest(document)
    [record] = [r for r in log_capture.records if r["event"] == "documents.ingest_error"]
    assert (record["document_id"], record["error_type"]) == (document, "OSError")
    assert SECRET not in log_capture.text
    # Left to `sweep`.
    row = (await records.documents())[document]
    assert (row["status"], row["claimed_at"] is None) == (DocumentStatus.PROCESSING, False)


async def test_ac20_log_has_ids_and_counts_only(ingestor, records, admin, reader, log_capture):
    old = await records.add_document(admin, title=SECRET)
    replacement = await records.add_document(admin, title=SECRET, replaces_id=old, **WAITING)
    reader.result = pages(3, first=SECRET)
    await ingestor.ingest(replacement)
    corrupt = await records.add_document(admin, title=SECRET, **WAITING)
    reader.result = Rejected(RejectReason.CORRUPT)
    await ingestor.ingest(corrupt)

    ready, failure = [r for r in log_capture.records if r["event"].startswith("documents.")]
    of_every_line = {"timestamp", "level", "logger"}
    assert ready["latency_ms"] >= 0
    assert {name: ready[name] for name in ready.keys() - of_every_line - {"latency_ms"}} == {
        "event": "documents.ready",
        "document_id": replacement,
        "replaced_document_id": old,
        "pages": 3,
        "passages": 3,
        "reason": None,
    }
    assert {name: failure[name] for name in failure.keys() - of_every_line - {"latency_ms"}} == {
        "event": "documents.failed",
        "document_id": corrupt,
        "replaced_document_id": None,
        "pages": None,
        "passages": None,
        "reason": "corrupt",
    }
    assert SECRET not in log_capture.text
    assert FILE_ID not in log_capture.text


class TestSweep:
    MOMENT = timedelta(microseconds=1)

    async def test_document_that_nobody_took_is_sent_again(
        self, ingestor, records, admin, queue, frozen_clock
    ):
        now, limit = frozen_clock.current, timedelta(minutes=5)
        new = await records.add_document(admin, created_at=now - limit, **WAITING)
        later = await records.add_document(admin, created_at=now - limit * 2, **WAITING)
        first = await records.add_document(admin, created_at=now - limit * 3, **WAITING)
        await records.add_document(
            admin, created_at=now - limit * 3, claimed_at=now - limit * 2, **WAITING
        )
        await records.add_document(admin, created_at=now - limit * 3)
        before = await records.documents()
        assert await ingestor.sweep() == []
        assert queue.calls == [first, later]
        assert await records.documents() == before

        frozen_clock.advance(self.MOMENT)
        await ingestor.sweep()
        assert queue.calls[2:] == [first, later, new]

    async def test_document_of_a_dead_worker_fails(
        self, new_ingestor, db_session_factory, records, admin, settings, frozen_clock, log_capture
    ):
        settings.document_process_timeout_seconds = 1000
        ingestor = new_ingestor(db_session_factory)
        now, limit = frozen_clock.current, timedelta(seconds=1300)
        old = await records.add_document(admin)
        document = await records.add_document(
            admin, replaces_id=old, claimed_at=now - limit, **WAITING
        )
        before = await records.documents()
        assert await ingestor.sweep() == []
        assert await records.documents() == before

        frozen_clock.advance(self.MOMENT)
        assert await ingestor.sweep() == [
            failed(document, admin, RejectReason.SYSTEM, replaced_document_id=old)
        ]
        assert await records.documents() == {
            old: before[old],
            document: before[document] | {"status": DocumentStatus.FAILED, "failure": "system"},
        }
        assert await ingestor.sweep() == []
        [record] = [r for r in log_capture.records if r["event"] == "documents.failed"]
        assert (record["document_id"], record["reason"]) == (document, "system")

    async def test_document_of_a_worker_that_died_a_day_ago_cannot_be_retried(
        self, ingestor, records, admin, frozen_clock
    ):
        claimed_at = frozen_clock.current - timedelta(days=1)
        document = await records.add_document(admin, claimed_at=claimed_at, **WAITING)
        frozen_clock.advance(self.MOMENT)
        assert await ingestor.sweep() == [
            failed(document, admin, RejectReason.SYSTEM, can_retry=False)
        ]

    async def test_document_of_a_dead_worker_and_a_former_administrator_is_deleted(
        self, ingestor, records, admin, frozen_clock
    ):
        claimed_at = frozen_clock.current - timedelta(days=2)
        document = await records.add_document(admin, claimed_at=claimed_at, **WAITING)
        await records.change_employee(admin, **DEMOTED)
        assert await ingestor.sweep() == [failed(document, admin, RejectReason.ADMIN_REVOKED)]
        assert await records.documents() == {}

    async def test_failed_document_is_deleted_a_day_after_the_last_attempt(
        self, ingestor, records, admin, frozen_clock, log_capture
    ):
        now, day = frozen_clock.current, timedelta(hours=24)
        long_ago = {"created_at": now - day * 9}
        corrupt = {"status": DocumentStatus.FAILED, "failure": "corrupt"}
        old = await records.add_document(admin, **long_ago)
        kept = await records.add_document(admin, claimed_at=now, **long_ago | corrupt)
        expired = [
            await records.add_document(admin, claimed_at=now - day, **long_ago | corrupt),
            await records.add_document(
                admin, claimed_at=now - day, replaces_id=old, **long_ago | SYSTEM_FAILURE
            ),
            await records.add_document(admin, created_at=now - day, **SYSTEM_FAILURE),
        ]
        assert await ingestor.sweep() == []
        assert (await records.documents()).keys() == {old, kept, *expired}

        frozen_clock.advance(self.MOMENT)
        assert await ingestor.sweep() == []
        assert (await records.documents()).keys() == {old, kept}
        logged = [
            r["document_id"] for r in log_capture.records if r["event"] == "documents.expired"
        ]
        assert sorted(logged) == expired

    @pytest.mark.parametrize("hangs", [True, False])
    async def test_lost_queue_does_not_keep_the_report(
        self, ingestor, records, admin, queue, frozen_clock, monkeypatch, log_capture, hangs
    ):
        long_ago = {"created_at": frozen_clock.current - timedelta(hours=1)}
        first, _ = [await records.add_document(admin, **long_ago, **WAITING) for _ in range(2)]
        dead = await records.add_document(
            admin, claimed_at=frozen_clock.current - timedelta(hours=1), **WAITING
        )
        calls = []

        async def enqueue(document_id):
            calls.append(document_id)
            if hangs:
                await asyncio.Event().wait()
            raise ConnectionError(SECRET)

        monkeypatch.setattr(queue, "enqueue", enqueue)
        monkeypatch.setattr(ingestion, "RESEND_TIMEOUT_SECONDS", 0.05)
        async with asyncio.timeout(10):
            [outcome] = await ingestor.sweep()
        assert outcome.document_id == dead
        assert calls == [first]
        [record] = [r for r in log_capture.records if r["event"] == "documents.enqueue_failed"]
        assert record["document_id"] == first
        assert SECRET not in log_capture.text


class StoppingAtTheEnd(StoppingSession):
    """Lets the first transaction, which takes the document, pass."""

    def begin(self):
        opened = self.info["opened"]
        opened.append(True)
        return AsyncSession.begin(self) if len(opened) == 1 else super().begin()


class TestTwoTransactionsAtOnce:
    """Each transaction has its own connection and commits, in a database of the test."""

    TIMEOUT_SECONDS = 20

    @pytest.fixture
    def migrated(self, alembic_config, empty_database):
        # Synchronous: Alembic's env.py calls `asyncio.run`.
        command.upgrade(alembic_config, "head")
        return empty_database

    @pytest.fixture
    async def engine(self, migrated):
        engine = create_engine(migrated)
        yield engine
        await engine.dispose()

    @pytest.fixture
    def db_session_factory(self, engine):
        """Used by the other fixtures too, instead of the one that rolls everything back."""
        return create_session_factory(engine)

    @pytest.fixture
    def stopping(self, engine):
        """Return a function that creates sessions of a class, and what stops and releases them."""

        def create(session_class):
            stopped, released = asyncio.Event(), asyncio.Event()
            info = {"stopped": stopped, "released": released, "opened": []}
            sessions = async_sessionmaker(
                engine, class_=session_class, expire_on_commit=False, info=info
            )
            return sessions, stopped, released

        return create

    @pytest.fixture
    async def swap(self, records, admin):
        """An old document with a passage, and the one that will replace it."""
        old = await records.add_document(admin, page_units=1)
        await records.add_passage(old)
        return old, await records.add_document(admin, replaces_id=old, **WAITING)

    @pytest.mark.parametrize("fails", [False, True])
    async def test_ac17_deletion_is_first(
        self, stopping, ingestor, settings, records, admin, files, reader, passages, swap,
        db_session_factory, fails,
    ):  # fmt: skip
        old, new = swap
        if fails:
            reader.result = Rejected(RejectReason.CORRUPT)
        sessions, stopped, released = stopping(StoppingSession)
        async with asyncio.timeout(self.TIMEOUT_SECONDS), asyncio.TaskGroup() as tasks:
            delete = DocumentService(sessions, settings).delete(admin, old)

            async def delete_until_commit():
                self.deletion = tasks.create_task(delete)
                await stopped.wait()

            files.meanwhile = delete_until_commit
            result = tasks.create_task(ingestor.ingest(new))
            await wait_until_blocked(db_session_factory, result)
            released.set()
        assert self.deletion.result() == Deletion(replacement_deleted=True)
        assert result.result() is None
        assert await records.documents() == {}
        assert await passages() == {}

    @pytest.mark.parametrize(
        ("name", "arguments", "expected"),
        [("delete", (), None), ("set_scope", (DIRECTORS,), DocumentGone)],
    )
    async def test_ac17_ingestion_is_first(
        self, stopping, new_ingestor, service, records, admin, passages, swap,
        db_session_factory, name, arguments, expected,
    ):  # fmt: skip
        old, new = swap
        sessions, stopped, released = stopping(StoppingAtTheEnd)

        async def change():
            try:
                return await getattr(service, name)(admin, old, *arguments)
            except DocumentGone:
                return DocumentGone

        async with asyncio.timeout(self.TIMEOUT_SECONDS), asyncio.TaskGroup() as tasks:
            result = tasks.create_task(new_ingestor(sessions).ingest(new))
            await stopped.wait()
            changed = tasks.create_task(change())
            await wait_until_blocked(db_session_factory, changed)
            released.set()
        assert result.result().failure is None
        assert changed.result() is expected
        rows = await records.documents()
        assert rows.keys() == {new}
        assert rows[new]["status"] == DocumentStatus.READY
        assert (await passages()).keys() == {new}

    async def test_ac17_delete_during_swap(
        self, new_ingestor, db_session_factory, files, service, records, admin, passages
    ):
        """Whoever comes first, neither waits for ever, and the results fit together."""
        ingestor = new_ingestor(db_session_factory)
        for attempt in range(20):
            old = await records.add_document(admin)
            await records.add_passage(old)
            new = await records.add_document(admin, replaces_id=old, **WAITING)
            loaded, both = asyncio.Event(), asyncio.Barrier(2)

            async def wait(loaded=loaded, both=both):
                loaded.set()
                await both.wait()

            async def delete(old=old, both=both, delay=attempt % 5 / 1000):
                await both.wait()
                # Moves the deletion along the last steps of the ingestion.
                await asyncio.sleep(delay)
                return await service.delete(admin, old)

            files.meanwhile = wait
            async with asyncio.timeout(self.TIMEOUT_SECONDS), asyncio.TaskGroup() as tasks:
                result = tasks.create_task(ingestor.ingest(new))
                await loaded.wait()
                deletion = tasks.create_task(delete())
            rows = await records.documents()
            if deletion.result() is None:
                assert result.result().failure is None
                assert rows.keys() == {new}
                assert rows[new]["status"] == DocumentStatus.READY
                assert (await passages()).keys() == {new}
                await service.delete(admin, new)
            else:
                assert deletion.result() == Deletion(replacement_deleted=True)
                assert result.result() is None
                assert rows == {}
                assert await passages() == {}

    async def test_ac5_old_document_is_locked_before_the_new_one(
        self, ingestor, records, files, swap, db_session_factory
    ):
        old, new = swap
        # The old row now lies behind the new one: a scan for both would lock the new one first.
        await records.change_document(old, unit_count=1)
        documents = select(DocumentRow.id)
        async with (
            asyncio.timeout(self.TIMEOUT_SECONDS),
            asyncio.TaskGroup() as tasks,
            db_session_factory.begin() as other,
        ):

            async def lock_old():
                await other.execute(documents.where(DocumentRow.id == old).with_for_update())

            files.meanwhile = lock_old
            result = tasks.create_task(ingestor.ingest(new))
            await wait_until_blocked(db_session_factory, result)
            # An error if the waiting transaction already holds this one: a deadlock.
            await other.execute(documents.where(DocumentRow.id == new).with_for_update(nowait=True))
        assert result.result().failure is None

    async def test_ac5_swap_is_atomic(
        self, stopping, new_ingestor, records, admin, swap, passages, db_session_factory
    ):
        """Readers have the old document until the moment when they have the new one."""
        old, new = swap
        before = await records.documents(), await passages()
        access = DocumentAccess(db_session_factory)
        sessions, stopped, released = stopping(StoppingAtTheEnd)
        async with asyncio.timeout(self.TIMEOUT_SECONDS), asyncio.TaskGroup() as tasks:
            tasks.create_task(new_ingestor(sessions).ingest(new))
            await stopped.wait()
            rows, stored = await records.documents(), await passages()
            assert (rows[old], stored) == (before[0][old], before[1])
            assert rows[new]["status"] == DocumentStatus.PROCESSING
            assert [d.id for d in await access.visible(admin.employee_id)] == [old]
            released.set()
        assert [d.id for d in await access.visible(admin.employee_id)] == [new]
        assert (await records.documents()).keys() == {new}
        assert [content for *_, content in (await passages())[new]] == ["Điều 1", "Điều 2"]

    @pytest.mark.parametrize("lock", ["old", "new", "pages"])
    async def test_ac1_administrator_demoted_while_the_end_waits(
        self, ingestor, records, admin, files, passages, swap, db_session_factory, lock
    ):
        old, new = swap
        before = await records.documents()
        async with (
            asyncio.timeout(self.TIMEOUT_SECONDS),
            asyncio.TaskGroup() as tasks,
            db_session_factory.begin() as other,
        ):

            async def take_lock():
                if lock == "pages":
                    assert await lock_page_total(other, without=None) == 1
                    return
                locked = old if lock == "old" else new
                await other.execute(
                    select(DocumentRow.id).where(DocumentRow.id == locked).with_for_update()
                )

            files.meanwhile = take_lock
            result = tasks.create_task(ingestor.ingest(new))
            await wait_until_blocked(db_session_factory, result)
            await records.change_employee(admin, **DEMOTED)
        assert result.result().failure == RejectReason.ADMIN_REVOKED
        assert await records.documents() == {old: before[old]}
        assert (await passages()).keys() == {old}

    async def test_ac3_time_may_be_over_while_the_end_waits(
        self, new_ingestor, settings, records, admin, files, passages, swap, db_session_factory
    ):
        old, new = swap
        settings.document_process_timeout_seconds = 1
        ingestor = new_ingestor(db_session_factory)
        async with asyncio.timeout(self.TIMEOUT_SECONDS), db_session_factory.begin() as other:
            files.meanwhile = lambda: lock_page_total(other, without=None)
            outcome = await ingestor.ingest(new)
        assert outcome == failed(new, admin, RejectReason.SYSTEM, replaced_document_id=old)
        rows = await records.documents()
        assert [rows[id_]["status"] for id_ in (old, new)] == ["ready", "failed"]
        assert (await passages()).keys() == {old}

    async def test_recording_a_failure_does_not_wait_for_ever(
        self, ingestor, records, admin, files, db_session_factory, monkeypatch
    ):
        monkeypatch.setattr(ingestion, "FAILURE_TIMEOUT_SECONDS", 0.5)
        document = await records.add_document(admin, **WAITING)
        files.error = OSError()
        # Without the limit, the outer one cancels the call, which `raises` does not accept.
        async with asyncio.timeout(self.TIMEOUT_SECONDS), db_session_factory.begin() as other:
            files.meanwhile = lambda: other.execute(
                select(DocumentRow.id).where(DocumentRow.id == document).with_for_update()
            )
            with pytest.raises(TimeoutError):
                await ingestor.ingest(document)
        # Left to `sweep`.
        row = (await records.documents())[document]
        assert (row["status"], row["failure"]) == (DocumentStatus.PROCESSING, None)
        assert row["claimed_at"] is not None

    async def test_last_free_pages_are_given_only_once(
        self, stopping, new_ingestor, ingestor, settings, records, admin, files, db_session_factory
    ):
        settings.documents_max_pages = 3
        first, second = [await records.add_document(admin, **WAITING) for _ in range(2)]
        sessions, stopped, released = stopping(StoppingAtTheEnd)
        async with asyncio.timeout(self.TIMEOUT_SECONDS), asyncio.TaskGroup() as tasks:

            async def ingest_first_until_commit():
                files.meanwhile = None
                self.accepted = tasks.create_task(new_ingestor(sessions).ingest(first))
                await stopped.wait()

            files.meanwhile = ingest_first_until_commit
            refused = tasks.create_task(ingestor.ingest(second))
            await wait_until_blocked(db_session_factory, refused)
            released.set()
        assert self.accepted.result().failure is None
        limits = {"page_units": 2, "free_page_units": 1}
        assert refused.result() == failed(second, admin, RejectReason.CAPACITY, **limits)

    async def test_document_is_taken_by_only_one_of_two_workers(
        self, ingestor, records, admin, files
    ):
        for _ in range(5):
            files.fetched.clear()
            document = await records.add_document(admin, **WAITING)
            async with asyncio.timeout(self.TIMEOUT_SECONDS):
                outcomes = await asyncio.gather(*(ingestor.ingest(document) for _ in range(4)))
            assert [outcome.failure for outcome in outcomes if outcome] == [None]
            assert files.fetched == [FILE_ID]

    async def test_no_connection_is_kept_while_the_file_is_processed(
        self, engine, ingestor, records, admin, files, reader, gateway, monkeypatch
    ):
        document = await records.add_document(admin, **WAITING)
        in_use = {}

        def watch(step, function):
            async def watched(*args, **kwargs):
                in_use[step] = engine.pool.checkedout()
                return await function(*args, **kwargs)

            return watched

        monkeypatch.setattr(files, "fetch", watch("fetch", files.fetch))
        monkeypatch.setattr(ingestion, "read_document", watch("read", reader))
        monkeypatch.setattr(gateway, "embed", watch("embed", gateway.embed))
        assert (await ingestor.ingest(document)).failure is None
        assert in_use == {"fetch": 0, "read": 0, "embed": 0}

    async def test_sweep_does_not_wait_for_the_end_of_an_ingestion(
        self, stopping, new_ingestor, ingestor, records, admin, swap, frozen_clock
    ):
        _, new = swap
        sessions, stopped, released = stopping(StoppingAtTheEnd)
        async with asyncio.timeout(self.TIMEOUT_SECONDS), asyncio.TaskGroup() as tasks:
            result = tasks.create_task(new_ingestor(sessions).ingest(new))
            await stopped.wait()
            # It looks as if the worker had died.
            frozen_clock.advance(timedelta(days=2))
            assert await ingestor.sweep() == []
            released.set()
        assert result.result().failure is None
        assert (await records.documents())[new]["status"] == DocumentStatus.READY

    async def test_sweep_leaves_out_what_an_administrator_is_changing(
        self, ingestor, records, admin, frozen_clock, db_session_factory
    ):
        long_ago = {"claimed_at": frozen_clock.current - timedelta(days=2)}
        locked = [
            await records.add_document(admin, **long_ago, **WAITING),
            await records.add_document(admin, **long_ago, **SYSTEM_FAILURE),
        ]
        dead = await records.add_document(admin, **long_ago, **WAITING)
        await records.add_document(admin, **long_ago, **SYSTEM_FAILURE)
        async with asyncio.timeout(self.TIMEOUT_SECONDS), db_session_factory.begin() as other:
            await other.execute(
                select(DocumentRow.id).where(DocumentRow.id.in_(locked)).with_for_update()
            )
            assert await ingestor.sweep() == [
                failed(dead, admin, RejectReason.SYSTEM, can_retry=False)
            ]
        assert (await records.documents()).keys() == {*locked, dead}

    async def test_late_ingestion_waits_for_a_sweep_and_then_changes_nothing(
        self, stopping, new_ingestor, ingestor, records, files, swap, passages, frozen_clock,
        db_session_factory,
    ):  # fmt: skip
        old, new = swap
        sessions, stopped, released = stopping(StoppingSession)
        async with asyncio.timeout(self.TIMEOUT_SECONDS), asyncio.TaskGroup() as tasks:

            async def sweep_until_commit():
                frozen_clock.advance(timedelta(hours=1))
                self.sweep = tasks.create_task(new_ingestor(sessions).sweep())
                await stopped.wait()

            files.meanwhile = sweep_until_commit
            result = tasks.create_task(ingestor.ingest(new))
            await wait_until_blocked(db_session_factory, result)
            released.set()
        [outcome] = self.sweep.result()
        assert (outcome.document_id, outcome.failure) == (new, RejectReason.SYSTEM)
        assert result.result() is None
        assert (await records.documents())[new]["status"] == DocumentStatus.FAILED
        assert (await passages()).keys() == {old}
