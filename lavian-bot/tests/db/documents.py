"""What the tests of documents share: preparing rows, and transactions that meet each other."""

import asyncio
from contextlib import asynccontextmanager
from itertools import count

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from lavian.db.models import Document as DocumentRow
from lavian.db.models import DocumentPassage, Employee
from lavian.identity.types import EmployeeStatus, Principal, Role
from lavian.knowledge.types import DocumentFormat, DocumentScope, DocumentStatus, RejectReason

SYSTEM_FAILURE = {"status": DocumentStatus.FAILED, "failure": RejectReason.SYSTEM.value}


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
        """Return every column of every document, in the order in which they were added."""
        async with self._sessions() as session:
            rows = await session.execute(select(DocumentRow.__table__).order_by(DocumentRow.id))
            return {row.id: dict(row._mapping) for row in rows}

    async def documents_with_passages(self) -> set[int]:
        async with self._sessions() as session:
            return set(await session.scalars(select(DocumentPassage.document_id)))


class StoppingSession(AsyncSession):
    """Stops right before COMMIT, when its transaction holds all the locks that it needs."""

    @asynccontextmanager
    async def begin(self):
        async with super().begin():
            yield
            await self.flush()
            self.info["stopped"].set()
            await self.info["released"].wait()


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
