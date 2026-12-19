"""Databases for the migration and schema tests.

`TEST_DATABASE_URL` only says which server to use and needs the right to create databases.
Migrations run in new databases, dropped afterwards, so that they can neither touch existing
data nor collide with the schemas that other fixtures create in the database of the URL.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from lavian.core.config import Settings
from lavian.db.engine import DatabaseSettings, create_engine, parse_database_url

ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"


async def _run_on_server(server: URL, statement: str) -> None:
    # Databases cannot be created or dropped inside a transaction.
    engine = create_async_engine(server, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as connection:
            await connection.execute(text(statement))
    finally:
        await engine.dispose()


@contextmanager
def _temporary_database() -> Iterator[DatabaseSettings]:
    """Create an empty database and drop it at the end.

    Synchronous because Alembic's env.py calls `asyncio.run`, which a running loop forbids.
    """
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("set TEST_DATABASE_URL to a PostgreSQL asyncpg test database")
    server = parse_database_url(SecretStr(url))
    # Random, so the statement at the end can only drop the database created here.
    name = f"lavian_test_{uuid4().hex}"
    # Unlike template1, template0 is always empty and nobody can be connected to it.
    asyncio.run(_run_on_server(server, f"CREATE DATABASE {name} TEMPLATE template0"))
    try:
        database_url = server.set(database=name).render_as_string(hide_password=False)
        yield DatabaseSettings(_env_file=None, database_url=SecretStr(database_url))
    finally:
        # FORCE: a connection leaked by a failed test must not keep the database alive.
        asyncio.run(_run_on_server(server, f"DROP DATABASE {name} WITH (FORCE)"))


def _alembic_config(database: DatabaseSettings) -> Config:
    config = Config(ALEMBIC_INI)
    config.attributes["settings"] = database
    return config


@pytest.fixture
def empty_database() -> Iterator[DatabaseSettings]:
    """Database of one test, which may upgrade and downgrade it."""
    with _temporary_database() as database:
        yield database


@pytest.fixture
def alembic_config(empty_database: DatabaseSettings) -> Config:
    """Alembic configuration for `empty_database`."""
    return _alembic_config(empty_database)


@pytest.fixture(scope="session")
def migrated_database() -> Iterator[DatabaseSettings]:
    """Database at the latest revision, shared by the tests that roll their changes back."""
    with _temporary_database() as database:
        command.upgrade(_alembic_config(database), "head")
        yield database


@pytest.fixture
async def db_connection(
    migrated_database: DatabaseSettings,
    settings: Settings,  # the models' default timestamps read the configured time zone
) -> AsyncIterator[AsyncConnection]:
    """Connection in a transaction that is rolled back after the test."""
    # One engine per test: an asyncpg connection belongs to the event loop of its test.
    engine = create_engine(migrated_database)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            yield connection
            await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.fixture
def db_session_factory(db_connection: AsyncConnection) -> async_sessionmaker[AsyncSession]:
    """Sessions that only end a savepoint on commit and on rollback, also after a DB error."""
    return async_sessionmaker(
        db_connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )


@pytest.fixture
async def db_session(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Session on the migrated schema; nothing it commits outlives the test."""
    async with db_session_factory() as session:
        yield session
