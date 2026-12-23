"""PostgreSQL, Redis or the broker is lost during an extraction (AC-10, AC-13, AC-18)."""

import json
import math
import socket
import threading
from contextlib import closing

import fakeredis
import kombu
import pytest
import redis.connection
from celery.app.trace import trace_task
from celery.exceptions import SoftTimeLimitExceeded
from pydantic import SecretStr
from redis.asyncio.lock import Lock
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import LockError, WatchError
from redis.exceptions import TimeoutError as RedisTimeoutError
from sqlalchemy.ext.asyncio import AsyncSession

from lavian.db.engine import DatabaseSettings, create_engine, create_session_factory
from lavian.llm.gateway import LLMUnavailable
from lavian.memory.long_term import extraction as extraction_module
from lavian.memory.long_term import service as service_module
from lavian.memory.long_term.repository import MemoryRepository
from lavian.memory.long_term.snapshots import MemoryLockTimeout
from lavian.worker import tasks
from tests.worker.conftest import MARK, SESSION, database_error
from tests.worker.test_tasks import events, stall_first

SECRET_URL = "redis://:brSECRET@cache.internal:6379/0"
OUTCOMES = ("memory.extract.unavailable", "memory.extract.timeout", "memory.extract.soft_limit")

REDIS_ERRORS = [RedisConnectionError(SECRET_URL), RedisTimeoutError(SECRET_URL)]
DATABASE_ERRORS = [
    ConnectionRefusedError(SECRET_URL),
    socket.gaierror(SECRET_URL),
    database_error(invalidated=True, message=MARK),
    database_error("57P01", message=MARK),
]


def fail(monkeypatch, target, name, error, *, calls=(1,)):
    """Make the given calls of an async method raise, counted from 1; return the list of calls."""
    original = getattr(target, name)
    made = []

    async def method(*args, **kwargs):
        made.append(args)
        if len(made) in calls:
            raise error
        return await original(*args, **kwargs)

    monkeypatch.setattr(target, name, method)
    return made


def fail_step(monkeypatch, worker, step, error, attempts=1):
    """Lose the connection at one step of the first attempts."""
    snapshots = worker.services.extractor._snapshots
    every, second = range(1, attempts + 1), range(2, 2 * attempts + 1, 2)
    target, name, calls = {
        "read_snapshot": (snapshots, "get", every),
        "read_items": (worker.repository, "list", every),
        "take_lock": (worker.services.redis, "set", every),
        # Every attempt that gets this far has read the snapshot once before.
        "check_snapshot": (snapshots, "get", second),
        "write": (worker.repository, "add", every),
        "commit": (worker.sessions, "commit", every),
    }[step]
    return fail(monkeypatch, target, name, error, calls=calls)


def outcomes(log_capture):
    """What the attempts logged about their end: event, type of the error, status."""
    return [
        (
            record["event"].removeprefix("memory.extract."),
            record.get("error_type"),
            record["status"],
        )
        for record in log_capture.records
        if record["event"] in OUTCOMES
    ]


# --- Before the commit ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("step", "error"),
    [
        *[
            (step, error)
            for step in ("read_snapshot", "take_lock", "check_snapshot")
            for error in REDIS_ERRORS
        ],
        *[(step, error) for step in ("read_items", "write", "commit") for error in DATABASE_ERRORS],
    ],
    ids=lambda value: value if isinstance(value, str) else type(value).__name__,
)
def test_ac10_connection_error_is_retried_and_stored_once(
    worker, monkeypatch, log_capture, step, error
):
    fail_step(monkeypatch, worker, step, error)
    worker.put()
    worker.reply()
    worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert worker.stored == 1
    assert worker.sessions.ended == ["rollback"] * (step in ("write", "commit")) + ["commit"]
    assert not worker.has_snapshot()
    assert outcomes(log_capture) == [("unavailable", type(error).__name__, "retry")]
    worker.assert_clean()


