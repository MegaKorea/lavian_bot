"""The Celery tasks. They run asynchronous services on the event loop of the worker process."""

import asyncio
import time
from collections.abc import Coroutine
from datetime import timedelta
from typing import Any, Final
from uuid import UUID

import structlog
from celery.exceptions import (  # type: ignore[import-untyped]
    Reject,
    Retry,
    SoftTimeLimitExceeded,
)
from kombu.exceptions import OperationalError

from lavian.knowledge.ingestion import processing_limits
from lavian.llm.gateway import LLMUnavailable
from lavian.memory.long_term.snapshots import MemoryLockTimeout
from lavian.worker.celery_app import (
    EXTRACT_HARD_LIMIT_SECONDS,
    EXTRACT_SOFT_LIMIT_SECONDS,
    PURGE_TASK,
    SWEEP_TASK,
    DocumentServices,
    app,
    drain_loop,
    worker_services,
)
from lavian.worker.errors import is_connection_error
from lavian.worker.queue import EXTRACT_TASK, INGEST_TASK

log = structlog.get_logger()

EXTRACT_MAX_RETRIES: Final = 2
# As long as a lost `memlock` lives; all attempts are well within the life of a snapshot.
RETRY_DELAY_SECONDS: Final = 30
# Sending a retry needs the broker, which may be lost together with what made the attempt fail.
# After an attempt of MEMORY_EXTRACT_TIMEOUT_SECONDS, this still ends before the soft limit.
RETRY_SEND_SECONDS: Final = 12
RETRY_SEND_INTERVAL_SECONDS: Final = 1
PURGE_TIMEOUT_SECONDS: Final = 300
# How long before Celery's soft limit, which not every pool enforces, the loop ends the work on a
# document. By then the ingestor has given up by itself and the report has been sent.
INGEST_MARGIN_SECONDS: Final = 10
# Less than the time until the next sweep.
SWEEP_TIMEOUT_SECONDS: Final = 240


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
    """Tell whether the soft limit must have interrupted the attempt.

    The gateway turns every error into `LLMUnavailable`, also `SoftTimeLimitExceeded`, and so does
    redis-py with its `ConnectionError` while it connects. A genuine failure cannot come this
    late: the task's own timeout is shorter. One second is allowed for Celery having started to
    count earlier.
    """
    return time.monotonic() - started >= EXTRACT_SOFT_LIMIT_SECONDS - 1


def _temporary_failure(error: Exception) -> str | None:
    """Return the log event of a failure that may be gone after a while, None for any other."""
    # `MemoryLockTimeout` is a `TimeoutError` too, but nothing had been running too long.
    if isinstance(error, TimeoutError) and not isinstance(error, MemoryLockTimeout):
        return "memory.extract.timeout"
    if isinstance(error, LLMUnavailable | MemoryLockTimeout) or is_connection_error(error):
        return "memory.extract.unavailable"
    return None


def _send_retry(task: Any, error: Exception, started: float) -> Retry:
    """Send the next attempt to the broker, waiting for it if it is unreachable for a moment.

    `Task.retry` raises `Reject` if it cannot send, after which Celery drops the task. A longer
    retry policy does not help: Celery gives up after the connection timeout of 4 seconds.
    """
    # Bounded by the soft limit here as well, because not every pool enforces it.
    give_up_at = min(time.monotonic() + RETRY_SEND_SECONDS, started + EXTRACT_SOFT_LIMIT_SECONDS)
    while True:
        try:
            return task.retry(
                exc=error,
                countdown=RETRY_DELAY_SECONDS,
                retry_policy={"max_retries": 0},
                throw=False,
            )
        except Reject as rejected:
            unreachable = isinstance(rejected.reason, OperationalError)
            if not unreachable or time.monotonic() >= give_up_at:
                raise
        time.sleep(RETRY_SEND_INTERVAL_SECONDS)


def _end_failed_attempt(task: Any, error: Exception, started: float, task_log: Any) -> None:
    """Raise what ends an attempt that `error` has stopped, after logging how it ends."""
    event = _temporary_failure(error)
    if event is None:
        raise error
    if not isinstance(error, TimeoutError) and _soft_limit_reached(started):
        task_log.error("memory.extract.soft_limit", status="failed")
        return
    retry = None
    if task.request.retries < task.max_retries:
        try:
            retry = _send_retry(task, error, started)
        except (Reject, SoftTimeLimitExceeded) as unsent:
            reason = unsent.reason if isinstance(unsent, Reject) else unsent
            task_log.error(
                "memory.extract.retry_not_sent", error_type=type(reason).__name__, status="failed"
            )
    task_log.warning(event, error_type=type(error).__name__, status="retry" if retry else "failed")
    raise retry or error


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
    except Exception as error:
        _end_failed_attempt(self, error, started, task_log)


# Without the limits of the extraction: they are shorter than this task's own timeout.
@app.task(name=PURGE_TASK)  # type: ignore[untyped-decorator]
def purge_blocked_memories() -> None:
    """Delete the memories of employees blocked for longer than the retention period."""
    services = worker_services()
    retention = timedelta(days=services.settings.memory_retention_blocked_days)
    deleted = run_on_process_loop(services.memory.purge_blocked(retention), PURGE_TIMEOUT_SECONDS)
    log.info("memory.purge", task_name=PURGE_TASK, deleted=deleted)


# Its limits are in `task_annotations`, because they follow a setting. It is not retried: the
# administrator does that, or `sweep_documents` if no worker has got as far as taking the document.
@app.task(name=INGEST_TASK)  # type: ignore[untyped-decorator]
def ingest_document(document_id: int) -> None:
    """Process one document and report the result to the person responsible for it."""
    services = worker_services()
    if services.documents is None:
        # The document stays as it is, for `sweep_documents` once documents are turned on again.
        log.info("documents.turned_off", task_name=INGEST_TASK, document_id=document_id)
        return
    limit = processing_limits(services.settings).soft_limit_seconds - INGEST_MARGIN_SECONDS
    run_on_process_loop(_ingest(services.documents, document_id), limit)


async def _ingest(documents: DocumentServices, document_id: int) -> None:
    if outcome := await documents.ingestor.ingest(document_id):
        await documents.reporter.send(outcome)


@app.task(name=SWEEP_TASK)  # type: ignore[untyped-decorator]
def sweep_documents() -> None:
    """Take care of documents that were forgotten, and report those that failed."""
    services = worker_services()
    if services.documents is None:
        log.info("documents.turned_off", task_name=SWEEP_TASK)
        return
    run_on_process_loop(_sweep(services.documents), SWEEP_TIMEOUT_SECONDS)


async def _sweep(documents: DocumentServices) -> None:
    outcomes = await documents.ingestor.sweep()
    try:
        while outcomes:
            await documents.reporter.send(outcomes.pop(0))
    finally:
        # Not empty if the time was over. The next sweep does not report these documents again.
        for outcome in outcomes:
            log.warning(
                "documents.report_failed", document_id=outcome.document_id, reason="skipped"
            )
