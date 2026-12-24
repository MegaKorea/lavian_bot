"""Queries on `memory_items`. Everything except the retention purge is scoped to one owner."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy import ColumnElement, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from lavian.core import clock
from lavian.db.models import Employee, EmployeeStatus
from lavian.db.models import MemoryItem as MemoryRow
from lavian.i18n.types import Lang
from lavian.memory.long_term.types import LocalizedText, MemoryCategory, MemoryItem, SourceRef

_MAX_BIGINT: Final = 2**63 - 1


def _is_possible_id(item_id: int) -> bool:
    """IDs come from a model or a button; the driver raises for one that is not a bigint."""
    return 0 < item_id <= _MAX_BIGINT


def _to_item(row: MemoryRow) -> MemoryItem:
    return MemoryItem(
        id=row.id,
        content=LocalizedText.from_json(row.content),
        source_language=row.source_language,
        category=row.category,
        source=SourceRef(row.source_session_id, row.source_turn, row.source_at),
        updated_at=row.updated_at,
    )


class MemoryRepository:
    """Runs in the transaction of the given session; the caller commits."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def count(self, owner_id: int) -> int:
        total = await self._session.scalar(
            select(func.count(MemoryRow.id)).where(MemoryRow.employee_id == owner_id)
        )
        return total or 0

    async def get_many(self, owner_id: int, item_ids: Sequence[int]) -> list[MemoryItem]:
        """Return the items that exist and belong to the owner, newest first."""
        possible_ids = [item_id for item_id in item_ids if _is_possible_id(item_id)]
        if not possible_ids:
            return []
        rows = await self._session.scalars(
            select(MemoryRow)
            .where(MemoryRow.employee_id == owner_id, MemoryRow.id.in_(possible_ids))
            .order_by(MemoryRow.updated_at.desc(), MemoryRow.id.desc())
        )
        return [_to_item(row) for row in rows]

    async def add(
        self,
        owner_id: int,
        content: LocalizedText,
        source_language: Lang | None,
        category: MemoryCategory,
        source: SourceRef,
    ) -> int:
        """Store an item and return its ID."""
        result = await self._session.execute(
            insert(MemoryRow)
            .values(
                employee_id=owner_id,
                content=content.to_json(),
                source_language=source_language,
                category=category,
                source_session_id=source.session_id,
                source_turn=source.turn,
                source_at=source.at,
            )
            .returning(MemoryRow.id)
        )
        return result.scalar_one()

    async def update(
        self,
        owner_id: int,
        item_id: int,
        content: LocalizedText,
        source_language: Lang | None,
        category: MemoryCategory,
        source: SourceRef,
    ) -> bool:
        """Replace the content; False if the owner has no such item or a later turn wrote it.

        The same statement moves the source to the given turn, so that forgetting the turn also
        removes what it merged into the item. A late retry of an older turn changes nothing:
        its text would overwrite newer content under a source that did not write it.
        """
        if not _is_possible_id(item_id):
            return False
        updated_id = await self._session.scalar(
            update(MemoryRow)
            .where(
                MemoryRow.employee_id == owner_id,
                MemoryRow.id == item_id,
                MemoryRow.source_at <= source.at,
            )
            .values(
                content=content.to_json(),
                source_language=source_language,
                category=category,
                source_session_id=source.session_id,
                source_turn=source.turn,
                source_at=source.at,
            )
            .returning(MemoryRow.id)
            .execution_options(synchronize_session=False)
        )
        return updated_id is not None

    async def delete(
        self, owner_id: int, item_id: int, *, unless_written_after: datetime | None = None
    ) -> bool:
        """Delete one item; False if nothing was deleted.

        With `unless_written_after`, an item whose source is a later turn is kept.
        """
        if not _is_possible_id(item_id):
            return False
        conditions = [MemoryRow.employee_id == owner_id, MemoryRow.id == item_id]
        if unless_written_after is not None:
            conditions.append(MemoryRow.source_at <= unless_written_after)
        return await self._delete_where(*conditions) > 0

    async def delete_all(self, owner_id: int) -> int:
        return await self._delete_where(MemoryRow.employee_id == owner_id)

    async def delete_by_source(self, owner_id: int, session_id: UUID, turn: int) -> int:
        """Delete the items whose latest contribution came from this turn."""
        return await self._delete_where(
            MemoryRow.employee_id == owner_id,
            MemoryRow.source_session_id == session_id,
            MemoryRow.source_turn == turn,
        )

    async def purge_for_blocked(self, older_than: timedelta) -> int:
        """Delete the items of employees blocked for longer than this. Only for the worker."""
        # An unblocked employee may still have an old `blocked_at`, so the status counts too.
        blocked_ids = select(Employee.id).where(
            Employee.status == EmployeeStatus.BLOCKED,
            Employee.blocked_at < clock.now() - older_than,
        )
        return await self._delete_where(MemoryRow.employee_id.in_(blocked_ids))

    async def _delete_where(self, *conditions: ColumnElement[bool]) -> int:
        ids = await self._session.scalars(
            delete(MemoryRow)
            .where(*conditions)
            .returning(MemoryRow.id)
            .execution_options(synchronize_session=False)
        )
        return len(ids.all())

    # Last, because in the rest of the class body `list` means this method.
    async def list(self, owner_id: int, offset: int, limit: int) -> tuple[list[MemoryItem], int]:
        """Return one page, newest first, and the number of items on all pages."""
        rows = await self._session.scalars(
            select(MemoryRow)
            .where(MemoryRow.employee_id == owner_id)
            .order_by(MemoryRow.updated_at.desc(), MemoryRow.id.desc())
            .offset(offset)
            .limit(limit)
        )
        items = [_to_item(row) for row in rows]
        # A partial first page already contains the entire result. Avoid a second
        # database round trip on the chat path, especially for new employees.
        if offset == 0 and len(items) < limit:
            return items, len(items)
        return items, await self.count(owner_id)
