"""A worker process without a broker: its services on a loop of their own.

Tests that run tasks are synchronous, because a task runs the loop itself.
"""

import asyncio
import copy
from collections.abc import Iterator
from uuid import UUID

import asyncpg
import fakeredis
import pytest
from sqlalchemy.dialects.postgresql.asyncpg import AsyncAdapt_asyncpg_dbapi
from sqlalchemy.exc import DBAPIError

from lavian.core.config import Settings
from lavian.llm.fake import FakeLLMGateway
from lavian.memory.long_term import service as service_module
from lavian.memory.long_term.snapshots import ExtractionSnapshotStore, MemoryWriteLock
from lavian.worker import celery_app, tasks
from tests.memory.test_extraction import FakeRepository, op_add, ops_json

SESSION = UUID(int=1)
MARK = "Tôi phụ trách dự án bí mật, sangat rahasia \U0001f600"


def database_error(sqlstate=None, *, invalidated=False, message="") -> DBAPIError:
    """An error of the driver as SQLAlchemy raises it."""
    if sqlstate is None:
        cause = asyncpg.InterfaceError(message)
    else:
        cause = asyncpg.PostgresError.new({"C": sqlstate, "M": message})
    dbapi = AsyncAdapt_asyncpg_dbapi
    kind = dbapi.InterfaceError if sqlstate is None else dbapi.DatabaseError
    # Parameters are hidden, as by the application's engine.
    return DBAPIError.instance(
        "INSERT INTO memory_items",
        {"content": message},
        kind(message, cause),
        dbapi.Error,
        hide_parameters=True,
        connection_invalidated=invalidated,
    )


async def eventually(condition) -> None:
    """Wait until the condition holds."""
    for _ in range(500):
        if condition():
            return
        await asyncio.sleep(0.01)
    pytest.fail("the condition was not met in time")


class FakeSessions:
    """Session factory whose transactions undo what the fake repository stored."""

    def __init__(self, repository: FakeRepository) -> None:
        self.repository = repository
        self.ended: list[str] = []

    async def commit(self) -> None:
        """Tests replace this to make COMMIT fail."""

    def __call__(self):
        return _FakeSession(self)


class _FakeSession:
    def __init__(self, sessions: FakeSessions) -> None:
        self.sessions = sessions

    def begin(self):
        return _FakeTransaction(self.sessions)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        pass


class _FakeTransaction:
    def __init__(self, sessions: FakeSessions) -> None:
        self.sessions = sessions

    async def __aenter__(self):
        self.before = copy.deepcopy(self.sessions.repository.owners)

    async def __aexit__(self, error_type, error, traceback):
        if error_type is None:
            try:
                await self.sessions.commit()
            except BaseException:
                self._roll_back()
                raise
            self.sessions.ended.append("commit")
        else:
            self._roll_back()

    def _roll_back(self) -> None:
        self.sessions.ended.append("rollback")
        self.sessions.repository.owners = self.before


class Worker:
    """The services of the process, and what tests do with them between tasks."""

    def __init__(self, services, llm, repository, sessions, redis_server) -> None:
        self.services = services
        self.redis_server = redis_server
        self.llm = llm
        self.repository = repository
        self.sessions = sessions
        self.snapshots = ExtractionSnapshotStore(services.redis, services.settings)
        self.lock: MemoryWriteLock = services.extractor._lock

    def wait(self, coro):
        return self.services.loop.run_until_complete(coro)

    def put(self, turn=1, user_text=MARK) -> None:
        self.wait(self.snapshots.put(1, SESSION, turn, user_text, MARK))

    def reply(self, *ops, delay=0.0) -> None:
        self.llm.add(ops_json(*(ops or [op_add()])), purpose="memory", delay=delay)

    def extract(self, turn=1, **options):
        """Run the task and its retries, without their delay."""
        return tasks.extract_memory.apply((1, str(SESSION), turn), **options)

    @property
    def stored(self) -> int:
        return len(self.repository.of(1))

    def exists(self, key: str) -> bool:
        return bool(self.wait(self.services.redis.exists(key)))

    def has_snapshot(self, turn=1) -> bool:
        return self.exists(f"xt:1:{SESSION}:{turn}")

    def assert_clean(self) -> None:
        loop = self.services.loop
        assert asyncio.all_tasks(loop) == set()
        assert not loop.is_running()
        assert not loop.is_closed()
        assert not self.exists("memlock:1")


@pytest.fixture
def worker(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[Worker]:
    repository = FakeRepository()
    monkeypatch.setattr(service_module, "MemoryRepository", lambda session: repository)
    llm = FakeLLMGateway()
    redis_server = fakeredis.FakeServer()
    redis = fakeredis.FakeAsyncRedis(server=redis_server, decode_responses=True)
    services = celery_app.build_services(settings, redis=redis, llm=llm)
    sessions = FakeSessions(repository)
    monkeypatch.setattr(services.memory, "_sessions", sessions)
    monkeypatch.setattr(celery_app, "_services", services)
    yield Worker(services, llm, repository, sessions, redis_server)
    services.close()
