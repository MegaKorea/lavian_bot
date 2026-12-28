"""The Celery application, and the services that each worker process keeps (ADR-003).

Celery tasks are synchronous. Every worker process therefore owns one event loop for its whole
life: the engine and the Redis client belong to the loop that first used them, so a new loop
per task would fail from the second task on.
"""

import asyncio
import re
import sys
from contextlib import AsyncExitStack, suppress
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Final
from urllib.parse import urlsplit

from celery import Celery, signals  # type: ignore[import-untyped]
from celery.bin.celery import celery as celery_cli  # type: ignore[import-untyped]
from celery.local import PromiseProxy  # type: ignore[import-untyped]
from celery.schedules import crontab  # type: ignore[import-untyped]
from kombu.connection import Connection
from pydantic import SecretStr
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from telegram import Bot

from lavian.core.config import LogSettings, Settings, get_settings
from lavian.core.logging import configure_logging
from lavian.db.engine import create_engine, create_session_factory, parse_database_url
from lavian.knowledge.ingestion import DocumentIngestor, processing_limits
from lavian.knowledge.queue import IngestionQueue
from lavian.llm.embeddings import EmbeddingGateway, LiteLLMEmbeddingGateway
from lavian.llm.gateway import LLMGateway

# Imported here, thus before prefork forks: a child has only seconds to start, and LiteLLM is
# slow to import.
from lavian.llm.litellm_gateway import LiteLLMGateway
from lavian.memory.long_term.extraction import MemoryExtractor
from lavian.memory.long_term.service import MemoryService
from lavian.memory.long_term.snapshots import ExtractionSnapshotStore, MemoryWriteLock
from lavian.worker.queue import (
    DOCUMENTS_QUEUE,
    INGEST_TASK,
    CeleryIngestionQueue,
    CeleryPublisher,
)
from lavian.worker.telegram_files import DocumentReporter, TelegramFiles, close_bot, create_bot

PURGE_TASK: Final = "lavian.purge_blocked_memories"
SWEEP_TASK: Final = "lavian.sweep_documents"
SWEEP_INTERVAL: Final = timedelta(minutes=5)
# Celery's own name for it, which tasks without a queue go to.
DEFAULT_QUEUE: Final = "celery"

# A safety net only: MEMORY_EXTRACT_TIMEOUT_SECONDS, applied on the loop, must be shorter.
EXTRACT_SOFT_LIMIT_SECONDS: Final = 60
EXTRACT_HARD_LIMIT_SECONDS: Final = 75

# How long one Redis reply may take. This also bounds how old a `memlock` can be when the
# extractor learns that it has it; see WRITE_TIMEOUT_SECONDS.
REDIS_TIMEOUT_SECONDS: Final = 5
CLOSE_TIMEOUT_SECONDS: Final = 10
# Cleaning up may start further tasks.
MAX_DRAIN_ROUNDS: Final = 3

EXIT_USAGE: Final = 2


def check_redis_url(name: str, secret: SecretStr) -> str:
    """Return the URL if Redis clients can parse it; errors never quote it.

    The clients' own errors, and Celery's start banner, can show the part of a password that
    follows an unescaped ``/``, ``?`` or ``#``.
    """
    value = secret.get_secret_value()
    valid = False
    # Any error at all: the parsers raise various types, such as KeyError for an unknown value of
    # `ssl_cert_reqs`, and every one of them may quote the URL.
    with suppress(Exception):
        url = urlsplit(value)
        _ = url.port  # raises if it is not a port
        valid = (
            url.scheme in {"redis", "rediss"}
            and bool(url.hostname)
            and re.fullmatch(r"(/[0-9]*)?", url.path) is not None
            # An "@" here means that what precedes it was meant to be the password.
            and "@" not in url.query
            and "#" not in value
            # Kombu separates alternative servers with it, even inside a password.
            and ";" not in value
        )
        if valid:
            # Neither of them connects.
            valid = False
            Connection(value)  # type: ignore[no-untyped-call]
            Redis.from_url(value)
            valid = True
    # Raised outside the block above so that the original error is not kept in __context__.
    if not valid:
        raise ValueError(
            f"{name} must look like redis://:password@host:port/number, "
            "with special characters in the password percent-encoded"
        )
    return value