@pytest.mark.parametrize("step", ["read_snapshot", "check_snapshot", "commit"])
def test_connection_error_retries_at_most_twice(worker, monkeypatch, log_capture, step):
    error = DATABASE_ERRORS[0] if step == "commit" else REDIS_ERRORS[0]
    with monkeypatch.context() as patch:
        fail_step(patch, worker, step, error, attempts=9)
        worker.put()
        for _ in range(9):
            worker.reply()
        result = worker.extract()
    assert (result.state, result.result) == ("FAILURE", error)
    assert outcomes(log_capture) == [
        ("unavailable", type(error).__name__, status) for status in ("retry", "retry", "failed")
    ]
    assert worker.stored == 0
    assert worker.has_snapshot()
    worker.assert_clean()
    assert worker.extract().state == "SUCCESS"
    assert worker.stored == 1


def test_ac10_database_that_refuses_connections_is_retried(worker, monkeypatch, log_capture):
    """With the real engine, driver and repository until the retry."""
    with closing(socket.socket()) as unused:
        unused.bind(("127.0.0.1", 0))  # without listening
        url = SecretStr(f"postgresql+asyncpg://u:brSECRET@127.0.0.1:{unused.getsockname()[1]}/db")
        engine = create_engine(DatabaseSettings(_env_file=None, database_url=url))
        factories = iter([create_session_factory(engine)])
        monkeypatch.setattr(
            worker.services.memory, "_sessions", lambda: next(factories, worker.sessions)()
        )
        monkeypatch.setattr(
            service_module,
            "MemoryRepository",
            lambda session: (
                MemoryRepository(session)
                if isinstance(session, AsyncSession)
                else worker.repository
            ),
        )
        worker.put()
        worker.reply()
        assert worker.extract().state == "SUCCESS"
        worker.wait(engine.dispose())
    assert worker.stored == 1
    [(event, _, status)] = outcomes(log_capture)
    assert (event, status) == ("unavailable", "retry")
    assert "SECRET" not in log_capture.text
    worker.assert_clean()


@pytest.mark.parametrize(
    "error",
    [
        *[database_error(state, message=MARK) for state in ("23505", "22001", "42601", "42P01")],
        WatchError(MARK),
        LockError(MARK),
        TypeError(MARK),
    ],
    ids=lambda error: getattr(getattr(error, "orig", None), "sqlstate", type(error).__name__),
)
def test_permanent_database_error_is_not_retried(worker, monkeypatch, log_capture, error):
    fail_step(monkeypatch, worker, "write", error)
    worker.put()
    worker.reply()
    assert worker.extract().state == "FAILURE"
    assert len(worker.llm.calls) == 1
    assert worker.sessions.ended == ["rollback"]
    assert outcomes(log_capture) == []
    assert MARK not in log_capture.text
    worker.assert_clean()


@pytest.mark.parametrize("step", ["read_items", "check_snapshot", "write", "commit"])
def test_ac13_deletion_before_the_retry_stores_nothing(worker, monkeypatch, log_capture, step):
    error = REDIS_ERRORS[0] if step == "check_snapshot" else DATABASE_ERRORS[2]
    fail_step(monkeypatch, worker, step, error)
    retry = tasks.extract_memory.retry

    async def forget():
        async with worker.lock(1):
            await worker.snapshots.delete_all(1)

    def forget_first(**options):
        worker.wait(forget())
        return retry(**options)

    monkeypatch.setattr(tasks.extract_memory, "retry", forget_first)
    worker.put()
    worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert len(events(log_capture, "memory.extract.expired")) == 1
    assert worker.stored == 0
    assert "commit" not in worker.sessions.ended
    worker.assert_clean()


# --- After the commit -------------------------------------------------------------------


