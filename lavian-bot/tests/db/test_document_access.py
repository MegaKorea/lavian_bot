"""Which documents each employee may read, on the migrated schema (REQ-002 AC-14 to AC-16)."""

from datetime import date, datetime
from itertools import count
from typing import NamedTuple
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from redis.exceptions import RedisError
from sqlalchemy import delete, update

from lavian.db.models import (
    Department,
    Document,
    DocumentFormat,
    DocumentScope,
    DocumentStatus,
    Employee,
    EmployeeStatus,
    Role,
)
from lavian.identity.service import IdentityService
from lavian.knowledge.access import DocumentAccess, document_labels
from lavian.knowledge.types import DocumentLabel, VisibleDocument

pytestmark = pytest.mark.db

VIETNAM = ZoneInfo("Asia/Ho_Chi_Minh")
UPLOADED_AT = datetime.fromisoformat("2026-12-23T09:00+07:00")
NO_SUCH_ID = 0


class Departments(NamedTuple):
    sales: int
    hr: int


@pytest.fixture
def access(db_session_factory) -> DocumentAccess:
    return DocumentAccess(db_session_factory)


@pytest.fixture
async def departments(db_session_factory) -> Departments:
    async with db_session_factory.begin() as session:
        sales, hr = Department(name="Kinh doanh"), Department(name="Nhân sự")
        session.add_all([sales, hr])
        await session.flush()
        return Departments(sales.id, hr.id)


@pytest.fixture
def new_employee(db_session_factory):
    telegram_ids = count(1)

    async def create(role=Role.EMPLOYEE, department_id=None, status=EmployeeStatus.ACTIVE) -> int:
        async with db_session_factory.begin() as session:
            employee = Employee(
                telegram_user_id=next(telegram_ids),
                role=role,
                department_id=department_id,
                status=status,
            )
            session.add(employee)
            await session.flush()
            return employee.id

    return create


@pytest.fixture
async def admin(new_employee) -> int:
    return await new_employee(Role.ADMIN)


@pytest.fixture
def new_document(db_session_factory, admin):
    """Creates a ready document, for the whole company unless departments or roles are given."""

    async def create(title, *, department_ids=(), roles=(), **values) -> int:
        scope = DocumentScope.COMPANY
        if department_ids:
            scope = DocumentScope.DEPARTMENTS
        elif roles:
            scope = DocumentScope.ROLES
        defaults = {"status": DocumentStatus.READY, "created_at": UPLOADED_AT}
        async with db_session_factory.begin() as session:
            document = Document(
                title=title,
                file_format=DocumentFormat.PDF,
                scope=scope,
                department_ids=list(department_ids),
                roles=list(roles),
                responsible_id=admin,
                **defaults | values,
            )
            session.add(document)
            await session.flush()
            return document.id

    return create


async def test_ac15_visibility_table(access, departments, new_employee, new_document):
    sales, hr = departments
    documents = {
        "company": await new_document("company"),
        "sales": await new_document("sales", department_ids=[sales]),
        "hr": await new_document("hr", department_ids=[hr]),
        "both": await new_document("both", department_ids=[hr, sales]),
        "closed": await new_document("closed", department_ids=[NO_SUCH_ID]),
        "employees": await new_document("employees", roles=[Role.EMPLOYEE]),
        "managers": await new_document("managers", roles=[Role.MANAGER]),
        "directors": await new_document("directors", roles=[Role.DIRECTOR]),
        "staff": await new_document("staff", roles=[Role.MANAGER, Role.EMPLOYEE]),
    }
    everything = " ".join(documents)
    readable_titles = {
        (Role.EMPLOYEE, sales): "company sales both employees staff",
        (Role.EMPLOYEE, hr): "company hr both employees staff",
        (Role.EMPLOYEE, None): "company employees staff",
        (Role.MANAGER, sales): "company sales both managers staff",
        (Role.MANAGER, hr): "company hr both managers staff",
        (Role.MANAGER, None): "company managers staff",
        (Role.DIRECTOR, sales): everything,
        (Role.DIRECTOR, hr): everything,
        (Role.DIRECTOR, None): everything,
        (Role.ADMIN, sales): everything,
        (Role.ADMIN, hr): everything,
        (Role.ADMIN, None): everything,
    }
    for (role, department_id), titles in readable_titles.items():
        employee = await new_employee(role, department_id)
        visible = await access.visible(employee)
        assert {document.title for document in visible} == set(titles.split()), (role, titles)
        readable = await access.readable(employee, documents.values())
        assert readable == {documents[title] for title in titles.split()}, (role, titles)


async def test_ac15_employee_who_is_not_active_reads_nothing(access, new_employee, new_document):
    document = await new_document("company")
    employees = [
        await new_employee(role, status=status)
        for role in Role
        for status in (EmployeeStatus.PENDING, EmployeeStatus.BLOCKED)
    ]
    for employee in [*employees, NO_SUCH_ID]:
        assert await access.visible(employee) == []
        assert await access.readable(employee, [document]) == frozenset()


