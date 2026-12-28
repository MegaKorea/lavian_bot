from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from telegram.ext import AIORateLimiter

from lavian.agent.runner import AgentRunner
from lavian.bot import container as container_module
from lavian.bot.app import build_application
from lavian.bot.commands import CommandRegistry
from lavian.bot.container import build_container
from lavian.core.guards import AnonThrottle, RateLimiter, StartLimiter, UpdateDeduper, UserLock
from lavian.db.models import MemoryCategory, MemoryItem
from lavian.identity.service import IdentityService
from lavian.knowledge.access import DocumentAccess
from lavian.knowledge.search import DocumentSearch
from lavian.knowledge.service import DocumentService
from lavian.memory.long_term.forget import PreviousTurnForgetter
from lavian.memory.long_term.service import MemoryService
from lavian.memory.long_term.snapshots import (
    ExtractionSnapshotStore,
    MemoryLockTimeout,
    MemoryWriteLock,
    PendingForgetStore,
)
from lavian.memory.short_term import SessionStore
from lavian.worker.queue import CeleryExtractionQueue, CeleryIngestionQueue


async def test_container_wires_every_service(settings, fake_redis):
    services = build_container(settings, redis=fake_redis)
    try:
        assert services.settings is settings
        for name, service_type in {
            "identity": IdentityService,
            "sessions": SessionStore,
            "deduper": UpdateDeduper,
            "start_limiter": StartLimiter,
            "rate_limiter": RateLimiter,
            "anon_throttle": AnonThrottle,
            "user_lock": UserLock,
            "memory": MemoryService,
            "snapshots": ExtractionSnapshotStore,
            "memory_lock": MemoryWriteLock,
            "pending_forget": PendingForgetStore,
            "registry": CommandRegistry,
            "document_access": DocumentAccess,
            "agent_runner": AgentRunner,
            "previous_turn_forgetter": PreviousTurnForgetter,
            "extraction_queue": CeleryExtractionQueue,
            "ingestion_queue": CeleryIngestionQueue,
            "documents": DocumentService,
        }.items():
            assert isinstance(getattr(services, name), service_type), name
        # One pool of threads for both.
        assert services.extraction_queue._publisher is services.ingestion_queue._publisher
        # Blocking somebody must end their session.
        assert services.identity.on_status_changed == services.sessions.reset
        assert services.on_pending_registered == []
    finally:
        await services.close()


@pytest.mark.parametrize("model", [None, "", "openai/text-embedding-3-small"])
async def test_agent_can_search_only_with_an_embedding_model(
    settings, fake_redis, monkeypatch, model
):
    settings.embedding_model = model
    runner = Mock(wraps=AgentRunner)
    monkeypatch.setattr(container_module, "AgentRunner", runner)
    await build_container(settings, redis=fake_redis).close()
    documents = runner.call_args.kwargs["documents"]
    assert isinstance(documents, DocumentSearch) if model else documents is None


async def test_application_lifecycle(settings, fake_redis, monkeypatch):
    settings.admin_telegram_ids = [11]
    services = build_container(settings, redis=fake_redis)
    bootstrap = AsyncMock()
    monkeypatch.setattr(services.identity, "bootstrap_admins", bootstrap)
    app = build_application(services)
    assert isinstance(app.bot.rate_limiter, AIORateLimiter)
    assert app.concurrent_updates == 64
    await app.post_init(app)
    bootstrap.assert_awaited_once_with([11])
    await app.post_shutdown(app)


async def test_failed_bootstrap_stops_startup(settings, fake_redis, monkeypatch):
    services = build_container(settings, redis=fake_redis)
    bootstrap = AsyncMock(side_effect=RuntimeError("broken"))
    monkeypatch.setattr(services.identity, "bootstrap_admins", bootstrap)
    app = build_application(services)
    with pytest.raises(RuntimeError, match="broken"):
        await app.post_init(app)
    await services.close()