@pytest.mark.parametrize("error", REDIS_ERRORS, ids=lambda error: type(error).__name__)
@pytest.mark.parametrize("lost", ["delete_snapshot", "release_lock"])
def test_ac10_redis_lost_after_commit_does_not_extract_again(
    worker, monkeypatch, log_capture, lost, error
):
    if lost == "delete_snapshot":
        fail(monkeypatch, worker.services.extractor._snapshots, "delete", error)
    else:
        fail(monkeypatch, Lock, "release", error)
    worker.put()
    worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert (worker.stored, len(worker.llm.calls)) == (1, 1)
    assert worker.sessions.ended == ["commit"]
    assert outcomes(log_capture) == []
    [done] = events(log_capture, "memory.extract")
    assert done["added"] == 1
    name = (
        "memory.extract.cleanup_failed"
        if lost == "delete_snapshot"
        else "memory.lock.release_failed"
    )
    [record] = events(log_capture, name)
    assert (record["employee_id"], record["error_type"]) == (1, type(error).__name__)
    assert "SECRET" not in log_capture.text

    # The process can go on; a lock that was not released expires.
    worker.wait(worker.services.redis.delete("memlock:1"))
    worker.put(2)
    worker.reply()
    assert worker.extract(2).state == "SUCCESS"
    assert worker.stored == 2
    worker.assert_clean()


def test_ac10_task_delivered_again_after_the_commit_does_not_extract_again(worker, log_capture):
    """Redis is lost from the commit on, and with it the acknowledgement of the task."""

    async def shut_down():
        worker.redis_server.connected = False

    worker.sessions.commit = shut_down
    worker.put()
    worker.reply()
    worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert outcomes(log_capture) == []
    worker.redis_server.connected = True
    assert worker.has_snapshot()

    # The worker's consumer has reconnected and gets the task once more.
    assert worker.extract().state == "SUCCESS"
    assert (worker.stored, len(worker.llm.calls)) == (1, 1)
    assert worker.sessions.ended == ["commit"]
    assert not worker.has_snapshot()


@pytest.mark.parametrize(
    ("stalled", "deadline"),
    [("delete_snapshot", "write"), ("delete_snapshot", "task"), ("release_lock", "task")],
)
def test_ac10_redis_silent_after_the_commit_does_not_extract_again(
    worker, monkeypatch, log_capture, stalled, deadline
):
    """Then no error of Redis ends the wait, but one of the two time limits."""
    if deadline == "write":
        monkeypatch.setattr(extraction_module, "WRITE_TIMEOUT_SECONDS", 0.2)
    else:
        worker.services.settings.memory_extract_timeout_seconds = 0.4
    if stalled == "delete_snapshot":
        stall_first(monkeypatch, worker.services.extractor._snapshots, "delete", 9)
    else:
        stall_first(monkeypatch, Lock, "release", 9)
    worker.put()
    for _ in range(3):
        worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert (worker.stored, len(worker.llm.calls)) == (1, 1)
    assert outcomes(log_capture) == []
    assert len(events(log_capture, "memory.extract")) == 1


# --- Publishing the retry ---------------------------------------------------------------


