"""How the bot hands a turn over to the worker (AC-10, AC-18)."""

import asyncio
from typing import Any, Final
from uuid import UUID

EXTRACT_TASK: Final = "lavian.extract_memory"


class CeleryExtractionQueue:
    """`ExtractionQueue` on the Celery broker. The message holds IDs only, never content."""

    def __init__(self, app: Any) -> None:
        # Celery has no type information.
        self._app = app

    async def enqueue(self, employee_id: int, session_id: UUID, turn: int) -> None:
        """Publish the task; broker errors are left to the caller.

        Celery publishes with blocking I/O, which must not stop the bot's event loop.
        """
        await asyncio.to_thread(
            self._app.send_task, EXTRACT_TASK, args=[employee_id, str(session_id), turn]
        )
