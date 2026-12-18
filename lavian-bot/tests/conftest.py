"""Fixtures shared by the whole test suite. Only fake values; no test reads a real ``.env``."""

import json
import logging
from collections.abc import AsyncIterator, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import fakeredis
import pytest
import structlog

from lavian.core import clock
from lavian.core.config import Settings, get_settings
from lavian.core.logging import NOISY_LOGGERS, AllowlistFormatter, configure_logging

FAKE_ENV = {
    "TELEGRAM_BOT_TOKEN": "123:TEST",
    "TELEGRAM_WEBHOOK_SECRET": "secret-test",
    "DATABASE_URL": "postgresql+asyncpg://lavian:test@localhost:5432/lavian_test",
    "REDIS_URL": "redis://localhost:6379/0",
    "CELERY_BROKER_URL": "redis://localhost:6379/1",
    "LLM_MODEL": "fake/chat",
    "LLM_MEMORY_MODEL": "fake/memory",
    "LLM_API_KEY": "sk-test-NOTREAL",
}


@pytest.fixture(autouse=True)
def _isolate_process_state() -> Iterator[None]:
    """Undo settings caching and logging configuration done by a test."""
    root = logging.getLogger()
    root_level = root.level
    noisy_levels = {name: logging.getLogger(name).level for name in NOISY_LOGGERS}
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
    structlog.reset_defaults()
    logging.captureWarnings(False)
    for handler in root.handlers[:]:
        if isinstance(handler.formatter, AllowlistFormatter):
            root.removeHandler(handler)
    root.setLevel(root_level)
    for name, level in noisy_levels.items():
        logging.getLogger(name).setLevel(level)


@pytest.fixture
def fake_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, str]:
    """Environment with the required variables only, in a directory without ``.env``."""
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    for name, value in FAKE_ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.chdir(tmp_path)
    return FAKE_ENV


@pytest.fixture
def settings(fake_env: dict[str, str]) -> Settings:
    """Settings with fake values; `get_settings()` returns the same object."""
    return get_settings()


@pytest.fixture
async def fake_redis() -> AsyncIterator[fakeredis.FakeAsyncRedis]:
    """Empty in-memory Redis with the ``redis.asyncio`` API, not shared between tests."""
    client = fakeredis.FakeAsyncRedis(server=fakeredis.FakeServer(), decode_responses=True)
    yield client
    await client.aclose()


class FrozenClock:
    """Controls what `clock.now()` returns."""

    def __init__(self, current: datetime) -> None:
        self.set(current)

    def set(self, current: datetime) -> None:
        assert current.tzinfo is not None, "frozen time must be timezone-aware"
        self.current = current

    def advance(self, delta: timedelta) -> None:
        self.current += delta


@pytest.fixture
def frozen_clock(settings: Settings) -> Iterator[FrozenClock]:
    """Freeze `clock.now()` at 2026-01-01T00:00+07:00 until moved by the test."""
    frozen = FrozenClock(datetime.fromisoformat("2026-01-01T00:00:00+07:00"))
    clock.set_source(lambda: frozen.current)
    yield frozen
    clock.set_source(None)


class LogCapture(logging.Handler):
    """Collects log lines exactly as they would be written."""

    def __init__(self) -> None:
        super().__init__()
        self.setFormatter(AllowlistFormatter())
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))

    @property
    def records(self) -> list[dict[str, Any]]:
        return [json.loads(line) for line in self.lines]

    @property
    def text(self) -> str:
        """Everything logged, unescaped, to search for leaked content."""
        return "\n".join(json.dumps(record, ensure_ascii=False) for record in self.records)


@pytest.fixture
def log_capture() -> LogCapture:
    """Configure logging as in production and capture every rendered record."""
    configure_logging()
    capture = LogCapture()
    logging.getLogger().addHandler(capture)
    return capture
