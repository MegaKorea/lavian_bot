"""Searching documents on the migrated schema (REQ-002 AC-12, AC-13, AC-15, AC-16, AC-20, AC-21).

The fake gateway counts words, so a passage is closer to a query the more of its words are in it.
"""

import asyncio
from collections import Counter
from datetime import date, datetime
from itertools import count
from typing import NamedTuple

import pytest
from alembic import command
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError

from lavian.db.engine import create_engine, create_session_factory
from lavian.db.models import (
    Department,
    Document,
    DocumentFormat,
    DocumentPassage,
    DocumentScope,
    DocumentStatus,
    Employee,
    EmployeeStatus,
    Role,
)
from lavian.knowledge.search import DocumentSearch, EmbeddingModelChanged
from lavian.knowledge.types import DocumentLabel, Passage, Place, PlaceKind
from lavian.llm.embeddings import FakeEmbeddingGateway

pytestmark = pytest.mark.db

UPLOADED_AT = datetime.fromisoformat("2026-12-23T09:00+07:00")
SYNONYMS = [("phép", "leave", "cuti"), ("năm", "annual", "tahunan")]
NO_SUCH_ID = 0


class Departments(NamedTuple):
    sales: int
    hr: int


@pytest.fixture
def migrated(alembic_config, empty_database):
    # Synchronous: Alembic's env.py calls `asyncio.run`.
    command.upgrade(alembic_config, "head")
    return empty_database


@pytest.fixture
async def sessions(migrated, settings):
    """Sessions that really commit, as a search chooses the isolation level of its transaction."""
    engine = create_engine(migrated)
    yield create_session_factory(engine)
    await engine.dispose()


@pytest.fixture
def embeddings() -> FakeEmbeddingGateway:
    return FakeEmbeddingGateway(SYNONYMS)


@pytest.fixture
def search(embeddings, sessions, settings):
    return DocumentSearch(embeddings, sessions, settings).search


@pytest.fixture
async def departments(sessions) -> Departments:
    sales, hr = Department(name="Kinh doanh"), Department(name="Nhân sự")
    async with sessions.begin() as session:
        session.add_all([sales, hr])
    return Departments(sales.id, hr.id)


@pytest.fixture
def new_employee(sessions):
    telegram_ids = count(1)

    async def create(role=Role.EMPLOYEE, department_id=None, status=EmployeeStatus.ACTIVE) -> int:
        employee = Employee(
            telegram_user_id=next(telegram_ids),
            role=role,
            department_id=department_id,
            status=status,
        )
        async with sessions.begin() as session:
            session.add(employee)
        return employee.id

    return create


@pytest.fixture
async def employee(new_employee, departments) -> int:
    return await new_employee(department_id=departments.sales)


@pytest.fixture
async def new_document(sessions, embeddings, new_employee):
    """Stores a ready document with one passage per text, numbered as pages.

    It is for the whole company unless departments or roles are given.
    """
    admin = await new_employee(Role.ADMIN)

    async def create(title, *texts, department_ids=(), roles=(), **values) -> int:
        scope = DocumentScope.COMPANY
        if department_ids:
            scope = DocumentScope.DEPARTMENTS
        elif roles:
            scope = DocumentScope.ROLES
        defaults = {
            "file_format": DocumentFormat.PDF,
            "status": DocumentStatus.READY,
            "created_at": UPLOADED_AT,
            "embedding_model": embeddings.model,
        }
        document = Document(
            title=title,
            scope=scope,
            department_ids=list(department_ids),
            roles=list(roles),
            responsible_id=admin,
            **defaults | values,
        )
        vectors = (await embeddings.embed(texts, timeout_seconds=1)).vectors
        async with sessions.begin() as session:
            session.add(document)
            await session.flush()
            session.add_all(
                DocumentPassage(
                    document_id=document.id,
                    ordinal=page,
                    place_kind=PlaceKind.PAGE,
                    place=str(page),
                    content=content,
                    embedding=vector,
                )
                for page, (content, vector) in enumerate(zip(texts, vectors, strict=True), 1)
            )
        return document.id

    return create


async def _change(sessions, statement) -> None:
    async with sessions.begin() as session:
        await session.execute(statement)


def _contents(passages: list[Passage]) -> list[str]:
    return [passage.content for passage in passages]


def _searches(log_capture) -> list[dict[str, object]]:
    """The records of finished searches, without what differs each time."""
    return [
        {name: value for name, value in record.items() if name not in {"timestamp", "latency_ms"}}
        for record in log_capture.records
        if record["event"] == "documents.search"
    ]


