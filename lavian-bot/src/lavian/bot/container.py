"""Composition root shared by polling and webhook applications."""

from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass, field

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine

from lavian.agent.runner import AgentRunner
from lavian.bot.commands import CommandRegistry
from lavian.core.config import Settings
from lavian.core.guards import AnonThrottle, RateLimiter, StartLimiter, UpdateDeduper, UserLock
from lavian.db.engine import create_engine, create_session_factory
from lavian.identity.service import IdentityService
from lavian.identity.types import PendingAccount
from lavian.knowledge.access import DocumentAccess
from lavian.knowledge.queue import IngestionQueue
from lavian.knowledge.search import DocumentSearch
from lavian.knowledge.service import DocumentService
from lavian.llm.embeddings import LiteLLMEmbeddingGateway
from lavian.llm.litellm_gateway import LiteLLMGateway
from lavian.memory.long_term.enqueue import ExtractionQueue
from lavian.memory.long_term.forget import PreviousTurnForgetter
from lavian.memory.long_term.service import MemoryService
from lavian.memory.long_term.snapshots import (
    ExtractionSnapshotStore,
    MemoryWriteLock,
    PendingForgetStore,
)
from lavian.memory.short_term import SessionStore
from lavian.worker.queue import CeleryExtractionQueue, CeleryIngestionQueue, CeleryPublisher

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
    documents: DocumentService
    document_access: DocumentAccess
    agent_runner: AgentRunner
    previous_turn_forgetter: PreviousTurnForgetter
    extraction_queue: ExtractionQueue
    ingestion_queue: IngestionQueue
    registry: CommandRegistry = field(default_factory=CommandRegistry)
    on_pending_registered: list[PendingHook] = field(default_factory=list)

    async def close(self) -> None:
        """Close the queues, then Redis and then the engine, even if one of them fails."""
        async with AsyncExitStack() as last_first:
            last_first.push_async_callback(self.engine.dispose)
            last_first.push_async_callback(self.redis.aclose)
            last_first.callback(self.ingestion_queue.close)
            last_first.callback(self.extraction_queue.close)


def build_container(
    settings: Settings, *, redis: Redis | None = None, engine: AsyncEngine | None = None
) -> Container:
    # Imported here so that the Telegram adapter itself does not depend on Celery.
    from lavian.worker.publisher import create_publisher

    if engine is None:
        engine = create_engine(settings)
    if redis is None:
        redis = Redis.from_url(settings.redis_url.get_secret_value())
    factory = create_session_factory(engine)
    sessions = SessionStore(redis, settings)
    memory = MemoryService(factory, settings)
    snapshots = ExtractionSnapshotStore(redis, settings)
    memory_lock = MemoryWriteLock(redis, settings)
    pending_forget = PendingForgetStore(redis)
    document_search = None
    if settings.documents_enabled:
        document_search = DocumentSearch(LiteLLMEmbeddingGateway(settings), factory, settings)
    publisher = CeleryPublisher(create_publisher(settings))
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
        memory=memory,
        snapshots=snapshots,
        memory_lock=memory_lock,
        pending_forget=pending_forget,
        documents=DocumentService(factory, settings),
        # Also without the search: an open conversation may still hold an answer from documents.
        document_access=DocumentAccess(factory),
        agent_runner=AgentRunner(
            LiteLLMGateway(settings), memory, settings, documents=document_search
        ),
        previous_turn_forgetter=PreviousTurnForgetter(
            sessions, snapshots, memory, memory_lock, pending_forget
        ),
        extraction_queue=CeleryExtractionQueue(publisher),
        ingestion_queue=CeleryIngestionQueue(publisher),
    )
