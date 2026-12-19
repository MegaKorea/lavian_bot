"""Database URL, engine and transaction scope."""

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, async_sessionmaker

from lavian.db.engine import DatabaseSettings, create_engine, parse_database_url, session_scope
from lavian.db.models import Department


def test_parse_database_url() -> None:
    url = parse_database_url(SecretStr("postgresql+asyncpg://lavian:p%40ss@db.test:5433/lavian"))
    assert (url.username, url.password) == ("lavian", "p@ss")
    assert (url.host, url.port, url.database) == ("db.test", 5433, "lavian")


@pytest.mark.parametrize(
    "value",
    [
        "",
        "hunter2",
        "postgresql://lavian:hunter2@db.test:5432/lavian",
        "postgresql+psycopg://lavian:hunter2@db.test:5432/lavian",
        "postgresql+asyncpg://lavian:hunter2@db.test:port/lavian",
        "postgresql+asyncpg://lavian:hunter2@db.test:5432",
        "postgresql+asyncpg://lavian:hunter2@db.test:5432/",
    ],
)
def test_parse_database_url_error_hides_password(value: str) -> None:
    with pytest.raises(ValueError, match="database URL must look like") as caught:
        parse_database_url(SecretStr(value))
    assert "hunter2" not in str(caught.value)
    assert caught.value.__context__ is None


def test_engine_hides_parameters() -> None:
    """Parameters hold names and memory content, which must not reach error messages."""
    engine = create_engine(
        DatabaseSettings(
            _env_file=None,
            database_url=SecretStr("postgresql+asyncpg://lavian:test@db.test:5432/lavian"),
        )
    )
    assert engine.sync_engine.hide_parameters is True


@pytest.mark.db
async def test_session_scope_commits_or_rolls_back(
    db_connection: AsyncConnection, db_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    async with session_scope(db_session_factory) as session:
        session.add(Department(name="Sales"))
    with pytest.raises(RuntimeError, match="boom"):
        async with session_scope(db_session_factory) as session:
            session.add(Department(name="Marketing"))
            await session.flush()
            assert await session.scalar(select(func.count()).select_from(Department)) == 2
            raise RuntimeError("boom")
    assert (await db_connection.scalars(select(Department.name))).all() == ["Sales"]