async def test_ac15_document_that_is_not_ready_is_read_by_nobody(
    access, new_employee, new_document
):
    documents = [
        await new_document("company", status=status)
        for status in (DocumentStatus.PROCESSING, DocumentStatus.FAILED)
    ]
    for role in Role:
        employee = await new_employee(role)
        assert await access.visible(employee) == []
        assert await access.readable(employee, documents) == frozenset()


async def test_visible_lists_documents_from_oldest_to_newest(access, new_employee, new_document):
    newest_at = datetime.fromisoformat("2026-12-24T09:00+07:00")
    newest = await new_document("mới", created_at=newest_at)
    first, second = await new_document("một"), await new_document("hai")
    assert await access.visible(await new_employee()) == [
        VisibleDocument(first, "một", UPLOADED_AT),
        VisibleDocument(second, "hai", UPLOADED_AT),
        VisibleDocument(newest, "mới", newest_at),
    ]


async def test_ac16_department_change_applies_to_next_read(
    access, departments, new_document, db_session_factory, fake_redis
):
    await new_document("sales", department_ids=[departments.sales])
    await new_document("hr", department_ids=[departments.hr])
    identity = IdentityService(db_session_factory, fake_redis)
    await identity.bootstrap_admins([101])
    actor = await identity.get_principal(101)
    await identity.approve(actor, 102, "An", "Kinh doanh", Role.EMPLOYEE)
    cached = await identity.get_principal(102)
    # A change made while Redis cannot be reached leaves the cached profile as it was.
    unreachable_redis = Mock()
    unreachable_redis.pipeline.side_effect = RedisError
    identity_without_redis = IdentityService(db_session_factory, unreachable_redis)

    async def titles() -> set[str]:
        return {document.title for document in await access.visible(cached.employee_id)}

    assert await titles() == {"sales"}
    await identity_without_redis.set_department(actor, 102, "Nhân sự")
    assert await titles() == {"hr"}
    await identity_without_redis.set_role(actor, 102, Role.DIRECTOR)
    assert await titles() == {"sales", "hr"}
    await identity_without_redis.block(actor, 102)
    assert await titles() == set()
    assert await identity.get_principal(102) == cached


async def test_readable_drops_deleted_replaced_and_forbidden_ids(
    access, departments, new_employee, new_document, db_session_factory
):
    employee = await new_employee(department_id=departments.sales)
    kept, deleted, replaced = [await new_document(title) for title in ("một", "hai", "ba")]
    forbidden = await new_document("bốn", department_ids=[departments.sales])
    replacement = await new_document("ba", status=DocumentStatus.PROCESSING, replaces_id=replaced)
    await new_document("not asked for")
    ids = [kept, deleted, replaced, forbidden, replacement, NO_SUCH_ID]
    assert await access.readable(employee, ids) == {kept, deleted, replaced, forbidden}

    async with db_session_factory.begin() as session:
        await session.execute(delete(Document).where(Document.id == deleted))
        # As when a replacement is finished: with `replaces_id` it would be deleted as well.
        await session.execute(
            update(Document)
            .where(Document.id == replacement)
            .values(status=DocumentStatus.READY, replaces_id=None)
        )
        await session.execute(delete(Document).where(Document.id == replaced))
        await session.execute(
            update(Document).where(Document.id == forbidden).values(department_ids=[departments.hr])
        )
    assert await access.readable(employee, ids) == {kept, replacement}


async def test_ac14_hidden_document_with_the_same_name_changes_nothing(
    access, admin, departments, new_employee, new_document, db_session_factory
):
    """Hidden documents are uploaded on an earlier day, earlier the same day, and in between."""
    hidden = [
        await new_document(
            title, department_ids=[departments.hr], created_at=datetime.fromisoformat(uploaded_at)
        )
        for title, uploaded_at in (
            ("QUY ĐỊNH", "2026-12-22T09:00+07:00"),
            ("Quy định", "2026-12-23T08:00+07:00"),
            ("Quy định", "2026-12-23T10:00+07:00"),
            ("bảng giá", "2026-12-23T08:00+07:00"),
        )
    ]
    first = await new_document("Quy định")
    second = await new_document(
        "Quy định", created_at=datetime.fromisoformat("2026-12-23T11:00+07:00")
    )
    prices = await new_document("Bảng giá")
    day = date(2026, 12, 23)
    expected = {
        first: DocumentLabel("Quy định", day, show_date=True, number=1),
        second: DocumentLabel("Quy định", day, show_date=True, number=2),
        prices: DocumentLabel("Bảng giá", day, show_date=False, number=None),
    }
    employee = await new_employee(department_id=departments.sales)
    assert document_labels(await access.visible(employee), VIETNAM) == expected
    # The hidden documents do change the names for somebody who may read them.
    labels_of_admin = document_labels(await access.visible(admin), VIETNAM)
    assert [labels_of_admin[key].number for key in (first, second, prices)] == [2, 4, 2]

    async with db_session_factory.begin() as session:
        await session.execute(delete(Document).where(Document.id.in_(hidden)))
    assert document_labels(await access.visible(employee), VIETNAM) == expected