def broker_key_options(settings: Settings) -> dict[str, str]:
    """Separate Celery keys when both clients share one Redis Cloud endpoint."""
    if settings.celery_broker_url == settings.redis_url:
        return {"global_keyprefix": "lavian:celery:"}
    return {}


def _celery_config() -> dict[str, Any]:
    settings = get_settings()
    limits = processing_limits(settings)
    beat_schedule: dict[str, Any] = {
        "purge-blocked-memories": {"task": PURGE_TASK, "schedule": crontab(hour=3, minute=0)},
    }
    if settings.documents_enabled:
        beat_schedule["sweep-documents"] = {"task": SWEEP_TASK, "schedule": SWEEP_INTERVAL}
    return {
        "broker_url": check_redis_url("CELERY_BROKER_URL", settings.celery_broker_url),
        "broker_transport_options": broker_key_options(settings),
        "timezone": settings.timezone,
        "task_acks_late": True,
        "worker_prefetch_multiplier": 1,
        "task_ignore_result": True,
        "worker_hijack_root_logger": False,
        # A worker takes tasks from all of them, unless `-Q` names some. The queue of documents is
        # there even when they are turned off, so that tasks from before do not stay in it.
        "task_default_queue": DEFAULT_QUEUE,
        "task_queues": {DEFAULT_QUEUE: {}, DOCUMENTS_QUEUE: {}},
        "task_annotations": {
            INGEST_TASK: {
                "soft_time_limit": limits.soft_limit_seconds,
                "time_limit": limits.hard_limit_seconds,
            },
        },
        "beat_schedule": beat_schedule,
    }


app: Final = Celery("lavian", include=["lavian.worker.tasks"])
# Evaluated on first use, so that importing this module needs no settings. With `add_defaults`,
# Celery would forget the function if the settings are invalid, and go on with its own defaults.
app.config_from_object(PromiseProxy(_celery_config))


@dataclass(frozen=True, slots=True)
class DocumentServices:
    """What the tasks about company documents need."""

    # Its `repr` contains the token.
    bot: Bot = field(repr=False)
    queue: IngestionQueue
    ingestor: DocumentIngestor
    reporter: DocumentReporter

    async def close(self) -> None:
        try:
            self.queue.close()
        finally:
            await close_bot(self.bot)


@dataclass(frozen=True, slots=True)
class WorkerServices:
    """What the tasks of one process share. Only to be used on `loop`."""

    loop: asyncio.AbstractEventLoop
    settings: Settings
    redis: Redis
    engine: AsyncEngine
    memory: MemoryService
    extractor: MemoryExtractor
    # None while documents are turned off.
    documents: DocumentServices | None

    def close(self) -> None:
        try:
            drain_loop(self.loop)
            self.loop.run_until_complete(asyncio.wait_for(self._release(), CLOSE_TIMEOUT_SECONDS))
        finally:
            self.loop.close()

    async def _release(self) -> None:
        async with AsyncExitStack() as last_first:
            last_first.push_async_callback(self.engine.dispose)
            last_first.push_async_callback(self.redis.aclose)
            if self.documents:
                last_first.push_async_callback(self.documents.close)
        await self.loop.shutdown_asyncgens()


def build_services(
    settings: Settings,
    *,
    redis: Redis | None = None,
    engine: AsyncEngine | None = None,
    llm: LLMGateway | None = None,
    embeddings: EmbeddingGateway | None = None,
) -> WorkerServices:
    """Create the services on a new event loop. Nothing connects before the first task."""
    if redis is None:
        redis = Redis.from_url(
            settings.redis_url.get_secret_value(),
            socket_timeout=REDIS_TIMEOUT_SECONDS,
            socket_connect_timeout=REDIS_TIMEOUT_SECONDS,
        )
    if engine is None:
        engine = create_engine(settings)
    sessions = create_session_factory(engine)
    memory = MemoryService(sessions, settings)
    extractor = MemoryExtractor(
        llm or LiteLLMGateway(settings),
        memory,
        ExtractionSnapshotStore(redis, settings),
        MemoryWriteLock(redis, settings),
    )
    documents = None
    if settings.documents_enabled:
        documents = _build_document_services(settings, sessions, embeddings)
    return WorkerServices(
        loop=asyncio.new_event_loop(),
        settings=settings,
        redis=redis,
        engine=engine,
        memory=memory,
        extractor=extractor,
        documents=documents,
    )