@pytest.mark.parametrize("failing", [None, "extraction", "ingestion", "redis"])
async def test_shutdown_closes_queues_redis_and_engine(settings, fake_redis, failing):
    services = build_container(settings, redis=fake_redis)
    app = build_application(services)
    services.redis, services.engine = AsyncMock(), AsyncMock()
    services.extraction_queue, services.ingestion_queue = Mock(), Mock()
    if failing:
        close = {
            "extraction": services.extraction_queue.close,
            "ingestion": services.ingestion_queue.close,
            "redis": services.redis.aclose,
        }[failing]
        close.side_effect = RuntimeError("broken")
        with pytest.raises(RuntimeError):
            await app.post_shutdown(app)
    else:
        await app.post_shutdown(app)
    services.extraction_queue.close.assert_called_once_with()
    services.ingestion_queue.close.assert_called_once_with()
    services.redis.aclose.assert_awaited_once()
    services.engine.dispose.assert_awaited_once()


async def test_containers_share_no_state_and_close_twice(settings, fake_redis):
    first, second = (build_container(settings, redis=fake_redis) for _ in range(2))
    first.on_pending_registered.append(AsyncMock())
    first.registry.add("hello", "cmd.help.desc")
    assert second.on_pending_registered == [] and not second.registry.knows("hello")
    for services in (first, first, second):
        await services.close()


async def test_snapshot_index_and_forget_ids_are_scoped(settings, fake_redis):
    services = build_container(settings, redis=fake_redis)
    store = services.snapshots
    session = uuid4()
    try:
        for uid in (1, 2):
            await store.put(uid, session, 1, "question", "answer")
            await store.put(uid, session, 2, "second", "answer")
            assert await fake_redis.ttl(f"xtidx:{uid}") > settings.memory_snapshot_ttl_seconds
            assert (await store.get(uid, session, 1)).user_text == "question"
        await store.delete(1, session, 1)
        assert await store.get(1, session, 1) is None
        assert await store.delete_all(1) == 1
        assert await store.get(1, session, 2) is None
        assert await store.get(2, session, 2) is not None
        await services.pending_forget.add(1, session, 2)
        await fake_redis.sadd("dnr:1", "malformed")
        assert await services.pending_forget.members(1) == [(session, 2)]
        assert await services.pending_forget.members(2) == []
        await services.pending_forget.clear(1)
        assert await services.pending_forget.members(1) == []
    finally:
        await services.close()


async def test_memory_lock_is_exclusive_per_employee(settings, fake_redis):
    services = build_container(settings, redis=fake_redis)
    services.memory_lock.wait = 0
    try:
        async with services.memory_lock(1):
            async with services.memory_lock(2):
                assert await fake_redis.exists("memlock:2")
            with pytest.raises(MemoryLockTimeout):
                async with services.memory_lock(1):
                    pytest.fail("entered a busy lock")
        assert not await fake_redis.exists("memlock:1")
    finally:
        await services.close()


@pytest.mark.db
async def test_owner_scoped_memory_access(settings, identity, fake_redis):
    engine = identity.sessions.kw["bind"]
    async with engine.begin() as connection:
        await connection.run_sync(MemoryItem.__table__.create)
    services = build_container(settings, redis=fake_redis, engine=engine)
    await identity.bootstrap_admins([22])
    a, b = await identity.list_admins()
    session_id = uuid4()
    async with identity.sessions.begin() as session:
        items = [
            MemoryItem(
                employee_id=p.employee_id,
                category=MemoryCategory.WORK,
                content={"vi": "A", "en": "B", "id": "C"},
                source_session_id=session_id,
                source_turn=1,
                source_at=datetime.now(UTC),
            )
            for p in (a, b)
        ]
        session.add_all(items)
    memory = services.memory
    rows, count = await memory.list(a.employee_id)
    assert [item.id for item in rows] == [items[0].id] and count == 1
    assert not await memory.delete(a.employee_id, items[1].id)
    assert await memory.delete_by_source(a.employee_id, session_id, 1) == 1
    assert await memory.delete_all(a.employee_id) == 0
    assert len(await memory.relevant_for(b.employee_id, "query", 1)) == 1
    assert await memory.delete_all(b.employee_id) == 1
