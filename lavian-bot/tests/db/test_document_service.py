"""What administrators do with documents, also two of them at once (AC-1, 5, 6, 17 and 20)."""

import asyncio
import inspect
from collections import Counter
from contextlib import asynccontextmanager
from datetime import timedelta
from itertools import count
from operator import methodcaller

import pytest
from alembic import command
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lavian.db.engine import create_engine, create_session_factory
from lavian.db.models import Document as DocumentRow
from lavian.db.models import DocumentPassage, Employee
from lavian.identity.types import EmployeeStatus, PermissionDenied, Principal, Role
from lavian.knowledge.access import DocumentAccess
from lavian.knowledge.repository import lock_count
from lavian.knowledge.service import DocumentService
from lavian.knowledge.types import (
    Deletion,
    Document,
    DocumentFormat,
    DocumentGone,
    DocumentLimitReached,
    DocumentScope,
    DocumentStatus,
    NewDocument,
    RejectReason,
    ReplacementPending,
    Scope,
)

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("frozen_clock")]

COMPANY = Scope(DocumentScope.COMPANY)
DEPARTMENTS = Scope(DocumentScope.DEPARTMENTS, department_ids=(5, 3))
DIRECTORS = Scope(DocumentScope.ROLES, roles=(Role.DIRECTOR,))
SECRET = "Bảng lương ban giám đốc"
FILE_ID = "file-id-of-telegram"
SYSTEM_FAILURE = {"status": DocumentStatus.FAILED, "failure": RejectReason.SYSTEM.value}
# Buttons carry up to 19 digits, which is more than a bigint can hold.
MISSING_IDS = [-1, 0, 10**18, 2**63, 10**19 - 1]


def upload(title="Quy định", scope=COMPANY, file_format=DocumentFormat.PDF) -> NewDocument:
    return NewDocument(title, file_format, scope, FILE_ID)


class Records:
    """Prepares and reads rows without the service, like the worker or another service."""

    def __init__(self, sessions) -> None:
        self._sessions = sessions
        self._telegram_ids = count(1)

    async def _add(self, row) -> int:
        async with self._sessions.begin() as session:
            session.add(row)
            await session.flush()
            return row.id

    async def add_employee(self, role=Role.ADMIN) -> Principal:
        uid, status = next(self._telegram_ids), EmployeeStatus.ACTIVE
        employee_id = await self._add(Employee(telegram_user_id=uid, role=role, status=status))
        return Principal(employee_id, uid, role=role, status=status)

    async def change_employee(self, employee: Principal, **values) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(Employee).where(Employee.id == employee.employee_id).values(**values)
            )

    async def add_document(self, responsible: Principal, **values) -> int:
        """Add a document for the whole company that is ready, unless `values` say otherwise."""
        defaults = {
            "title": "Quy định",
            "file_format": DocumentFormat.PDF,
            "scope": DocumentScope.COMPANY,
            "status": DocumentStatus.READY,
            "responsible_id": responsible.employee_id,
        }
        return await self._add(DocumentRow(**defaults | values))

    async def add_passage(self, document_id: int) -> None:
        await self._add(
            DocumentPassage(document_id=document_id, ordinal=1, content="Điều 1", embedding=[1.0])
        )

    async def change_document(self, document_id: int, **values) -> None:
        async with self._sessions.begin() as session:
            await session.execute(
                update(DocumentRow).where(DocumentRow.id == document_id).values(**values)
            )

    async def documents(self) -> dict[int, dict[str, object]]:
        """Return every column of every document."""
        async with self._sessions() as session:
            rows = await session.execute(select(DocumentRow.__table__))
            return {row.id: dict(row._mapping) for row in rows}

    async def documents_with_passages(self) -> set[int]:
        async with self._sessions() as session:
            return set(await session.scalars(select(DocumentPassage.document_id)))


@pytest.fixture
def records(db_session_factory) -> Records:
    return Records(db_session_factory)


@pytest.fixture
async def admin(records) -> Principal:
    return await records.add_employee()


@pytest.fixture
def service(db_session_factory, settings) -> DocumentService:
    return DocumentService(db_session_factory, settings)


