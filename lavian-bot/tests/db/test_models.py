"""Rules of DESIGN-001, "Data model", enforced by the migrated database itself."""

from enum import StrEnum
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from lavian.core import clock
from lavian.db.models import (
    Department,
    Employee,
    EmployeeStatus,
    MemoryCategory,
    MemoryItem,
    Role,
)
from lavian.i18n.types import Lang

pytestmark = pytest.mark.db

# https://www.postgresql.org/docs/16/errcodes-appendix.html
UNIQUE_VIOLATION = "23505"
CHECK_VIOLATION = "23514"
INVALID_TEXT_REPRESENTATION = "22P02"

CONTENT = {"vi": "Thích cà phê.", "en": "Likes coffee.", "id": "Suka kopi."}


def _memory_item(employee: Employee, content: dict[str, str] = CONTENT) -> MemoryItem:
    return MemoryItem(
        employee_id=employee.id,
        content=content,
        category=MemoryCategory.PREFERENCE,
        source_session_id=uuid4(),
        source_turn=1,
        source_at=clock.now(),
    )


async def _add_employee(session: AsyncSession, telegram_user_id: int = 1) -> Employee:
    employee = Employee(telegram_user_id=telegram_user_id)
    session.add(employee)
    await session.flush()
    return employee


async def _enum_labels(session: AsyncSession, name: str) -> list[str]:
    labels = await session.scalars(
        text(
            "SELECT enumlabel FROM pg_enum JOIN pg_type ON pg_type.oid = enumtypid"
            " WHERE typname = :name ORDER BY enumsortorder"
        ),
        {"name": name},
    )
    return list(labels)


@pytest.mark.parametrize(
    ("name", "enum_class"),
    [
        ("ui_language", Lang),
        ("employee_role", Role),
        ("employee_status", EmployeeStatus),
        ("memory_category", MemoryCategory),
    ],
)
async def test_enum_labels_match_python_enums(
    db_session: AsyncSession, name: str, enum_class: type[StrEnum]
) -> None:
    assert await _enum_labels(db_session, name) == [item.value for item in enum_class]


async def test_ac4_employee_role_enum_has_four_roles(db_session: AsyncSession) -> None:
    roles = ["employee", "manager", "director", "admin"]
    assert await _enum_labels(db_session, "employee_role") == roles

    department = Department(name="Kế toán")
    db_session.add(department)
    await db_session.flush()
    db_session.add_all(
        Employee(
            telegram_user_id=number,
            full_name=f"Nhân viên {number}",
            department_id=department.id,
            role=Role(role),
            status=EmployeeStatus.ACTIVE,
        )
        for number, role in enumerate(roles, start=1)
    )
    await db_session.commit()

    stored = await db_session.execute(
        select(Employee.full_name, Department.name, Employee.role, Employee.status)
        .join(Department)
        .order_by(Employee.telegram_user_id)
    )
    assert [tuple(row) for row in stored] == [
        (f"Nhân viên {number}", "Kế toán", role, "active")
        for number, role in enumerate(roles, start=1)
    ]


async def test_new_employee_is_pending_with_lowest_role(db_session: AsyncSession) -> None:
    await _add_employee(db_session)
    stored = (await db_session.execute(select(Employee.role, Employee.status))).one()
    assert tuple(stored) == (Role.EMPLOYEE, EmployeeStatus.PENDING)


async def test_memory_item_cascade_on_employee_delete(db_session: AsyncSession) -> None:
    deleted = await _add_employee(db_session, 1)
    kept = await _add_employee(db_session, 2)
    db_session.add_all([_memory_item(deleted), _memory_item(deleted), _memory_item(kept)])
    await db_session.flush()

    await db_session.execute(delete(Employee).where(Employee.id == deleted.id))

    remaining = await db_session.execute(select(MemoryItem.employee_id, MemoryItem.content))
    assert [tuple(row) for row in remaining] == [(kept.id, CONTENT)]


# Each case commits the same first name, so it also fails if an earlier case was not undone.
@pytest.mark.parametrize("duplicate", ["Kế toán", "kế toán", "KẾ TOÁN"])
async def test_department_name_unique_case_insensitive(
    db_session: AsyncSession, duplicate: str
) -> None:
    db_session.add(Department(name="Kế toán"))
    await db_session.commit()

    db_session.add(Department(name=duplicate))
    with pytest.raises(IntegrityError) as caught:
        await db_session.commit()
    assert caught.value.orig.sqlstate == UNIQUE_VIOLATION
    await db_session.rollback()

    assert (await db_session.scalars(select(Department.name))).all() == ["Kế toán"]


@pytest.mark.parametrize("missing", list(Lang))
async def test_ac23_memory_content_requires_all_three_languages(
    db_session: AsyncSession, missing: Lang
) -> None:
    employee = await _add_employee(db_session)
    content = {lang: sentence for lang, sentence in CONTENT.items() if lang != missing}
    db_session.add(_memory_item(employee, content))
    with pytest.raises(IntegrityError) as caught:
        await db_session.flush()
    assert caught.value.orig.sqlstate == CHECK_VIOLATION
    # With the quotes, so that a name with another prefix does not match.
    assert '"ck_memory_items_content_languages"' in str(caught.value.orig)


async def test_ac21_preferred_language_enum_rejects_unknown_code(
    db_session: AsyncSession,
) -> None:
    employee = await _add_employee(db_session)
    languages = select(Employee.preferred_language, Employee.telegram_language_code)
    assert tuple((await db_session.execute(languages)).one()) == (None, None)

    employee.preferred_language = Lang.ID
    employee.telegram_language_code = "zh-hans"  # stored as received (AC-20)
    await db_session.commit()
    with pytest.raises(DBAPIError) as caught:
        await db_session.execute(text("UPDATE employees SET preferred_language = 'fr'"))
    assert caught.value.orig.sqlstate == INVALID_TEXT_REPRESENTATION
    await db_session.rollback()

    assert tuple((await db_session.execute(languages)).one()) == (Lang.ID, "zh-hans")
