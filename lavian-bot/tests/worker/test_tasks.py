"""The tasks on the event loop of the worker process (AC-10, AC-13, AC-18)."""

import asyncio
import logging
from datetime import timedelta

import pytest
from celery.exceptions import SoftTimeLimitExceeded

from lavian.llm import litellm_client
from lavian.llm.gateway import LLMUnavailable
from lavian.llm.litellm_gateway import LiteLLMGateway
from lavian.memory.long_term import extraction as extraction_module
from lavian.memory.long_term.snapshots import MemoryLockTimeout
from lavian.worker import tasks
from lavian.worker.tasks import run_on_process_loop
from tests.memory.test_extraction import NIK, op_add, versions
from tests.worker.conftest import MARK, SESSION


def events(log_capture, name):
    return [record for record in log_capture.records if record["event"] == name]


def stall_first(monkeypatch, target, name, times):
    """Make the first `times` calls of an async method hang; return the list of calls."""
    original = getattr(target, name)
    calls = []

    async def method(*args, **kwargs):
        calls.append(args)
        if len(calls) <= times:
            await asyncio.Event().wait()
        return await original(*args, **kwargs)

    monkeypatch.setattr(target, name, method)
    return calls


# --- Normal runs ------------------------------------------------------------------------


def test_ac10_task_stores_the_fact_once(worker):
    worker.put()
    worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert worker.extract().state == "SUCCESS"  # delivered twice
    assert worker.stored == len(worker.llm.calls) == 1
    assert not worker.has_snapshot()
    worker.assert_clean()