CALLS = {
    "get": lambda service, actor, ready, failed: service.get(actor, ready),
    "find_by_title": lambda service, actor, ready, failed: service.find_by_title(actor, "a"),
    "list_all": lambda service, actor, ready, failed: service.list_all(actor, offset=0, limit=9),
    "create": lambda service, actor, ready, failed: service.create(actor, upload()),
    "create-replacement": lambda service, actor, ready, failed: service.create(
        actor, upload(), replaces=ready
    ),
    "set_scope": lambda service, actor, ready, failed: service.set_scope(actor, ready, DIRECTORS),
    "delete": lambda service, actor, ready, failed: service.delete(actor, ready),
    "retry": lambda service, actor, ready, failed: service.retry(actor, failed),
    "retry-impossible": lambda service, actor, ready, failed: service.retry(actor, ready),
}
CALLS_THAT_LOCK_A_DOCUMENT = ["create-replacement", "set_scope", "delete", "retry"]


def test_every_method_is_checked_for_the_rights_of_its_actor():
    methods = inspect.getmembers(DocumentService, inspect.iscoroutinefunction)
    public = {name for name, _ in methods if not name.startswith("_")}
    assert {name.partition("-")[0] for name in CALLS} == public


@pytest.mark.parametrize(
    "rights",
    [{"role": Role.DIRECTOR}, {"status": EmployeeStatus.BLOCKED}],
    ids=["demoted", "blocked"],
)
@pytest.mark.parametrize("call", CALLS.values(), ids=CALLS)
async def test_ac1_former_administrator_changes_and_reads_nothing(
    service, records, admin, log_capture, call, rights
):
    ready = await records.add_document(admin)
    failed = await records.add_document(admin, **SYSTEM_FAILURE)
    before = await records.documents()
    # `admin` still says administrator, like a profile in the cache.
    await records.change_employee(admin, **rights)
    with pytest.raises(PermissionDenied):
        await call(service, admin, ready, failed)
    assert await records.documents() == before
    assert "documents." not in log_capture.text

    # Nothing but the rights was missing.
    await records.change_employee(admin, role=Role.ADMIN, status=EmployeeStatus.ACTIVE)
    await call(service, admin, ready, failed)


async def test_ac1_stranger_is_refused(service):
    stranger = Principal(None, 1, role=Role.ADMIN, status=EmployeeStatus.ACTIVE)
    with pytest.raises(PermissionDenied):
        await service.create(stranger, upload())


@pytest.mark.parametrize("scope", [COMPANY, DEPARTMENTS, DIRECTORS], ids=lambda s: s.kind.value)
async def test_ac1_new_document_waits_to_be_processed(service, records, admin, frozen_clock, scope):
    document = await service.create(admin, upload(scope=scope))
    assert document == Document(
        id=document.id,
        title="Quy định",
        file_format=DocumentFormat.PDF,
        scope=scope,
        status=DocumentStatus.PROCESSING,
        failure=None,
        can_retry=False,
        replaces_id=None,
        replacement_pending=False,
        uploaded_at=frozen_clock.current,
    )
    assert await service.get(admin, document.id) == document
    [row] = (await records.documents()).values()
    assert row["telegram_file_id"] == FILE_ID
    assert row["responsible_id"] == admin.employee_id
    assert row["claimed_at"] is None


async def test_ac5_replacement_keeps_the_old_document(service, records, admin, db_session_factory):
    old = await records.add_document(admin)
    before = await records.documents()
    replacement = await service.create(admin, upload("QUY ĐỊNH", DIRECTORS), replaces=old)
    assert replacement.replaces_id == old
    assert await service.get(admin, replacement.id) == replacement
    after = await records.documents()
    assert after == before | {replacement.id: after[replacement.id]}
    assert (await service.get(admin, old)).replacement_pending
    # Everybody, also those who will read the new one, goes on with the old one.
    director = await records.add_employee(Role.DIRECTOR)
    visible = await DocumentAccess(db_session_factory).visible(director.employee_id)
    assert [document.id for document in visible] == [old]


async def test_ac5_second_replacement_is_refused(service, records, admin):
    old = await records.add_document(admin)
    await service.create(admin, upload(), replaces=old)
    before = await records.documents()
    with pytest.raises(ReplacementPending):
        await service.create(admin, upload(), replaces=old)
    assert await records.documents() == before