async def test_ac12_question_in_another_language_finds_the_document(
    search, sessions, employee, new_document
):
    leave = await new_document("Quy định nghỉ phép", "phép ốm", "phép năm")
    await new_document("Travel policy", "train tickets")

    [found, *others] = await search(employee, ["annual leave"])

    async with sessions() as session:
        second_page = select(DocumentPassage.id).where(DocumentPassage.content == "phép năm")
        passage_id = await session.scalar(second_page)
    assert found == Passage(
        passage_id=passage_id,
        document_id=leave,
        label=DocumentLabel("Quy định nghỉ phép", date(2026, 12, 23), show_date=False, number=None),
        file_format=DocumentFormat.PDF,
        place=Place(PlaceKind.PAGE, "2"),
        content="phép năm",
    )
    # No passage is left out for being far away: the model decides what answers the question.
    assert _contents(others) == ["phép ốm", "train tickets"]


async def test_passage_without_a_place(search, sessions, employee, new_document):
    await new_document("Ghi chú", "phép", file_format=DocumentFormat.TXT)
    await _change(sessions, update(DocumentPassage).values(place_kind=None, place=None))

    [found] = await search(employee, ["phép"])

    assert (found.file_format, found.place) == (DocumentFormat.TXT, None)


async def test_ac13_second_document_is_not_crowded_out(search, employee, new_document):
    first = await new_document("Quy định 2025", *["phép năm"] * 10)
    second = await new_document("Quy định 2026", "phép năm khác", "chuyện khác")

    found = await search(employee, ["phép năm"])

    assert Counter(passage.document_id for passage in found) == {first: 5, second: 2}
    assert _contents(found) == ["phép năm"] * 5 + ["phép năm khác", "chuyện khác"]


async def test_eight_closest_passages_closest_first(search, employee, new_document):
    # Every further word moves a passage away from the query.
    words = [f"word{number}" for number in range(11)]
    texts = [" ".join(["phép", *words[:length]]) for length in range(12)]
    for start in (2, 0, 1):
        await new_document(f"Tài liệu {start}", *reversed(texts[start::3]))

    assert _contents(await search(employee, ["phép"])) == texts[:8]


async def test_passages_at_the_same_distance_are_ordered_by_id(
    search, sessions, employee, new_document
):
    # More than one document may give, and more than a search returns.
    for number, passages in enumerate((6, 3, 3)):
        await new_document(f"Tài liệu {number}", *["phép năm"] * passages)
    async with sessions() as session:
        ids = list(await session.scalars(select(DocumentPassage.id).order_by(DocumentPassage.id)))
    # An updated row moves to the end of the table, so the order of the table is another one.
    for passage_id in (ids[0], ids[7]):
        same_passage = update(DocumentPassage).where(DocumentPassage.id == passage_id)
        await _change(sessions, same_passage.values(place="1"))

    found = await search(employee, ["phép năm"])

    assert [passage.passage_id for passage in found] == ids[:5] + ids[6:9]


async def test_the_closest_query_counts(search, employee, new_document):
    await new_document("Đi lại", "vé tàu")
    await new_document("Chung", "phép vé khác")
    await new_document("Nghỉ phép", "phép năm")
    expected = ["vé tàu", "phép năm", "phép vé khác"]

    assert _contents(await search(employee, ["cuti tahunan", "vé tàu"])) == expected
    assert _contents(await search(employee, ["vé tàu", "chuyện gì", "phép năm"])) == expected


async def test_text_without_direction_comes_last(search, employee, new_document):
    # A vector of zeros has no cosine distance: pgvector returns NaN.
    await new_document("Tài liệu", "...", "vé tàu", "phép")
    expected = ["phép", "vé tàu", "..."]

    assert _contents(await search(employee, ["phép"])) == expected
    assert _contents(await search(employee, ["...", "phép"])) == expected


@pytest.mark.parametrize("visible", [True, False], ids=["visible", "hidden"])
async def test_ac21_vector_of_another_length_raises_only_where_it_is_read(
    search, sessions, departments, employee, new_document, visible
):
    await new_document("Nghỉ phép", "phép năm")
    department = departments.sales if visible else departments.hr
    other = await new_document("Bảng lương", "phép", department_ids=[department])
    passages = update(DocumentPassage).where(DocumentPassage.document_id == other)
    await _change(sessions, passages.values(embedding=[1.0, 0.0]))

    if visible:
        with pytest.raises(DBAPIError, match="different vector dimensions"):
            await search(employee, ["phép"])
    else:
        assert _contents(await search(employee, ["phép"])) == ["phép năm"]


async def test_ac15_forbidden_document_changes_nothing(
    search, departments, employee, new_employee, new_document, log_capture
):
    await new_document("Nghỉ phép", *["phép năm nay"] * 3)
    await new_document("Đi lại", *["vé tàu năm nay"] * 3)
    before = await search(employee, ["phép năm"])
    # Same name and day, and enough closer passages to take every place.
    forbidden = await new_document("Nghỉ phép", *["phép năm"] * 10, department_ids=[departments.hr])

    after = await search(employee, ["phép năm"])

    assert len(before) == 6
    assert after == before
    first, second = _searches(log_capture)
    assert first == second
    assert (first["employee_id"], first["passages"]) == (employee, 6)
    # A reader does notice it, so the comparison above would fail without the condition.
    reader = await new_employee(department_id=departments.hr)
    seen = await search(reader, ["phép năm"])
    assert [passage.document_id for passage in seen[:5]] == [forbidden] * 5
    assert {passage.label.number for passage in seen} >= {1, 2}


