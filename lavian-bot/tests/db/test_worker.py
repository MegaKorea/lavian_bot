"""Worker tasks against PostgreSQL (AC-10, AC-13).

Redis is simulated, except in the tests that also run against `TEST_REDIS_URL` when it is set.
"""

import asyncio
import json
import os
from datetime import timedelta
from uuid import uuid4

import fakeredis
import pytest
from alembic import command
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select, text

from lavian.core import clock
from lavian.db.engine import create_engine, create_session_factory
from lavian.db.models import Employee, EmployeeStatus
from lavian.db.models import MemoryItem as MemoryRow
from lavian.llm.fake import FakeLLMGateway
from lavian.llm.gateway import LLMUnavailable
from lavian.memory.long_term import extraction as extraction_module
from lavian.memory.long_term.repository import MemoryRepository
from lavian.memory.long_term.snapshots import ExtractionSnapshotStore, MemoryWriteLock
from lavian.worker import celery_app, tasks

pytestmark = pytest.mark.db

CONTENT = {"vi": "Câu.", "en": "Sentence.", "id": "Kalimat."}
ADD = {"op": "add", "content": CONTENT, "source_language": "vi", "category": "work"}
ANSWER = json.dumps({"ops": [ADD]})


class Worker:
    def __init__(self, services, llm) -> None:
        self.services = services
        self.llm = llm
        self.sessions = create_session_factory(services.engine)
        self.snapshots = ExtractionSnapshotStore(services.redis, services.settings)
        self.session_id = uuid4()

    def wait(self, coro):
        return self.services.loop.run_until_complete(coro)

    def add_employee(self, telegram_id=1, status=EmployeeStatus.ACTIVE, blocked_at=None) -> int:
        async def add():
            async with self.sessions.begin() as session:
                employee = Employee(
                    telegram_user_id=telegram_id, status=status, blocked_at=blocked_at
                )
                session.add(employee)
                await session.flush()
                return employee.id

        return self.wait(add())

    def count_items(self, owner: int) -> int:
        async def count():
            async with self.sessions() as session:
                query = select(func.count(MemoryRow.id)).where(MemoryRow.employee_id == owner)
                return await session.scalar(query)

        return self.wait(count())

    def extract(self, owner: int, turn: int, *, put=True, **options):
        if put:
            self.wait(self.snapshots.put(owner, self.session_id, turn, "u", "a"))
        return tasks.extract_memory.apply((owner, str(self.session_id), turn), **options)


@pytest.fixture
def create_worker(alembic_config, empty_database, settings, monkeypatch):
    command.upgrade(alembic_config, "head")
    created = []

    def create(redis=None) -> Worker:
        if redis is None:
            redis = fakeredis.FakeAsyncRedis(server=fakeredis.FakeServer())
        llm = FakeLLMGateway(handler=lambda call: ANSWER)
        engine = create_engine(empty_database)
        services = celery_app.build_services(settings, redis=redis, engine=engine, llm=llm)
        created.append(services)
        monkeypatch.setattr(celery_app, "_services", services)
        return Worker(services, llm)

    yield create
    for services in created:
        services.close()


@pytest.fixture(params=["fake", "real"])
def redis_client(request):
    if request.param == "fake":
        return None
    url = os.getenv("TEST_REDIS_URL")
    if not url:
        pytest.skip("set TEST_REDIS_URL to a Redis database for tests")
    return Redis.from_url(url)


@pytest.mark.parametrize("first_fails", [False, True])
def test_two_tasks_in_a_row_same_process(create_worker, redis_client, first_fails):
    worker = create_worker(redis_client)
    owner = worker.add_employee()
    if first_fails:
        worker.llm.add(LLMUnavailable("timeout"), purpose="memory")
    first = worker.extract(owner, 1, retries=2)
    assert first.state == ("FAILURE" if first_fails else "SUCCESS")
    assert worker.extract(owner, 2).state == "SUCCESS"
    assert worker.count_items(owner) == 2 - first_fails
    worker.wait(worker.snapshots.delete_all(owner))