def test_ac10_several_tasks_share_the_process_loop(worker, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("a task must not create a loop")

    monkeypatch.setattr(asyncio, "run", fail)
    monkeypatch.setattr(asyncio, "new_event_loop", fail)
    for turn in (1, 2, 3):
        worker.put(turn)
        worker.reply()
        assert worker.extract(turn).state == "SUCCESS"
        worker.assert_clean()
    assert worker.stored == 3


# --- Retries ----------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["timeout", "rate_limited"])
def test_llm_unavailable_retries_at_most_twice(worker, kind):
    worker.put()
    for _ in range(4):
        worker.llm.add(LLMUnavailable(kind), purpose="memory")
    result = worker.extract()
    assert result.state == "FAILURE"
    assert isinstance(result.result, LLMUnavailable)
    assert len(worker.llm.calls) == 3
    assert worker.stored == 0
    assert worker.has_snapshot()
    worker.assert_clean()


def test_ac10_retry_after_llm_failure_stores_once(worker):
    worker.put()
    worker.llm.add(LLMUnavailable("timeout"), purpose="memory")
    worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert (len(worker.llm.calls), worker.stored) == (2, 1)


def test_retry_is_delayed(worker, monkeypatch):
    delays = []

    def retry(*, exc, countdown, **options):
        delays.append(countdown)
        raise exc

    monkeypatch.setattr(tasks.extract_memory, "retry", retry)
    worker.put()
    worker.llm.add(LLMUnavailable("timeout"), purpose="memory")
    worker.extract()
    assert delays == [tasks.RETRY_DELAY_SECONDS]
    # Every attempt must find the snapshot.
    longest = tasks.EXTRACT_MAX_RETRIES * (tasks.RETRY_DELAY_SECONDS + 75) + 75
    assert longest < worker.services.settings.memory_snapshot_ttl_seconds


def test_lock_timeout_in_worker_retries_without_write(worker, log_capture):
    worker.lock.wait = 0.05
    worker.wait(worker.services.redis.set("memlock:1", "other"))
    worker.put()
    for _ in range(3):
        worker.reply()
    result = worker.extract()
    assert isinstance(result.result, MemoryLockTimeout)
    assert len(worker.llm.calls) == 3
    assert worker.sessions.ended == []
    assert worker.wait(worker.services.redis.get("memlock:1")) == "other"
    assert worker.has_snapshot()
    records = events(log_capture, "memory.extract.unavailable")
    assert [record["status"] for record in records] == ["retry", "retry", "failed"]


def test_lock_freed_before_the_retry(worker, monkeypatch):
    monkeypatch.setattr(worker.lock, "wait", 0.05)
    worker.wait(worker.services.redis.set("memlock:1", "other", px=80))
    worker.put()
    worker.reply(delay=0.0)
    worker.reply(delay=0.1)
    assert worker.extract().state == "SUCCESS"
    assert worker.stored == 1


@pytest.mark.parametrize("case", ["expired", "cancelled", "invalid"])
def test_expired_or_invalid_outcome_not_retried(worker, case, monkeypatch, log_capture):
    if case != "expired":
        worker.put()
    if case == "cancelled":
        complete = worker.llm.complete

        async def forget(*args, **kwargs):
            await worker.snapshots.delete_all(1)
            return await complete(*args, **kwargs)

        monkeypatch.setattr(worker.llm, "complete", forget)
    if case == "invalid":
        worker.llm.add(MARK, purpose="memory")
    else:
        worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert len(events(log_capture, f"memory.extract.{case}")) == 1
    assert len(worker.llm.calls) == (0 if case == "expired" else 1)
    assert worker.stored == 0
    assert not [record for record in log_capture.records if record["level"] == "error"]


def test_database_error_is_not_retried(worker, monkeypatch, log_capture):
    async def fail(*args):
        raise RuntimeError(MARK)

    worker.put()
    worker.reply()
    with monkeypatch.context() as patch:
        patch.setattr(worker.repository, "add", fail)
        assert worker.extract().state == "FAILURE"
    assert len(worker.llm.calls) == 1
    assert worker.sessions.ended == ["rollback"]
    assert worker.has_snapshot()
    assert MARK not in log_capture.text
    worker.assert_clean()
    worker.reply()
    assert worker.extract().state == "SUCCESS"


@pytest.mark.parametrize("session_id", ["not-a-uuid", "", "x" * 100_000, "\U0001f600"])
def test_malformed_session_id_is_not_retried(worker, session_id, log_capture):
    assert tasks.extract_memory.apply((1, session_id, 1)).state == "FAILURE"
    assert worker.llm.calls == []
    assert not session_id or session_id not in log_capture.text
    worker.assert_clean()


# --- Deadlines --------------------------------------------------------------------------


def test_extract_timeout_cancels_releases_lock_and_loop_reusable(worker, log_capture):
    worker.services.settings.memory_extract_timeout_seconds = 0.1
    worker.put()
    for _ in range(3):
        worker.reply(delay=30)
    assert isinstance(worker.extract().result, TimeoutError)
    assert len(worker.llm.calls) == 3
    records = events(log_capture, "memory.extract.timeout")
    assert [record["status"] for record in records] == ["retry", "retry", "failed"]
    assert worker.stored == 0
    worker.assert_clean()

    worker.services.settings.memory_extract_timeout_seconds = 45
    worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert worker.stored == 1


def test_ac13_task_timeout_during_the_write_rolls_back(worker, monkeypatch):
    worker.services.settings.memory_extract_timeout_seconds = 0.2
    stall_first(monkeypatch, worker.repository, "count", 1)
    worker.put()
    worker.reply()
    assert isinstance(worker.extract(retries=2).result, TimeoutError)
    assert worker.sessions.ended == ["rollback"]
    assert worker.has_snapshot()
    worker.assert_clean()


@pytest.mark.parametrize(("stalls", "state"), [(1, "SUCCESS"), (3, "FAILURE")])
def test_ac13_stalled_write_is_retried_not_reported_as_success(
    worker, monkeypatch, log_capture, stalls, state
):
    monkeypatch.setattr(extraction_module, "WRITE_TIMEOUT_SECONDS", 0.05)
    # Stalls after the item was written, but not committed.
    add = worker.repository.add
    calls = []

    async def stalling_add(*args):
        calls.append(args)
        await add(*args)
        if len(calls) <= stalls:
            await asyncio.Event().wait()

    monkeypatch.setattr(worker.repository, "add", stalling_add)
    worker.put()
    for _ in range(3):
        worker.reply()
    assert worker.extract().state == state
    success = state == "SUCCESS"
    assert worker.sessions.ended == ["rollback"] * stalls + ["commit"] * success
    assert worker.stored == success
    assert worker.has_snapshot() is not success
    assert len(events(log_capture, "memory.extract.timeout")) == stalls
    worker.assert_clean()


def interrupt_loop(monkeypatch, loop) -> None:
    """Raise once from the running loop, as the signal of Celery's soft limit does."""
    run_once = loop._run_once

    def interrupted():
        monkeypatch.setattr(loop, "_run_once", run_once)
        raise SoftTimeLimitExceeded

    monkeypatch.setattr(loop, "_run_once", interrupted)


@pytest.mark.parametrize("raised_in", ["loop", "coroutine"])
def test_soft_time_limit_backstop_drains_loop(worker, monkeypatch, log_capture, raised_in):
    cleaned = []

    async def child():
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0)
            cleaned.append(True)

    async def hang(*args):
        assert await worker.services.redis.exists("memlock:1")
        children.append(asyncio.create_task(child()))
        await asyncio.sleep(0)
        if raised_in == "coroutine":
            raise SoftTimeLimitExceeded
        interrupt_loop(monkeypatch, worker.services.loop)
        await asyncio.Event().wait()

    children = []
    worker.put()
    worker.reply()
    with monkeypatch.context() as patch:
        patch.setattr(worker.repository, "count", hang)
        assert worker.extract().state == "SUCCESS"  # ended, not retried
    assert len(worker.llm.calls) == 1
    assert cleaned == [True]
    assert worker.sessions.ended == ["rollback"]
    [record] = events(log_capture, "memory.extract.soft_limit")
    assert (record["employee_id"], record["status"]) == (1, "failed")
    worker.assert_clean()

    worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert worker.stored == 1