async def test_ac16_scope_change_applies_to_next_search(
    search, sessions, departments, employee, new_document
):
    document = await new_document("Nghỉ phép", "phép năm", department_ids=[departments.sales])
    this_document = update(Document).where(Document.id == document)
    this_employee = update(Employee).where(Employee.id == employee)
    managers = {"scope": DocumentScope.ROLES, "department_ids": [], "roles": [Role.MANAGER]}

    async def can_read() -> bool:
        return [passage.document_id for passage in await search(employee, ["phép"])] == [document]

    assert await can_read()
    for change, readable in [
        (this_document.values(department_ids=[departments.hr]), False),
        (this_employee.values(department_id=departments.hr), True),
        (this_document.values(managers), False),
        (this_employee.values(role=Role.MANAGER), True),
        (this_employee.values(status=EmployeeStatus.BLOCKED), False),
        (this_employee.values(status=EmployeeStatus.ACTIVE), True),
        (delete(Document).where(Document.id == document), False),
    ]:
        await _change(sessions, change)
        assert await can_read() is readable


async def test_ac16_rights_cannot_change_within_a_search(search, sessions, employee, new_document):
    document = await new_document("Nghỉ phép", "phép năm")
    waiting = text(
        "SELECT count(*) FROM pg_locks"
        " WHERE relation = 'document_passages'::regclass AND NOT granted"
    )

    async with sessions() as other, asyncio.timeout(10):
        # Lets the search read the rights, but not the passages yet.
        await other.execute(text("LOCK TABLE document_passages IN ACCESS EXCLUSIVE MODE"))
        running = asyncio.create_task(search(employee, ["phép"]))
        while not await other.scalar(waiting):  # noqa: ASYNC110 (only the database knows)
            await asyncio.sleep(0.01)
        await other.execute(delete(Document).where(Document.id == document))
        await other.commit()
        found = await running

    # With another snapshot for each statement, the document would be gone halfway.
    assert _contents(found) == ["phép năm"]
    assert await search(employee, ["phép"]) == []


@pytest.mark.parametrize("status", [DocumentStatus.PROCESSING, DocumentStatus.FAILED])
async def test_processing_document_is_not_found(search, employee, new_document, status):
    ready = await new_document("Nghỉ phép", "phép năm nay")
    # Its model is not known before it is ready, which must not stop the search.
    await new_document("Nghỉ phép", "phép năm", status=status, embedding_model=None)

    [found] = await search(employee, ["phép năm"])

    assert (found.document_id, found.label.show_date) == (ready, False)


@pytest.mark.parametrize("model", ["fake/other", None], ids=["other", "unknown"])
@pytest.mark.parametrize("visible", [True, False], ids=["visible", "hidden"])
async def test_ac21_changed_model_raises(
    search, departments, employee, new_document, log_capture, visible, model
):
    await new_document("Nghỉ phép", "phép năm")
    await new_document(
        "Bảng lương",
        "phép năm",
        department_ids=[departments.sales if visible else departments.hr],
        embedding_model=model,
    )

    with pytest.raises(EmbeddingModelChanged):
        await search(employee, ["phép"])

    [record] = log_capture.records
    assert record.keys() == {"timestamp", "level", "logger", "event", "model"}
    assert (record["event"], record["level"]) == ("documents.model_mismatch", "error")
    assert record["model"] == "fake/embedding"


async def test_no_visible_document_gives_empty_list(
    search, departments, employee, new_employee, new_document, log_capture
):
    assert await search(employee, ["phép"]) == []
    await new_document("Nghỉ phép", "phép năm", department_ids=[departments.hr])
    blocked = await new_employee(Role.DIRECTOR, status=EmployeeStatus.BLOCKED)

    for nobody in (employee, blocked, NO_SUCH_ID):
        assert await search(nobody, ["phép"]) == []

    assert [record["passages"] for record in _searches(log_capture)] == [0, 0, 0, 0]


async def test_ac20_search_is_logged_without_query_title_or_content(
    search, employee, new_document, log_capture
):
    await new_document("TITLE-MARK", "CONTENT-MARK")

    await search(employee, ["QUERY-MARK"])

    [record] = log_capture.records
    fields = {"timestamp", "level", "logger", "event", "employee_id", "passages", "latency_ms"}
    assert record.keys() == fields
    assert (record["event"], record["level"]) == ("documents.search", "info")
    assert (record["employee_id"], record["passages"]) == (employee, 1)
    assert "MARK" not in log_capture.text
