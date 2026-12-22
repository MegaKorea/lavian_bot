"""The Celery tasks. They run asynchronous services on the event loop of the worker process."""

import asyncio
import time
from collections.abc import Coroutine
from datetime import timedelta
from typing import Any, Final
from uuid import UUID

import structlog
from celery.exceptions import SoftTimeLimitExceeded  # type: ignore[import-untyped]

from lavian.llm.gateway import LLMUnavailable
from lavian.memory.long_term.snapshots import MemoryLockTimeout
from lavian.worker.celery_app import (
    EXTRACT_HARD_LIMIT_SECONDS,
    EXTRACT_SOFT_LIMIT_SECONDS,
    PURGE_TASK,
    app,
    drain_loop,
    worker_services,
)
from lavian.worker.queue import EXTRACT_TASK

log = structlog.get_logger()

EXTRACT_MAX_RETRIES: Final = 2
# As long as a lost `memlock` lives; all attempts are well within the life of a snapshot.
RETRY_DELAY_SECONDS: Final = 30
PURGE_TIMEOUT_SECONDS: Final = 300


def run_on_process_loop[T](coro: Coroutine[Any, Any, T], timeout: float) -> T:
    """Run the coroutine on the loop of this process and leave the loop clean.

    After `timeout` seconds the coroutine is cancelled on the loop, so that its cleanup runs:
    it rolls back and releases its locks before the `TimeoutError` is raised.
    """
    loop = worker_services().loop
    try:
        return loop.run_until_complete(asyncio.wait_for(coro, timeout))
    finally:
        try:
            drain_loop(loop)
        except SoftTimeLimitExceeded:
            # Sent at most once per task, so nothing interrupts the second attempt.
            drain_loop(loop)
            raise


def _soft_limit_reached(started: float) -> bool:
    """Tell whether the soft limit must have interrupted the model call.

    The gateway turns every error into `LLMUnavailable`, also `SoftTimeLimitExceeded`. A genuine
    failure cannot come this late: the task's own timeout is shorter. One second is allowed for
    Celery having started to count earlier.
    """
    return time.monotonic() - started >= EXTRACT_SOFT_LIMIT_SECONDS - 1


@app.task(  # type: ignore[untyped-decorator]
    bind=True,
    name=EXTRACT_TASK,
    max_retries=EXTRACT_MAX_RETRIES,
    soft_time_limit=EXTRACT_SOFT_LIMIT_SECONDS,
    time_limit=EXTRACT_HARD_LIMIT_SECONDS,
)
def extract_memory(self: Any, employee_id: int, session_id: str, turn: int) -> None:
    """Extract one turn into long-term memory.

    Only temporary failures are retried. A retry after the snapshot has expired does nothing.
    """
    services = worker_services()
    task_log = log.bind(employee_id=employee_id, task_name=self.name, task_id=self.request.id)
    started = time.monotonic()
    try:
        run_on_process_loop(
            services.extractor.extract(employee_id, UUID(session_id), turn),
            services.settings.memory_extract_timeout_seconds,
        )
    except SoftTimeLimitExceeded:
        task_log.error("memory.extract.soft_limit", status="failed")
    except (LLMUnavailable, TimeoutError) as error:
        if isinstance(error, LLMUnavailable) and _soft_limit_reached(started):
            task_log.error("memory.extract.soft_limit", status="failed")
            return
        # `MemoryLockTimeout` is a `TimeoutError` too, but nothing had been running too long.
        timed_out = isinstance(error, TimeoutError) and not isinstance(error, MemoryLockTimeout)
        task_log.warning(
            "memory.extract.timeout" if timed_out else "memory.extract.unavailable",
            error_type=type(error).__name__,
            status="retry" if self.request.retries < self.max_retries else "failed",
        )
        raise self.retry(exc=error, countdown=RETRY_DELAY_SECONDS) from error


# Without the limits of the extraction: they are shorter than this task's own timeout.
@app.task(name=PURGE_TASK)  # type: ignore[untyped-decorator]
def purge_blocked_memories() -> None:
    """Delete the memories of employees blocked for longer than the retention period."""
    services = worker_services()
    retention = timedelta(days=services.settings.memory_retention_blocked_days)
    deleted = run_on_process_loop(services.memory.purge_blocked(retention), PURGE_TIMEOUT_SECONDS)
    log.info("memory.purge", task_name=PURGE_TASK, deleted=deleted)