class VirtualTime:
    """The time of the tasks module; the event loop keeps the real one."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.interrupted_at = math.inf

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds
        self.interrupt()

    def interrupt(self) -> None:
        """Raise once when the soft limit is reached, as its signal does."""
        if self.now >= self.interrupted_at:
            self.interrupted_at = math.inf
            raise SoftTimeLimitExceeded


class Broker:
    """A broker that refuses connections until `back_at`."""

    def __init__(self, time: VirtualTime, server: fakeredis.TcpFakeServer) -> None:
        self.time = time
        self.server = server
        self.back_at = math.inf
        self.connect_seconds = 0.0
        self.attempts = 0

    def check(self) -> None:
        self.attempts += 1
        self.time.now += self.connect_seconds
        self.time.interrupt()
        if self.time.now < self.back_at:
            raise ConnectionRefusedError(SECRET_URL)

    @property
    def messages(self) -> list[dict]:
        client = fakeredis.FakeRedis(server=self.server.fake_server, db=1)
        return [json.loads(message) for message in client.lrange("celery", 0, -1)]


@pytest.fixture
def virtual_time(monkeypatch) -> VirtualTime:
    time = VirtualTime()
    monkeypatch.setattr(tasks, "time", time)
    return time


@pytest.fixture
def broker(settings, virtual_time, monkeypatch):
    server = fakeredis.TcpFakeServer(("127.0.0.1", 0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    broker = Broker(virtual_time, server)
    connect = redis.connection.Connection._connect

    def connect_to_broker(connection):
        broker.check()
        connection.host, connection.port = server.server_address
        return connect(connection)

    monkeypatch.setattr(redis.connection.Connection, "_connect", connect_to_broker)
    forget_broker_connections()
    yield broker
    forget_broker_connections()
    server.shutdown()
    server.server_close()


def forget_broker_connections() -> None:
    kombu.pools.reset()
    tasks.app._after_fork()


def run_as_worker(retries=0):
    """Run one attempt as a worker process does, so that a retry is sent; return how it ended."""
    delivery = {"exchange": "", "routing_key": "celery"}
    request = {"id": "task-id", "retries": retries, "delivery_info": delivery}
    arguments = (1, str(SESSION), 1)
    trace = trace_task(
        tasks.extract_memory, "task-id", arguments, {}, request=request, app=tasks.app
    )
    return trace.info.state if trace.info else "SUCCESS"


def lose_database(monkeypatch, worker, virtual_time, after=0.0):
    """End the attempt with a lost connection after so many seconds."""

    async def refuse(*args):
        virtual_time.now += after
        raise ConnectionRefusedError(SECRET_URL)

    monkeypatch.setattr(worker.repository, "list", refuse)


@pytest.mark.parametrize("lasted", [0, 45])
@pytest.mark.parametrize("connect_seconds", [0, 2])
def test_ac10_retry_waits_for_the_broker_to_come_back(
    worker, monkeypatch, broker, virtual_time, log_capture, lasted, connect_seconds
):
    started = virtual_time.now
    broker.back_at = started + lasted + 10
    broker.connect_seconds = connect_seconds
    lose_database(monkeypatch, worker, virtual_time, after=lasted)
    worker.put()
    assert run_as_worker() == "RETRY"
    [message] = broker.messages
    assert (message["headers"]["id"], message["headers"]["retries"]) == ("task-id", 1)
    assert message["headers"]["eta"]
    assert outcomes(log_capture) == [("unavailable", "ConnectionRefusedError", "retry")]
    assert events(log_capture, "memory.extract.retry_not_sent") == []
    assert virtual_time.now - started < 70
    worker.assert_clean()


@pytest.mark.parametrize("lasted", [0, 45, 58])
@pytest.mark.parametrize("connect_seconds", [0, 2])
def test_retry_that_cannot_be_published_is_logged_as_failed(
    worker, monkeypatch, broker, virtual_time, log_capture, lasted, connect_seconds
):
    started = virtual_time.now
    broker.connect_seconds = connect_seconds
    with monkeypatch.context() as patch:
        lose_database(patch, worker, virtual_time, after=lasted)
        worker.put()
        assert run_as_worker() == "FAILURE"
    assert outcomes(log_capture) == [("unavailable", "ConnectionRefusedError", "failed")]
    [record] = events(log_capture, "memory.extract.retry_not_sent")
    assert (record["error_type"], record["status"]) == ("OperationalError", "failed")
    assert (record["employee_id"], record["task_id"]) == (1, "task-id")
    waited = virtual_time.now - started - lasted
    # Nor does it keep the process from other tasks for long.
    assert (10 if lasted <= 45 else 0) <= waited <= 15
    # Without the soft limit's help, which is not there in every pool.
    assert lasted + waited < tasks.EXTRACT_HARD_LIMIT_SECONDS - 5
    assert broker.messages == []

    worker.assert_clean()
    worker.reply()
    assert worker.extract().state == "SUCCESS"
    assert worker.stored == 1


@pytest.mark.parametrize("retries", [0, 1])
def test_ac10_other_temporary_failures_are_published_with_patience_too(
    worker, broker, virtual_time, log_capture, retries
):
    broker.back_at = virtual_time.now + 10
    worker.put()
    worker.llm.add(LLMUnavailable("timeout"), purpose="memory")
    assert run_as_worker(retries) == "RETRY"
    [message] = broker.messages
    assert message["headers"]["retries"] == retries + 1
    assert outcomes(log_capture) == [("unavailable", "LLMUnavailable", "retry")]


def test_last_attempt_publishes_nothing(worker, monkeypatch, broker, virtual_time, log_capture):
    broker.back_at = 0
    lose_database(monkeypatch, worker, virtual_time)
    worker.put()
    assert run_as_worker(retries=2) == "FAILURE"
    assert (broker.attempts, broker.messages) == (0, [])
    assert outcomes(log_capture) == [("unavailable", "ConnectionRefusedError", "failed")]


@pytest.mark.parametrize("connect_seconds", [0, 4.5], ids=["while_waiting", "while_connecting"])
def test_soft_limit_while_publishing_ends_the_task_as_failed(
    worker, monkeypatch, broker, virtual_time, log_capture, connect_seconds
):
    # Celery has started to count a little earlier than the task.
    virtual_time.interrupted_at = virtual_time.now + tasks.EXTRACT_SOFT_LIMIT_SECONDS - 0.6
    broker.connect_seconds = connect_seconds
    lose_database(monkeypatch, worker, virtual_time, after=55)
    worker.put()
    assert run_as_worker() == "FAILURE"
    assert outcomes(log_capture) == [("unavailable", "ConnectionRefusedError", "failed")]
    [record] = events(log_capture, "memory.extract.retry_not_sent")
    assert (record["error_type"], record["status"]) == ("SoftTimeLimitExceeded", "failed")
    assert virtual_time.interrupted_at == math.inf
    assert broker.messages == []
    worker.assert_clean()


def test_soft_limit_hidden_by_the_redis_client_is_not_retried(
    worker, monkeypatch, broker, virtual_time, log_capture
):
    """redis-py turns whatever is raised while it connects into its own `ConnectionError`."""
    broker.back_at = 0

    async def interrupted(*args):
        virtual_time.now += tasks.EXTRACT_SOFT_LIMIT_SECONDS
        raise RedisConnectionError(SoftTimeLimitExceeded())

    monkeypatch.setattr(worker.services.extractor._snapshots, "get", interrupted)
    assert run_as_worker() == "SUCCESS"  # ended, not retried
    assert outcomes(log_capture) == [("soft_limit", None, "failed")]
    assert broker.messages == []


@pytest.mark.parametrize("error", [TimeoutError(), MemoryLockTimeout()], ids=repr)
def test_time_limits_keep_their_events(worker, monkeypatch, log_capture, error):
    fail_step(monkeypatch, worker, "write", error)
    worker.put()
    worker.reply()
    worker.reply()
    assert worker.extract().state == "SUCCESS"
    event = "unavailable" if isinstance(error, MemoryLockTimeout) else "timeout"
    assert outcomes(log_capture) == [(event, type(error).__name__, "retry")]


# --- Logs -------------------------------------------------------------------------------


def test_ac18_connection_errors_log_no_secrets(
    worker, monkeypatch, broker, virtual_time, log_capture
):
    worker.put()
    for error in (*REDIS_ERRORS, *DATABASE_ERRORS):
        step = "read_snapshot" if error in REDIS_ERRORS else "write"
        with monkeypatch.context() as patch:
            fail_step(patch, worker, step, error, attempts=9)
            for _ in range(3):
                worker.reply()
            assert worker.extract().state == "FAILURE"
    # The broker is lost as well; then a retry is sent.
    lose_database(monkeypatch, worker, virtual_time)
    assert run_as_worker() == "FAILURE"
    broker.back_at = 0
    assert run_as_worker() == "RETRY"
    names = {record["event"] for record in log_capture.records}
    assert {"memory.extract.unavailable", "memory.extract.retry_not_sent"} <= names
    for content in ("SECRET", "cache.internal", MARK, "INSERT", "redis://", str(SESSION)):
        assert content not in log_capture.text
    for record in log_capture.records:
        assert record["event"].startswith("lib.") or "dropped_fields" not in record
