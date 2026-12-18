"""Async engine, session factory and transaction scope.

Nothing here is global: an asyncpg connection belongs to the event loop that opened it, so
each process creates its own engine and passes the session factory to whoever needs it.
asyncpg works on both Windows event loops, so no event loop policy has to be set.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from pydantic import SecretStr
from sqlalchemy import URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from lavian.core.config import LogSettings, Settings

DRIVER = "postgresql+asyncpg"


class DatabaseSettings(LogSettings):
    """What migrations need, so that they run without the bot's other settings."""

    database_url: SecretStr


def create_engine(settings: Settings | DatabaseSettings) -> AsyncEngine:
    """Create the engine. It connects on first use; the caller must `dispose()` it."""
    return create_async_engine(
        parse_database_url(settings.database_url),
        pool_pre_ping=True,
        # Parameters hold names and memory content, which must not end up in error messages.
        hide_parameters=True,
    )


def parse_database_url(secret: SecretStr) -> URL:
    """Parse the URL; errors never quote it because it contains the password."""
    url: URL | None = None
    try:
        url = make_url(secret.get_secret_value())
    except (ArgumentError, ValueError):
        pass
    # Raised outside the except block so the original error is not kept in __context__.
    if url is None or url.drivername != DRIVER or not url.database:
        raise ValueError(f"database URL must look like {DRIVER}://user:password@host:port/name")
    return url


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Objects stay readable after commit; reloading them lazily is impossible with asyncio."""
    return async_sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def session_scope(
    session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Run a block in one transaction: commit at the end, roll back on any exception."""
    async with session_factory() as session, session.begin():
        yield session
