"""Composition root shared by polling and webhook applications."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from lavian.bot.commands import CommandRegistry
from lavian.core.config import Settings
from lavian.core.guards import AnonThrottle, RateLimiter, StartLimiter, UpdateDeduper, UserLock
from lavian.db.engine import create_engine, create_session_factory
from lavian.identity.service import IdentityService
from lavian.identity.types import PendingAccount
from lavian.memory.long_term.enqueue import ExtractionQueue
from lavian.memory.long_term.service import MemoryService
from lavian.memory.long_term.snapshots import (
    ExtractionSnapshotStore,
    MemoryWriteLock,
    PendingForgetStore,
)
from lavian.memory.short_term import SessionStore

type PendingHook = Callable[[PendingAccount], Awaitable[None]]


@dataclass(slots=True)
class Container:
    settings: Settings
    redis: Redis
    engine: AsyncEngine
    identity: IdentityService
    sessions: SessionStore
    deduper: UpdateDeduper
    start_limiter: StartLimiter
    rate_limiter: RateLimiter
    anon_throttle: AnonThrottle
    user_lock: UserLock
    memory: MemoryService
    snapshots: ExtractionSnapshotStore
    memory_lock: MemoryWriteLock
    pending_forget: PendingForgetStore
    registry: CommandRegistry = field(default_factory=CommandRegistry)
    on_pending_registered: list[PendingHook] = field(default_factory=list)
    # TASK-001-11 fills these in. The two typed `object` get their own type from
    # TASK-001-25 (AgentRunner) and TASK-001-24 (PreviousTurnForgetter).
    extraction_queue: ExtractionQueue | None = None
    agent_runner: object | None = None
    previous_turn_forgetter: object | None = None

    async def close(self) -> None:
        try:
            await self.redis.aclose()
        finally:
            await self.engine.dispose()


def build_container(
    settings: Settings, *, redis: Redis | None = None, engine: AsyncEngine | None = None
) -> Container:
    if engine is None:
        engine = create_engine(settings)
    if redis is None:
        redis = Redis.from_url(settings.redis_url.get_secret_value())
    factory = create_session_factory(engine)
    sessions = SessionStore(redis, settings)
    return Container(
        settings=settings,
        redis=redis,
        engine=engine,
        identity=IdentityService(factory, redis, sessions.reset),
        sessions=sessions,
        deduper=UpdateDeduper(redis),
        start_limiter=StartLimiter(redis, settings),
        rate_limiter=RateLimiter(redis, settings),
        anon_throttle=AnonThrottle(redis, settings),
        user_lock=UserLock(redis, settings),
        memory=MemoryService(factory, settings),
        snapshots=ExtractionSnapshotStore(redis, settings),
        memory_lock=MemoryWriteLock(redis, settings),
        pending_forget=PendingForgetStore(redis),
    )
