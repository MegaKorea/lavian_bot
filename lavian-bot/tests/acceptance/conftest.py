"""Fixtures of the acceptance tests of REQ-001; TASK-001-18 uses them too.

PostgreSQL is real: `TEST_DATABASE_URL` names a server, on which a temporary database is created.
Redis is real when `TEST_REDIS_URL` is set and fakeredis otherwise, as CI has no Redis.
"""

import os
from collections.abc import AsyncIterator, Awaitable, Callable

import fakeredis
import pytest
from redis.asyncio import Redis
from telegram import User

from lavian.core.config import Settings
from lavian.core.logging import configure_logging
from lavian.db.engine import DatabaseSettings
from tests.acceptance.harness import AcceptanceHarness, log_marker_scan
from tests.conftest import FrozenClock, LogCapture
from tests.db.conftest import migrated_database as migrated_database
from tests.llm_eval.environment import REDIS_VARIABLE, require_test_redis


@pytest.fixture
def open_redis() -> Callable[[], Redis]:
    """Opens a new connection to the Redis of this test, returning bytes as in production."""
    if url := os.getenv(REDIS_VARIABLE):
        require_test_redis(url)
        return lambda: Redis.from_url(url)
    server = fakeredis.FakeServer()
    return lambda: fakeredis.FakeAsyncRedis(server=server)


@pytest.fixture
async def harness(
    migrated_database: DatabaseSettings,
    settings: Settings,
    open_redis: Callable[[], Redis],
    frozen_clock: FrozenClock,
    log_capture: LogCapture,
) -> AsyncIterator[AcceptanceHarness]:
    """The running bot. After the test, nothing in ``harness.markers`` may be in the log."""
    # So that every flow is also checked for what only this level writes (AC-18).
    configure_logging("DEBUG")
    bot = AcceptanceHarness(settings, migrated_database, open_redis, frozen_clock)
    try:
        await bot.open()
        yield bot
    finally:
        await bot.close()
    log_marker_scan(log_capture, bot.markers)


@pytest.fixture
def active_employee(harness: AcceptanceHarness) -> Callable[..., Awaitable[User]]:
    """Creates an active employee; see `AcceptanceHarness.active_employee`."""
    return harness.active_employee


@pytest.fixture
async def library(harness: AcceptanceHarness) -> AcceptanceHarness:
    """Enable document handling only in REQ-002 scenarios."""
    harness.settings = harness.settings.model_copy(
        update={"embedding_model": harness.embedding.model}
    )
    await harness.restart()
    return harness