async def test_new_replacement_removes_the_failed_one(service, records, admin):
    old = await records.add_document(admin)
    await records.add_document(admin, replaces_id=old, **SYSTEM_FAILURE)
    replacement = await service.create(admin, upload(), replaces=old)
    rows = await records.documents()
    assert rows.keys() == {old, replacement.id}
    assert rows[replacement.id]["replaces_id"] == old


@pytest.mark.parametrize("status", [DocumentStatus.PROCESSING, DocumentStatus.FAILED])
async def test_document_that_is_not_in_use_cannot_be_replaced(service, records, admin, status):
    document = await records.add_document(admin, status=status)
    before = await records.documents()
    with pytest.raises(DocumentGone):
        await service.create(admin, upload(), replaces=document)
    assert await records.documents() == before


async def test_replacement_is_allowed_at_the_document_limit(
    records, admin, settings, db_session_factory
):
    settings.documents_max_count = 3
    service = DocumentService(db_session_factory, settings)
    first, second = [await records.add_document(admin) for _ in range(2)]
    failed = await records.add_document(admin, **SYSTEM_FAILURE)
    pending = await service.create(admin, upload(), replaces=first)
    # Neither the failed document nor the replacement takes the third place.
    third = await service.create(admin, upload())
    before = await records.documents()
    with pytest.raises(DocumentLimitReached):
        await service.create(admin, upload())
    with pytest.raises(DocumentLimitReached):
        await service.retry(admin, failed)
    assert await records.documents() == before

    await service.create(admin, upload(), replaces=second)
    await records.change_document(pending.id, **SYSTEM_FAILURE)
    assert await service.retry(admin, pending.id)

    await service.delete(admin, third.id)
    assert await service.retry(admin, failed)


async def test_add_with_the_same_title_keeps_the_real_title(service, records, admin):
    documents = [await service.create(admin, upload("Quy định nghỉ phép")) for _ in range(2)]
    rows = await records.documents()
    assert rows.keys() == {document.id for document in documents}
    assert Counter(row["title"] for row in rows.values()) == {"Quy định nghỉ phép": 2}


@pytest.mark.parametrize("status", [None, DocumentStatus.PROCESSING, DocumentStatus.FAILED])
async def test_ac17_delete_removes_passages_and_the_pending_replacement(
    service, records, admin, status
):
    kept, deleted = [await records.add_document(admin) for _ in range(2)]
    for document in (kept, deleted):
        await records.add_passage(document)
    if status is not None:
        await records.add_document(admin, replaces_id=deleted, status=status)
    deletion = await service.delete(admin, deleted)
    assert deletion == Deletion(replacement_deleted=status is not None)
    assert (await records.documents()).keys() == {kept}
    assert await records.documents_with_passages() == {kept}


async def test_deleted_replacement_leaves_the_old_document(service, records, admin):
    old = await records.add_document(admin)
    before = await records.documents()
    replacement = await service.create(admin, upload(), replaces=old)
    assert await service.delete(admin, replacement.id) == Deletion(replacement_deleted=False)
    assert await records.documents() == before


@pytest.mark.parametrize("status", [DocumentStatus.PROCESSING, DocumentStatus.FAILED])
async def test_scope_change_also_applies_to_the_pending_replacement(
    service, records, admin, status
):
    before = {"scope": DEPARTMENTS.kind, "department_ids": list(DEPARTMENTS.department_ids)}
    other = await records.add_document(admin, **before)
    old = await records.add_document(admin, **before)
    replacement = await records.add_document(admin, replaces_id=old, status=status)
    document = await service.set_scope(admin, old, DIRECTORS)
    assert document.scope == DIRECTORS
    assert document.replacement_pending
    assert await service.get(admin, old) == document
    assert (await service.get(admin, replacement)).scope == DIRECTORS
    assert (await service.get(admin, other)).scope == DEPARTMENTS


async def test_retry_makes_the_presser_responsible(service, records, admin, frozen_clock):
    failed = await records.add_document(admin, claimed_at=frozen_clock.current, **SYSTEM_FAILURE)
    before = await records.documents()
    presser = await records.add_employee()
    assert await service.retry(presser, failed) is True
    waiting = before[failed] | {
        "status": DocumentStatus.PROCESSING,
        "failure": None,
        # Without this mark, the worker takes the document again.
        "claimed_at": None,
        "responsible_id": presser.employee_id,
    }
    assert await records.documents() == {failed: waiting}
    assert await service.retry(admin, failed) is False
    assert await records.documents() == {failed: waiting}


