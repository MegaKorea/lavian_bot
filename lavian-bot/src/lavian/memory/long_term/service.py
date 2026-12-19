"""Owner-scoped reads and removals. Extraction is not part of Telegram dispatch."""

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lavian.db.models import MemoryItem


class MemoryService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]):
        self.sessions = sessions

    async def relevant_for(self, owner_id: int, query: str, limit: int) -> list[MemoryItem]:
        items, _ = await self.list(owner_id, limit=limit)
        return items

    async def list(
        self, owner_id: int, *, offset: int = 0, limit: int = 10
    ) -> tuple[list[MemoryItem], int]:
        owner = MemoryItem.employee_id == owner_id
        async with self.sessions() as session:
            count = await session.scalar(select(func.count(MemoryItem.id)).where(owner))
            rows = await session.scalars(
                select(MemoryItem)
                .where(owner)
                .order_by(MemoryItem.updated_at.desc(), MemoryItem.id.desc())
                .offset(offset)
                .limit(limit)
            )
            return list(rows), count or 0

    async def delete(self, owner_id: int, item_id: int) -> bool:
        async with self.sessions.begin() as session:
            return (
                await session.scalar(
                    delete(MemoryItem)
                    .where(MemoryItem.employee_id == owner_id, MemoryItem.id == item_id)
                    .returning(MemoryItem.id)
                )
                is not None
            )

    async def delete_all(self, owner_id: int) -> int:
        async with self.sessions.begin() as session:
            ids = await session.scalars(
                delete(MemoryItem)
                .where(MemoryItem.employee_id == owner_id)
                .returning(MemoryItem.id)
            )
            return len(ids.all())

    async def delete_by_source(self, owner_id: int, session_id: UUID, turn: int) -> int:
        async with self.sessions.begin() as session:
            ids = await session.scalars(
                delete(MemoryItem)
                .where(
                    MemoryItem.employee_id == owner_id,
                    MemoryItem.source_session_id == session_id,
                    MemoryItem.source_turn == turn,
                )
                .returning(MemoryItem.id)
            )
            return len(ids.all())