def _build_document_services(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    embeddings: EmbeddingGateway | None,
) -> DocumentServices:
    # Imported here because it imports this module.
    from lavian.worker.publisher import create_publisher

    bot = create_bot(settings)
    queue = CeleryIngestionQueue(CeleryPublisher(create_publisher(settings)))
    ingestor = DocumentIngestor(
        sessions,
        TelegramFiles(bot),
        embeddings or LiteLLMEmbeddingGateway(settings),
        queue,
        settings,
    )
    return DocumentServices(bot, queue, ingestor, DocumentReporter(bot, sessions))


def drain_loop(loop: asyncio.AbstractEventLoop) -> None:
    """Cancel what is left on a stopped loop and let it finish its cleanup."""
    for _ in range(MAX_DRAIN_ROUNDS):
        leftover = asyncio.all_tasks(loop)
        if not leftover:
            return
        for task in leftover:
            task.cancel()
        loop.run_until_complete(asyncio.gather(*leftover, return_exceptions=True))


_services: WorkerServices | None = None


def worker_services() -> WorkerServices:
    """Return the services of this process; they exist only in a process that runs tasks."""
    if _services is None:
        raise RuntimeError("the worker process has not been initialized")
    return _services


def start_services(**_: object) -> None:
    global _services
    if _services is None:
        _services = build_services(get_settings())


def dispose_services(**_: object) -> None:
    """Release the services, if there are any. May be called again."""
    global _services
    services, _services = _services, None
    if services is not None:
        services.close()


def setup_logging(**_: object) -> None:
    """Replace Celery's logging setup, whose handlers would write unfiltered messages."""
    configure_logging(LogSettings().log_level)


signals.setup_logging.connect(setup_logging)
signals.worker_process_init.connect(start_services)
signals.worker_process_shutdown.connect(dispose_services)
# The solo pool sends `worker_process_init`, but not `worker_process_shutdown`.
signals.worker_shutdown.connect(dispose_services)


def run(argv: list[str]) -> int:
    """Run ``celery worker`` with the given arguments until it is stopped."""
    settings = get_settings()
    if settings.memory_extract_timeout_seconds >= EXTRACT_SOFT_LIMIT_SECONDS:
        return _usage_error(
            f"MEMORY_EXTRACT_TIMEOUT_SECONDS must be less than {EXTRACT_SOFT_LIMIT_SECONDS}"
        )
    if settings.documents_enabled and (
        settings.document_parse_timeout_seconds >= settings.document_process_timeout_seconds
    ):
        return _usage_error(
            "DOCUMENT_PARSE_TIMEOUT_SECONDS must be less than DOCUMENT_PROCESS_TIMEOUT_SECONDS"
        )
    # Celery only logs an error in `start_services`: the worker would go on and lose every task.
    try:
        check_redis_url("CELERY_BROKER_URL", settings.celery_broker_url)
        check_redis_url("REDIS_URL", settings.redis_url)
        parse_database_url(settings.database_url)
    except ValueError as exc:
        return _usage_error(str(exc))
    args = list(argv)
    if sys.platform == "win32":
        if "-B" in args or "--beat" in args:
            return _usage_error(
                "-B does not work on Windows; run beat as a separate process: "
                "celery -A lavian.worker.celery_app beat"
            )
        # Celery's default pool, prefork, does not support Windows.
        if not any(arg == "--pool" or arg.startswith(("-P", "--pool=")) for arg in args):
            args.append("--pool=solo")
    try:
        # Unlike `app.worker_main`, this reports usage errors and returns the exit code.
        celery_cli.main(args=["--app", __name__, "worker", *args], prog_name="lavian")
    except SystemExit as exc:
        if exc.code is None:
            return 0
        return exc.code if isinstance(exc.code, int) else 1
    return 0


def _usage_error(message: str) -> int:
    sys.stderr.write(f"lavian worker: {message}\n")
    return EXIT_USAGE
