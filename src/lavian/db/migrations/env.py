"""Alembic environment. Run from the tier directory: ``uv run alembic upgrade head``.

Only ``DATABASE_URL`` is needed, from the environment or ``.env``; with ``--sql`` not even that.
"""

import asyncio

from alembic import context
from sqlalchemy import Connection

from lavian.core.logging import configure_logging
from lavian.db.engine import DatabaseSettings, create_engine
from lavian.db.models import Base


def run_offline() -> None:
    """Write the SQL to stdout, which is why logging to stdout is not configured here."""
    context.configure(
        dialect_name="postgresql",
        target_metadata=Base.metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run_on(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    # Tests pass their settings here instead of through the environment.
    settings = context.config.attributes.get("settings") or DatabaseSettings()
    if context.config.cmd_opts is not None:  # started by the alembic command
        configure_logging(settings.log_level)
    engine = create_engine(settings)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(_run_on)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    asyncio.run(run_online())
