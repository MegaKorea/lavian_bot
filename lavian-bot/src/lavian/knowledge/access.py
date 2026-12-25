"""Which documents an employee may read, and how those with the same name are told apart.

The condition exists only in `select_visible`. Whatever reads documents for an employee starts
from it: the search, the list of documents and the check of an open conversation.
"""

from collections import Counter, defaultdict
from collections.abc import Collection, Sequence
from datetime import date, datetime
from typing import Final
from zoneinfo import ZoneInfo

from sqlalchemy import Select, Text, and_, any_, cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lavian.db.models import Document as DocumentRow
from lavian.db.models import DocumentScope, DocumentStatus, Employee, EmployeeStatus, Role
from lavian.knowledge.types import DocumentLabel, VisibleDocument

_READ_EVERYTHING: Final = (Role.DIRECTOR, Role.ADMIN)


def select_visible(employee_id: int) -> Select[int, str, datetime]:
    """Select the fields of `VisibleDocument` for each document the employee may read right now.

    The role, department and status come from `employees` in the same statement, never from a
    cached `Principal`, so a change applies to the next read (AC-16). An employee who is unknown
    or not active gets no rows.
    """
    in_scope = or_(
        Employee.role.in_(_READ_EVERYTHING),
        DocumentRow.scope == DocumentScope.COMPANY,
        and_(
            DocumentRow.scope == DocumentScope.DEPARTMENTS,
            Employee.department_id == any_(DocumentRow.department_ids),
        ),
        and_(
            DocumentRow.scope == DocumentScope.ROLES,
            cast(Employee.role, Text) == any_(DocumentRow.roles),
        ),
    )
    return (
        select(DocumentRow.id, DocumentRow.title, DocumentRow.created_at)
        .join(Employee, and_(Employee.id == employee_id, Employee.status == EmployeeStatus.ACTIVE))
        .where(DocumentRow.status == DocumentStatus.READY, in_scope)
    )


class DocumentAccess:
    """Reads documents with the rights that the employee has at that moment."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def visible(self, employee_id: int) -> list[VisibleDocument]:
        """Return every document that the employee may read, oldest first."""
        statement = select_visible(employee_id).order_by(DocumentRow.created_at, DocumentRow.id)
        async with self._sessions() as session:
            rows = await session.execute(statement)
            return [VisibleDocument(*row) for row in rows]

    async def readable(self, employee_id: int, document_ids: Collection[int]) -> frozenset[int]:
        """Return the given documents without those deleted, replaced or no longer allowed."""
        if not document_ids:
            return frozenset()
        statement = (
            select_visible(employee_id)
            .with_only_columns(DocumentRow.id)
            .where(DocumentRow.id.in_(document_ids))
        )
        async with self._sessions() as session:
            return frozenset(await session.scalars(statement))


def document_labels(
    documents: Sequence[VisibleDocument], timezone: ZoneInfo
) -> dict[int, DocumentLabel]:
    """Tell documents with the same name apart by upload date, and by number within a day.

    `documents` must be all those that one employee may read and no others, or the labels would
    reveal that another document exists (AC-15).
    """
    name_count = Counter(document.title.casefold() for document in documents)
    copies_by_day: defaultdict[tuple[str, date], list[VisibleDocument]] = defaultdict(list)
    for document in sorted(documents, key=lambda document: (document.uploaded_at, document.id)):
        day = document.uploaded_at.astimezone(timezone).date()
        copies_by_day[document.title.casefold(), day].append(document)

    return {
        document.id: DocumentLabel(
            title=document.title,
            uploaded_on=day,
            show_date=name_count[name] > 1,
            number=number if len(copies) > 1 else None,
        )
        for (name, day), copies in copies_by_day.items()
        for number, document in enumerate(copies, start=1)
    }