NOW, ONE_DAY = timedelta(0), timedelta(hours=24)
TOO_LONG = ONE_DAY + timedelta(microseconds=1)


@pytest.mark.parametrize(
    ("values", "uploaded_ago", "claimed_ago", "allowed"),
    [
        (SYSTEM_FAILURE, ONE_DAY, None, True),
        (SYSTEM_FAILURE, TOO_LONG, None, False),
        (SYSTEM_FAILURE, TOO_LONG, ONE_DAY, True),
        (SYSTEM_FAILURE, TOO_LONG, TOO_LONG, False),
        ({"status": DocumentStatus.READY}, NOW, NOW, False),
        ({"status": DocumentStatus.PROCESSING}, NOW, NOW, False),
        *[
            (SYSTEM_FAILURE | {"failure": reason.value}, NOW, NOW, False)
            for reason in RejectReason
            if reason != RejectReason.SYSTEM
        ],
    ],
)
async def test_retry_only_after_a_recent_failure_of_the_system(
    service, records, admin, frozen_clock, values, uploaded_ago, claimed_ago, allowed
):
    now = frozen_clock.current
    document = await records.add_document(
        admin,
        created_at=now - uploaded_ago,
        claimed_at=now - claimed_ago if claimed_ago is not None else None,
        **values,
    )
    before = await records.documents()
    assert (await service.get(admin, document)).can_retry is allowed
    assert await service.retry(admin, document) is allowed
    assert (await records.documents() == before) is not allowed


@pytest.mark.parametrize("replacement", [None, DocumentStatus.PROCESSING, DocumentStatus.FAILED])
@pytest.mark.parametrize(
    ("status", "failure"),
    [
        (DocumentStatus.PROCESSING, None),
        (DocumentStatus.READY, None),
        (DocumentStatus.FAILED, RejectReason.CORRUPT),
    ],
)
async def test_get_returns_a_document_in_every_status(
    service, records, admin, status, failure, replacement
):
    document_id = await records.add_document(admin, status=status, failure=failure)
    if replacement is not None:
        await records.add_document(admin, replaces_id=document_id, status=replacement)
    document = await service.get(admin, document_id)
    assert (document.id, document.status, document.failure) == (document_id, status, failure)
    assert document.replacement_pending is (replacement is not None)


@pytest.mark.parametrize("document_id", MISSING_IDS)
async def test_missing_document(service, records, admin, document_id):
    await records.add_document(admin)
    before = await records.documents()
    assert await service.get(admin, document_id) is None
    assert await service.delete(admin, document_id) is None
    assert await service.retry(admin, document_id) is False
    with pytest.raises(DocumentGone):
        await service.set_scope(admin, document_id, DIRECTORS)
    with pytest.raises(DocumentGone):
        await service.create(admin, upload(), replaces=document_id)
    assert await records.documents() == before


async def test_find_by_title_in_every_status_newest_first(service, records, admin, frozen_clock):
    earlier = frozen_clock.current - timedelta(minutes=1)
    ready = await records.add_document(admin, title="Quy định")
    failed = await records.add_document(admin, title="quy định", status=DocumentStatus.FAILED)
    oldest = await records.add_document(
        admin, title="QUY ĐỊNH", status=DocumentStatus.PROCESSING, created_at=earlier
    )
    await records.add_document(admin, title="Quy định nghỉ phép")
    found = await service.find_by_title(admin, "Quy Định")
    assert [document.id for document in found] == [failed, ready, oldest]
    assert await service.find_by_title(admin, "Quy") == []


async def test_ac6_list_all_has_every_status_newest_first(service, records, admin, frozen_clock):
    earlier = frozen_clock.current - timedelta(minutes=1)
    first = await records.add_document(admin)
    second = await records.add_document(admin, status=DocumentStatus.FAILED)
    third = await records.add_document(
        admin, status=DocumentStatus.PROCESSING, replaces_id=first, created_at=earlier
    )
    pages = [await service.list_all(admin, offset=offset, limit=2) for offset in (0, 2, 4)]
    assert [([document.id for document in page], total) for page, total in pages] == [
        ([second, first], 3),
        ([third], 3),
        ([], 3),
    ]
    assert pages[0][0][1] == await service.get(admin, first)