@pytest.mark.parametrize("forget", [True, False])
def test_ac13_stalled_write_does_not_land_after_a_forget(create_worker, monkeypatch, forget):
    worker = create_worker()
    owner = worker.add_employee()
    lock = MemoryWriteLock(worker.services.redis, worker.services.settings)
    lock.wait = 1
    blocker = worker.sessions()
    # Writes to the table wait, reads do not.
    worker.wait(blocker.execute(text("LOCK TABLE memory_items IN EXCLUSIVE MODE")))
    try:
        with monkeypatch.context() as patch:
            patch.setattr(extraction_module, "WRITE_TIMEOUT_SECONDS", 0.5)
            assert isinstance(worker.extract(owner, 1, retries=2).result, TimeoutError)

        async def forget_all():
            async with lock(owner):
                await worker.snapshots.delete_all(owner)

        if forget:
            worker.wait(forget_all())
    finally:
        worker.wait(blocker.commit())
        worker.wait(blocker.close())
    worker.wait(asyncio.sleep(0.5))  # a write that had survived would land now
    assert worker.count_items(owner) == 0
    assert worker.extract(owner, 1, put=False).state == "SUCCESS"
    assert worker.count_items(owner) == (0 if forget else 1)


@pytest.mark.parametrize("busy", [False, True], ids=["between_statements", "during_a_statement"])
def test_ac10_terminated_connection_is_retried_and_stored_once(
    create_worker, monkeypatch, log_capture, busy
):
    worker = create_worker()
    owner = worker.add_employee()
    add = MemoryRepository.add
    terminated = []

    async def terminate(pid, after):
        await asyncio.sleep(after)
        async with worker.sessions() as session:
            # Waits until the server process is gone.
            query = text("SELECT pg_terminate_backend(:pid, 5000)")
            terminated.append(await session.scalar(query, {"pid": pid}))

    async def add_on_a_lost_connection(repository, *args):
        if not terminated:
            session = repository._session
            pid = await session.scalar(text("SELECT pg_backend_pid()"))
            terminating = asyncio.create_task(terminate(pid, after=0.3 if busy else 0))
            try:
                if busy:
                    await session.execute(text("SELECT pg_sleep(30)"))
            finally:
                await terminating
        return await add(repository, *args)

    monkeypatch.setattr(MemoryRepository, "add", add_on_a_lost_connection)
    assert worker.extract(owner, 1).state == "SUCCESS"
    assert terminated == [True]
    assert worker.count_items(owner) == 1
    records = [r for r in log_capture.records if r["event"] == "memory.extract.unavailable"]
    assert [record["status"] for record in records] == ["retry"]
    assert not worker.wait(worker.services.redis.keys())

    assert worker.extract(owner, 2).state == "SUCCESS"
    assert worker.count_items(owner) == 2


def test_ac10_task_delivered_again_after_the_commit_stores_once(create_worker, monkeypatch):
    worker = create_worker()
    owner = worker.add_employee()

    async def fail(*args):
        raise RedisConnectionError

    with monkeypatch.context() as patch:
        patch.setattr(worker.services.extractor._snapshots, "delete", fail)
        assert worker.extract(owner, 1).state == "SUCCESS"
    assert worker.extract(owner, 1, put=False).state == "SUCCESS"
    assert worker.count_items(owner) == len(worker.llm.calls) == 1
    assert not worker.wait(worker.services.redis.keys())


def test_purge_task_deletes_only_blocked_over_90_days(create_worker, frozen_clock, log_capture):
    worker = create_worker()
    now = frozen_clock.current
    blocked, active = EmployeeStatus.BLOCKED, EmployeeStatus.ACTIVE
    accounts = [
        *[(blocked, 91), (blocked, 200), (blocked, 90), (blocked, 89), (blocked, None)],
        *[(active, 200), (active, None)],
    ]
    owners = []
    for number, (status, days) in enumerate(accounts, start=1):
        blocked_at = now - timedelta(days=days) if days is not None else None
        owners.append(worker.add_employee(number, status, blocked_at))
        assert worker.extract(owners[-1], 1).state == "SUCCESS"
    # Overdue as well, but nothing is remembered about this person.
    worker.add_employee(len(accounts) + 1, blocked, now - timedelta(days=120))
    assert clock.now() == now
    for _ in range(2):
        assert tasks.purge_blocked_memories.apply().state == "SUCCESS"
        assert [worker.count_items(owner) for owner in owners] == [0, 0, 1, 1, 1, 1, 1]
    purges = [r for r in log_capture.records if r["event"] == "memory.purge"]
    assert [record["deleted"] for record in purges] == [2, 0]
