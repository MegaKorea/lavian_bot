"""Rules of DESIGN-001 and DESIGN-002, "Data model", enforced by the migrated database itself."""

from enum import StrEnum
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from lavian.core import clock
from lavian.db.models import (
    Base,
    Department,
    Document,
    DocumentFormat,
    DocumentPassage,
    DocumentScope,
    DocumentStatus,
    Employee,
    EmployeeStatus,
    MemoryCategory,
    MemoryItem,
    Role,
)
from lavian.i18n.types import Lang
from lavian.knowledge.types import PlaceKind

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


def _document(employee: Employee, **values: Any) -> Document:
    """Return a document for the whole company, unless `values` say otherwise."""
    defaults = {
        "title": "Quy định nghỉ phép",
        "file_format": DocumentFormat.PDF,
        "scope": DocumentScope.COMPANY,
        "responsible_id": employee.id,
    }
    return Document(**defaults | values)


async def _add_document(session: AsyncSession, employee: Employee, **values: Any) -> Document:
    document = _document(employee, **values)
    session.add(document)
    await session.flush()
    return document


def _passage(document: Document, ordinal: int = 1, **values: Any) -> DocumentPassage:
    defaults = {"content": "Mỗi năm 12 ngày.", "embedding": [0.5, 1.0]}
    return DocumentPassage(document_id=document.id, ordinal=ordinal, **defaults | values)


async def _assert_check_refuses(session: AsyncSession, row: Base, constraint: str) -> None:
    session.add(row)
    with pytest.raises(IntegrityError) as caught:
        await session.flush()
    assert caught.value.orig.sqlstate == CHECK_VIOLATION
    # With the quotes, so that a name with another prefix does not match.
    assert f'"{constraint}"' in str(caught.value.orig)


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
        ("document_status", DocumentStatus),
        ("document_scope", DocumentScope),
        ("document_format", DocumentFormat),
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
    item = _memory_item(employee, content)
    await _assert_check_refuses(db_session, item, "ck_memory_items_content_languages")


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


async def test_new_document_is_being_processed(db_session: AsyncSession) -> None:
    employee = await _add_employee(db_session)
    await _add_document(db_session, employee)
    columns = select(Document.status, Document.department_ids, Document.roles)
    stored = (await db_session.execute(columns)).one()
    assert tuple(stored) == (DocumentStatus.PROCESSING, [], [])


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"scope": DocumentScope.DEPARTMENTS}, "ck_documents_departments_scope"),
        ({"department_ids": [1]}, "ck_documents_departments_scope"),
        ({"scope": DocumentScope.ROLES}, "ck_documents_roles_scope"),
        ({"roles": [Role.EMPLOYEE]}, "ck_documents_roles_scope"),
        ({"scope": DocumentScope.ROLES, "roles": ["root"]}, "ck_documents_known_roles"),
        # Administrators read every document, so a scope never names them.
        (
            {"scope": DocumentScope.ROLES, "roles": [Role.EMPLOYEE, Role.ADMIN]},
            "ck_documents_known_roles",
        ),
    ],
)
async def test_ac15_scope_must_name_exactly_its_readers(
    db_session: AsyncSession, values: dict[str, Any], constraint: str
) -> None:
    employee = await _add_employee(db_session)
    await _assert_check_refuses(db_session, _document(employee, **values), constraint)


@pytest.mark.parametrize(
    ("place_kind", "place", "constraint"),
    [
        (PlaceKind.PAGE, None, "ck_document_passages_place_with_kind"),
        (None, "3", "ck_document_passages_place_with_kind"),
        ("row", "3", "ck_document_passages_place_kind"),
    ],
)
async def test_passage_place_must_be_complete_and_known(
    db_session: AsyncSession, place_kind: str | None, place: str | None, constraint: str
) -> None:
    document = await _add_document(db_session, await _add_employee(db_session))
    passage = _passage(document, place_kind=place_kind, place=place)
    await _assert_check_refuses(db_session, passage, constraint)


async def test_passages_keep_place_and_embeddings_of_any_size(db_session: AsyncSession) -> None:
    document = await _add_document(db_session, await _add_employee(db_session))
    places = [(kind.value, "3") for kind in PlaceKind] + [(None, None)]
    expected = [(*place, [0.5, -1.0] * size) for size, place in enumerate(places, start=1)]
    db_session.add_all(
        _passage(document, ordinal, place_kind=kind, place=place, embedding=embedding)
        for ordinal, (kind, place, embedding) in enumerate(expected)
    )
    await db_session.flush()

    stored = await db_session.execute(
        select(
            DocumentPassage.place_kind, DocumentPassage.place, DocumentPassage.embedding
        ).order_by(DocumentPassage.ordinal)
    )
    assert [tuple(row) for row in stored] == expected


async def test_document_delete_cascades_to_passages_and_waiting_replacement(
    db_session: AsyncSession,
) -> None:
    employee = await _add_employee(db_session)
    deleted = await _add_document(db_session, employee)
    kept = await _add_document(db_session, employee)
    await _add_document(db_session, employee, replaces_id=deleted.id)
    db_session.add_all([_passage(deleted, 1), _passage(deleted, 2), _passage(kept)])
    await db_session.flush()

    await db_session.execute(delete(Document).where(Document.id == deleted.id))

    assert (await db_session.scalars(select(Document.id))).all() == [kept.id]
    assert (await db_session.scalars(select(DocumentPassage.document_id))).all() == [kept.id]