@pytest.mark.parametrize(
    "scope",
    [
        Scope(DocumentScope.COMPANY, department_ids=(1,)),
        Scope(DocumentScope.COMPANY, roles=(Role.EMPLOYEE,)),
        Scope(DocumentScope.DEPARTMENTS),
        Scope(DocumentScope.DEPARTMENTS, department_ids=(1,), roles=(Role.EMPLOYEE,)),
        Scope(DocumentScope.ROLES),
        Scope(DocumentScope.ROLES, department_ids=(1,), roles=(Role.EMPLOYEE,)),
        Scope(DocumentScope.ROLES, roles=(Role.EMPLOYEE, Role.ADMIN)),
    ],
)
async def test_impossible_scope_is_refused_before_the_database_quotes_the_title(
    service, records, admin, scope
):
    document = await records.add_document(admin, title=SECRET)
    before = await records.documents()
    for call in (
        methodcaller("create", admin, upload(SECRET, scope)),
        methodcaller("set_scope", admin, document, scope),
    ):
        with pytest.raises(ValueError, match=r"^invalid document scope$"):
            await call(service)
    assert await records.documents() == before


async def test_ac20_log_has_ids_only(service, records, admin, log_capture):
    old = await service.create(admin, upload(SECRET, file_format=DocumentFormat.DOCX))
    await records.change_document(old.id, status=DocumentStatus.READY)
    failed = await service.create(admin, upload(SECRET, DEPARTMENTS), replaces=old.id)
    await records.change_document(failed.id, **SYSTEM_FAILURE)
    replacement = await service.create(admin, upload(SECRET), replaces=old.id)
    await service.set_scope(admin, old.id, DIRECTORS)
    await records.change_document(replacement.id, **SYSTEM_FAILURE)
    await service.retry(admin, replacement.id)
    await service.find_by_title(admin, SECRET)
    await service.list_all(admin, offset=0, limit=10)
    await service.delete(admin, old.id)

    actor = {"actor_employee_id": admin.employee_id}
    in_log = {
        "old": actor | {"document_id": old.id, "file_format": "docx"},
        "failed": actor | {"document_id": failed.id, "file_format": "pdf"},
        "replacement": actor | {"document_id": replacement.id, "file_format": "pdf"},
    }
    expected = [
        ("documents.uploaded", "old", {"scope": "company", "replaced_document_id": None}),
        ("documents.uploaded", "failed", {"scope": "departments", "replaced_document_id": old.id}),
        ("documents.deleted", "failed", {"scope": "departments"}),
        ("documents.uploaded", "replacement", {"scope": "company", "replaced_document_id": old.id}),
        ("documents.scope_changed", "old", {"scope": "roles"}),
        ("documents.scope_changed", "replacement", {"scope": "roles"}),
        ("documents.retried", "replacement", {"scope": "roles"}),
        ("documents.deleted", "old", {"scope": "roles"}),
        ("documents.deleted", "replacement", {"scope": "roles"}),
    ]
    of_every_line = ("timestamp", "level", "logger")
    logged = [
        {name: value for name, value in record.items() if name not in of_every_line}
        for record in log_capture.records
        if record["event"].startswith("documents.")
    ]
    assert logged == [{"event": event} | in_log[name] | rest for event, name, rest in expected]
    assert SECRET not in log_capture.text
    assert FILE_ID not in log_capture.text


class StoppingSession(AsyncSession):
    """Stops right before COMMIT, when its transaction holds all the locks that it needs."""

    @asynccontextmanager
    async def begin(self):
        async with super().begin():
            yield
            await self.flush()
            self.info["stopped"].set()
            await self.info["released"].wait()


async def outcome(call):
    """Return the result, or the type of the exception by which the service refuses."""
    try:
        return await call
    except (DocumentGone, DocumentLimitReached, PermissionDenied, ReplacementPending) as error:
        return type(error)


