"""A worker process without a broker: its services on a loop of their own.

Tests that run tasks are synchronous, because a task runs the loop itself.
"""

import asyncio
import copy
from collections.abc import Iterator
from uuid import UUID

import fakeredis
import pytest

from lavian.core.config import Settings
from lavian.llm.fake import FakeLLMGateway
from lavian.memory.long_term import service as service_module
from lavian.memory.long_term.snapshots import ExtractionSnapshotStore, MemoryWriteLock
from lavian.worker import celery_app, tasks
from tests.memory.test_extraction import FakeRepository, op_add, ops_json

SESSION = UUID(int=1)
MARK = "Tôi phụ trách dự án bí mật, sangat rahasia \U0001f600"


class FakeSessions:
    """Session factory whose transactions undo what the fake repository stored."""

    def __init__(self, repository: FakeRepository) -> None:
        self.repository = repository
        self.ended: list[str] = []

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
            self.sessions.ended.append("commit")
        else:
            self.sessions.ended.append("rollback")
            self.sessions.repository.owners = self.before


class Worker:
    """The services of the process, and what tests do with them between tasks."""

    def __init__(self, services, llm, repository, sessions) -> None:
        self.services = services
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
    redis = fakeredis.FakeAsyncRedis(server=fakeredis.FakeServer(), decode_responses=True)
    services = celery_app.build_services(settings, redis=redis, llm=llm)
    sessions = FakeSessions(repository)
    monkeypatch.setattr(services.memory, "_sessions", sessions)
    monkeypatch.setattr(celery_app, "_services", services)
    yield Worker(services, llm, repository, sessions)
    services.close()