@pytest.mark.parametrize("late", [True, False])
def test_soft_time_limit_inside_the_gateway_is_not_retried(worker, monkeypatch, log_capture, late):
    calls = []

    async def acompletion(**request):
        calls.append(request["model"])
        await asyncio.sleep(0.3)
        raise SoftTimeLimitExceeded

    monkeypatch.setattr(litellm_client.litellm, "acompletion", acompletion)
    monkeypatch.setattr(litellm_client, "RETRY_DELAY_SECONDS", 0)
    monkeypatch.setattr(worker.services.extractor, "_llm", LiteLLMGateway(worker.services.settings))
    if late:
        monkeypatch.setattr(tasks, "EXTRACT_SOFT_LIMIT_SECONDS", 1.2)
    worker.put()
    result = worker.extract()
    # The gateway itself calls twice per attempt. An early failure is an ordinary one.
    assert (result.state, len(calls)) == (("SUCCESS", 2) if late else ("FAILURE", 6))
    assert len(events(log_capture, "memory.extract.soft_limit")) == late
    assert len(events(log_capture, "memory.extract.unavailable")) == (0 if late else 3)
    assert worker.has_snapshot()
    worker.assert_clean()


def test_soft_time_limit_while_draining(worker, monkeypatch):
    async def child():
        try:
            await asyncio.Event().wait()
        finally:
            interrupt_loop(monkeypatch, worker.services.loop)
            await asyncio.sleep(0)

    async def leave_a_child():
        children.append(asyncio.create_task(child()))
        await asyncio.sleep(0)

    children = []
    with pytest.raises(SoftTimeLimitExceeded):
        run_on_process_loop(leave_a_child(), 5)
    worker.assert_clean()


@pytest.mark.parametrize("fails", [False, True])
def test_leftover_tasks_are_finished_before_the_helper_returns(worker, fails):
    cleaned = []

    async def child():
        try:
            await asyncio.Event().wait()
        finally:
            await asyncio.sleep(0.01)
            cleaned.append(True)

    async def leave_a_child():
        children.append(asyncio.create_task(child()))
        await asyncio.sleep(0)
        if fails:
            raise OSError
        return "result"

    children = []
    if fails:
        with pytest.raises(OSError):
            run_on_process_loop(leave_a_child(), 5)
    else:
        assert run_on_process_loop(leave_a_child(), 5) == "result"
    assert cleaned == [True]
    worker.assert_clean()


# --- Purge ------------------------------------------------------------------------------


def test_purge_uses_the_configured_retention(worker, monkeypatch, log_capture):
    calls, timeouts = [], []

    async def purge_blocked(older_than):
        calls.append(older_than)
        return 4

    def run(coro, timeout):
        timeouts.append(timeout)
        return run_on_process_loop(coro, timeout)

    worker.services.settings.memory_retention_blocked_days = 30
    monkeypatch.setattr(worker.services.memory, "purge_blocked", purge_blocked)
    monkeypatch.setattr(tasks, "run_on_process_loop", run)
    assert tasks.purge_blocked_memories.apply().state == "SUCCESS"
    assert (calls, timeouts) == ([timedelta(days=30)], [300])
    [record] = events(log_capture, "memory.purge")
    assert (record["deleted"], record["task_name"]) == (4, "lavian.purge_blocked_memories")
    # The limits of the extraction would stop it before its own timeout.
    assert tasks.purge_blocked_memories.soft_time_limit is None


# --- Logs -------------------------------------------------------------------------------


def test_ac18_logs_hold_no_content(worker, monkeypatch, log_capture):
    settings = worker.services.settings
    # Success with dropped operations, retry, invalid answer.
    worker.put(1)
    worker.llm.add(LLMUnavailable("timeout"), purpose="memory")
    worker.reply(op_add(versions(MARK)), op_add(versions(NIK)), op_add(op=MARK))
    worker.extract(1)
    worker.put(2)
    worker.llm.add(MARK, purpose="memory")
    worker.extract(2)
    # Timeout, then a stalled write.
    worker.put(3)
    settings.memory_extract_timeout_seconds = 0.05
    worker.reply(delay=30)
    worker.extract(3, retries=2)
    settings.memory_extract_timeout_seconds = 45
    # A library that logs content.
    for name in ("celery.app.trace", "celery.task", "kombu", "sqlalchemy.engine"):
        logging.getLogger(name).error("%s", MARK, extra={"data": MARK})
    # Longer than the microseconds of a timestamp, which may contain any shorter number.
    for content in (MARK, "32012345", "sk-test-NOTREAL"):
        assert content not in log_capture.text
    names = {record["event"] for record in log_capture.records}
    assert {"memory.extract", "memory.extract.invalid", "memory.extract.timeout"} <= names
    for record in log_capture.records:
        assert "dropped_fields" not in record
    for record in events(log_capture, "memory.extract.timeout"):
        assert record["task_name"] == "lavian.extract_memory"
        assert record["task_id"]
        assert record["employee_id"] == 1
    assert str(SESSION) not in log_capture.text
