"""How the bot hands a turn over to the worker (AC-10, AC-18)."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any, Final
from uuid import UUID

EXTRACT_TASK: Final = "lavian.extract_memory"
# A publish takes milliseconds, unless the broker hangs.
PUBLISHER_THREADS: Final = 4


class CeleryExtractionQueue:
    """`ExtractionQueue` on the Celery broker. The message holds IDs only, never content."""

    def __init__(self, app: Any) -> None:
        # Celery has no type information.
        self._app = app
        # Not asyncio's own threads: a broker that hangs would take them from everything else
        # that needs one, such as name resolution.
        self._executor = ThreadPoolExecutor(PUBLISHER_THREADS, thread_name_prefix="publisher")

    async def enqueue(self, employee_id: int, session_id: UUID, turn: int) -> None:
        """Publish the task; broker errors are left to the caller.

        Celery publishes with blocking I/O, which must not stop the bot's event loop. When this is
        cancelled, a task that still waits for a thread is never sent.
        """
        send = partial(self._app.send_task, EXTRACT_TASK, args=[employee_id, str(session_id), turn])
        await asyncio.get_running_loop().run_in_executor(self._executor, send)

    def close(self) -> None:
        """Drop the waiting tasks and close the connections, without waiting for the broker."""
        self._executor.shutdown(wait=False, cancel_futures=True)
        # Kombu shares the pool between all applications with this URL, so it must stay usable:
        # this closes the connections, but not the pool itself.
        pool = self._app.pool
        pool.resize(pool.limit, reset=True)