async def wait_until_blocked(sessions, task: asyncio.Task) -> None:
    """Return once the transaction of `task` waits for a lock that another one holds."""
    blocked = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    while True:
        assert not task.done(), "the second transaction did not wait for the first one"
        # A new transaction each time: the view does not change within one.
        async with sessions() as session:
            if await session.scalar(blocked):
                return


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
    def run_both(self, engine, db_session_factory, settings):
        async def run(first, second):
            """Start `second` when `first` is about to commit; return the outcome of each."""
            stopped, released = asyncio.Event(), asyncio.Event()
            stopping_sessions = async_sessionmaker(
                engine,
                class_=StoppingSession,
                expire_on_commit=False,
                info={"stopped": stopped, "released": released},
            )
            async with asyncio.timeout(self.TIMEOUT_SECONDS), asyncio.TaskGroup() as tasks:
                stopping_service = DocumentService(stopping_sessions, settings)
                first_task = tasks.create_task(outcome(first(stopping_service)))
                await stopped.wait()
                service = DocumentService(db_session_factory, settings)
                second_task = tasks.create_task(outcome(second(service)))
                await wait_until_blocked(db_session_factory, second_task)
                released.set()
            return first_task.result(), second_task.result()

        return run

    async def test_deletion_waits_for_a_scope_change(self, run_both, records, admin):
        old = await records.add_document(admin)
        await records.add_document(admin, replaces_id=old, status=DocumentStatus.PROCESSING)
        document, deletion = await run_both(
            methodcaller("set_scope", admin, old, DIRECTORS), methodcaller("delete", admin, old)
        )
        assert document.scope == DIRECTORS
        assert deletion == Deletion(replacement_deleted=True)
        assert await records.documents() == {}

    async def test_scope_change_waits_for_a_deletion(self, run_both, records, admin):
        old = await records.add_document(admin)
        await records.add_document(admin, replaces_id=old, status=DocumentStatus.PROCESSING)
        assert await run_both(
            methodcaller("delete", admin, old), methodcaller("set_scope", admin, old, DIRECTORS)
        ) == (Deletion(replacement_deleted=True), DocumentGone)
        assert await records.documents() == {}

    async def test_deletion_waits_for_a_new_replacement(self, run_both, records, admin):
        old = await records.add_document(admin)
        replacement, deletion = await run_both(
            methodcaller("create", admin, upload(), replaces=old),
            methodcaller("delete", admin, old),
        )
        assert replacement.replaces_id == old
        assert deletion == Deletion(replacement_deleted=True)
        assert await records.documents() == {}

    async def test_new_replacement_waits_for_a_deletion(self, run_both, records, admin):
        old = await records.add_document(admin)
        assert await run_both(
            methodcaller("delete", admin, old),
            methodcaller("create", admin, upload(), replaces=old),
        ) == (Deletion(replacement_deleted=False), DocumentGone)
        assert await records.documents() == {}

    async def test_scope_change_reaches_a_replacement_added_meanwhile(
        self, run_both, records, admin
    ):
        old = await records.add_document(admin)
        replacement, document = await run_both(
            methodcaller("create", admin, upload(), replaces=old),
            methodcaller("set_scope", admin, old, DIRECTORS),
        )
        assert document.replacement_pending
        rows = await records.documents()
        assert {id_: row["roles"] for id_, row in rows.items()} == {
            old: ["director"],
            replacement.id: ["director"],
        }

    async def test_ac5_two_replacements_of_one_document(self, run_both, records, admin):
        old = await records.add_document(admin)
        replace = methodcaller("create", admin, upload(), replaces=old)
        replacement, refused = await run_both(replace, replace)
        assert refused is ReplacementPending
        assert (await records.documents()).keys() == {old, replacement.id}

    async def test_new_replacement_waits_for_a_retry_of_the_failed_one(
        self, run_both, records, admin
    ):
        old = await records.add_document(admin)
        failed = await records.add_document(admin, replaces_id=old, **SYSTEM_FAILURE)
        assert await run_both(
            methodcaller("retry", admin, failed),
            methodcaller("create", admin, upload(), replaces=old),
        ) == (True, ReplacementPending)
        rows = await records.documents()
        assert rows.keys() == {old, failed}
        assert rows[failed]["status"] == DocumentStatus.PROCESSING

    async def test_retry_waits_for_a_new_replacement_of_the_same_document(
        self, run_both, records, admin
    ):
        old = await records.add_document(admin)
        failed = await records.add_document(admin, replaces_id=old, **SYSTEM_FAILURE)
        replacement, retried = await run_both(
            methodcaller("create", admin, upload(), replaces=old),
            methodcaller("retry", admin, failed),
        )
        assert retried is False
        assert (await records.documents()).keys() == {old, replacement.id}

    @pytest.mark.parametrize("second", ["create", "retry"])
    @pytest.mark.parametrize("first", ["create", "retry"])
    async def test_last_free_place_is_given_only_once(
        self, run_both, records, admin, settings, first, second
    ):
        settings.documents_max_count = 1

        async def prepare(name):
            if name == "create":
                return methodcaller("create", admin, upload())
            failed = await records.add_document(admin, **SYSTEM_FAILURE)
            return methodcaller("retry", admin, failed)

        accepted, refused = await run_both(await prepare(first), await prepare(second))
        assert accepted
        assert refused is DocumentLimitReached
        statuses = [row["status"] for row in (await records.documents()).values()]
        assert statuses.count(DocumentStatus.PROCESSING) == 1

    @pytest.mark.parametrize(
        ("name", "expected"),
        [("create-replacement", DocumentGone), ("set_scope", DocumentGone), ("delete", None)],
    )
    async def test_ac5_old_document_is_locked_before_its_replacement(
        self, db_session_factory, service, records, admin, name, expected
    ):
        """The worker finishes the replacement, in its order of locks, while the call waits."""
        old = await records.add_document(admin)
        new = await records.add_document(admin, replaces_id=old, status=DocumentStatus.PROCESSING)
        # The old row now lies behind the new one: a scan for both would lock the new one first.
        await records.change_document(old, unit_count=1)
        documents = select(DocumentRow.id)
        async with (
            asyncio.timeout(self.TIMEOUT_SECONDS),
            asyncio.TaskGroup() as tasks,
            db_session_factory.begin() as worker,
        ):
            await worker.execute(documents.where(DocumentRow.id == old).with_for_update())
            task = tasks.create_task(outcome(CALLS[name](service, admin, old, None)))
            await wait_until_blocked(db_session_factory, task)
            # An error if the waiting transaction already holds this one: a deadlock.
            await worker.execute(
                documents.where(DocumentRow.id == new).with_for_update(nowait=True)
            )
            await worker.execute(
                update(DocumentRow)
                .where(DocumentRow.id == new)
                .values(replaces_id=None, status=DocumentStatus.READY)
            )
            await worker.execute(delete(DocumentRow).where(DocumentRow.id == old))
        assert task.result() is expected
        rows = await records.documents()
        assert rows.keys() == {new}
        assert (rows[new]["status"], rows[new]["scope"]) == (
            DocumentStatus.READY,
            DocumentScope.COMPANY,
        )

    @pytest.mark.parametrize("name", CALLS_THAT_LOCK_A_DOCUMENT)
    async def test_ac1_administrator_demoted_while_waiting_changes_nothing(
        self, db_session_factory, service, records, admin, name
    ):
        ready = await records.add_document(admin)
        failed = await records.add_document(admin, **SYSTEM_FAILURE)
        before = await records.documents()
        async with (
            asyncio.timeout(self.TIMEOUT_SECONDS),
            asyncio.TaskGroup() as tasks,
            db_session_factory.begin() as other,
        ):
            await other.execute(select(DocumentRow.id).with_for_update())
            task = tasks.create_task(outcome(CALLS[name](service, admin, ready, failed)))
            await wait_until_blocked(db_session_factory, task)
            await records.change_employee(admin, role=Role.MANAGER)
        assert task.result() is PermissionDenied
        assert await records.documents() == before

    @pytest.mark.parametrize("limit", [1, 2], ids=["full", "one-place-left"])
    @pytest.mark.parametrize("name", ["create", "retry"])
    async def test_ac1_administrator_demoted_while_waiting_for_the_count_changes_nothing(
        self, db_session_factory, records, admin, settings, name, limit
    ):
        settings.documents_max_count = limit
        service = DocumentService(db_session_factory, settings)
        ready = await records.add_document(admin)
        failed = await records.add_document(admin, **SYSTEM_FAILURE)
        before = await records.documents()
        async with (
            asyncio.timeout(self.TIMEOUT_SECONDS),
            asyncio.TaskGroup() as tasks,
            db_session_factory.begin() as other,
        ):
            assert await lock_count(other) == 1
            task = tasks.create_task(outcome(CALLS[name](service, admin, ready, failed)))
            await wait_until_blocked(db_session_factory, task)
            await records.change_employee(admin, role=Role.MANAGER)
        assert task.result() is PermissionDenied
        assert await records.documents() == before
