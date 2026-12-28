"""How the bot hands work over to the worker (AC-10, AC-18; REQ-002 AC-2)."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any, Final
from uuid import UUID

EXTRACT_TASK: Final = "lavian.extract_memory"
INGEST_TASK: Final = "lavian.ingest_document"
# Separate from everything else, because one document may take many minutes.
DOCUMENTS_QUEUE: Final = "documents"
# A publish takes milliseconds, unless the broker hangs.
PUBLISHER_THREADS: Final = 4


class CeleryPublisher:
    """Sends tasks without blocking the event loop. All queues of a process share one."""

    def __init__(self, app: Any) -> None:
        # Celery has no type information.
        self._app = app
        # Not asyncio's own threads: a broker that hangs would take them from everything else
        # that needs one, such as name resolution.
        self._executor = ThreadPoolExecutor(PUBLISHER_THREADS, thread_name_prefix="publisher")

    async def send(self, task: str, *args: int | str, **options: Any) -> None:
        """Publish the task; broker errors are left to the caller.

        Celery publishes with blocking I/O, which must not stop the bot's event loop. When this is
        cancelled, a task that still waits for a thread is never sent.
        """
        send = partial(self._app.send_task, task, args=list(args), **options)
        await asyncio.get_running_loop().run_in_executor(self._executor, send)

    def close(self) -> None:
        """Drop the waiting tasks and close the connections, without waiting for the broker.

        May be called again.
        """
        self._executor.shutdown(wait=False, cancel_futures=True)
        # Kombu shares the pool between all applications with this URL, so it must stay usable:
        # this closes the connections, but not the pool itself.
        pool = self._app.pool
        pool.resize(pool.limit, reset=True)


class CeleryExtractionQueue:
    """`ExtractionQueue` on the Celery broker. The message holds IDs only, never content."""

    def __init__(self, publisher: CeleryPublisher) -> None:
        self._publisher = publisher

    async def enqueue(self, employee_id: int, session_id: UUID, turn: int) -> None:
        await self._publisher.send(EXTRACT_TASK, employee_id, str(session_id), turn)

    def close(self) -> None:
        """Close the publisher, also for the other queues that share it."""
        self._publisher.close()


class CeleryIngestionQueue:
    """`IngestionQueue` on the Celery broker. The message holds the ID only."""

    def __init__(self, publisher: CeleryPublisher) -> None:
        self._publisher = publisher

    async def enqueue(self, document_id: int) -> None:
        await self._publisher.send(INGEST_TASK, document_id, queue=DOCUMENTS_QUEUE)

    def close(self) -> None:
        """Close the publisher, also for the other queues that share it."""
        self._publisher.close()
