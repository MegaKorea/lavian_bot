"""Alembic migrations: one history, reversible, and equal to the models."""

import asyncio
import re
from io import StringIO

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, Connection, Constraint, text
from sqlalchemy.ext.asyncio import AsyncConnection

from lavian.db.engine import DatabaseSettings, create_engine
from lavian.db.models import Base
from tests.db.conftest import ALEMBIC_INI

TABLES = set(Base.metadata.tables)
ENUMS = {
    "ui_language",
    "employee_role",
    "employee_status",
    "memory_category",
    "document_status",
    "document_scope",
    "document_format",
}
VERSION_TABLE = "alembic_version"


def test_migrations_have_one_head() -> None:
    assert len(ScriptDirectory.from_config(Config(ALEMBIC_INI)).get_heads()) == 1


@pytest.mark.usefixtures("fake_env")
def test_offline_sql_drops_what_it_creates(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--sql` works without a database URL, and the downgrade leaves no table or type."""
    monkeypatch.delenv("DATABASE_URL")
    up, down = StringIO(), StringIO()
    command.upgrade(Config(ALEMBIC_INI, output_buffer=up), "head", sql=True)
    command.downgrade(Config(ALEMBIC_INI, output_buffer=down), "head:base", sql=True)

    assert "CREATE EXTENSION IF NOT EXISTS vector;" in up.getvalue()
    created = set(re.findall(r"^CREATE (TABLE|TYPE) (\w+)", up.getvalue(), re.MULTILINE))
    dropped = set(re.findall(r"^DROP (TABLE|TYPE) (\w+)", down.getvalue(), re.MULTILINE))
    expected = {("TABLE", name) for name in TABLES} | {("TYPE", name) for name in ENUMS}
    assert created - {("TABLE", VERSION_TABLE)} == expected
    assert dropped - {("TABLE", VERSION_TABLE)} == expected


def _constraints_at_head() -> dict[str, str]:
    """Return the SQL of every constraint by the name that it has after all migrations."""
    sql = StringIO()
    command.upgrade(Config(ALEMBIC_INI, output_buffer=sql), "head", sql=True)
    constraints = dict(
        re.findall(
            r"CONSTRAINT (\w+) ((?:PRIMARY KEY|UNIQUE|FOREIGN KEY|CHECK).*?),? *$",
            sql.getvalue(),
            re.MULTILINE,
        )
    )
    for old, new in re.findall(r"RENAME CONSTRAINT (\w+) TO (\w+);", sql.getvalue()):
        constraints[new] = constraints.pop(old)
    del constraints[f"{VERSION_TABLE}_pkc"]
    return constraints


def _constraints_of_models() -> list[Constraint]:
    return [
        constraint for table in Base.metadata.tables.values() for constraint in table.constraints
    ]


def test_constraint_names_at_head_match_models() -> None:
    """Later migrations find constraints by the models' names; `compare_metadata` skips CHECKs."""
    expected = {constraint.name for constraint in _constraints_of_models()}
    assert "ck_memory_items_content_languages" in expected
    assert set(_constraints_at_head()) == expected


def test_check_conditions_at_head_match_models() -> None:
    """`compare_metadata` would not notice a condition changed in one of the two places only."""
    migrated = {
        name: sql for name, sql in _constraints_at_head().items() if sql.startswith("CHECK")
    }
    assert migrated == {
        constraint.name: f"CHECK ({constraint.sqltext})"
        for constraint in _constraints_of_models()
        if isinstance(constraint, CheckConstraint)
    }


async def _tables_and_enums(database: DatabaseSettings) -> tuple[set[str], set[str]]:
    engine = create_engine(database)
    try:
        async with engine.connect() as connection:
            tables = await connection.scalars(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            )
            enums = await connection.scalars(
                text("SELECT typname FROM pg_type WHERE typtype = 'e'")
            )
            return set(tables), set(enums)
    finally:
        await engine.dispose()


@pytest.mark.db
def test_migration_upgrade_downgrade_roundtrip(
    empty_database: DatabaseSettings, alembic_config: Config
) -> None:
    """Not a coroutine: env.py starts its own event loop."""
    command.upgrade(alembic_config, "head")
    migrated = (TABLES | {VERSION_TABLE}, ENUMS)
    assert asyncio.run(_tables_and_enums(empty_database)) == migrated

    command.downgrade(alembic_config, "base")
    assert asyncio.run(_tables_and_enums(empty_database)) == ({VERSION_TABLE}, set())

    # The extension left by the downgrade must not prevent another upgrade.
    command.upgrade(alembic_config, "head")
    assert asyncio.run(_tables_and_enums(empty_database)) == migrated


@pytest.mark.db
async def test_migrated_schema_matches_models(db_connection: AsyncConnection) -> None:
    """Does not compare CHECK constraints and enum labels, which other tests cover."""

    def differences(connection: Connection) -> list[object]:
        context = MigrationContext.configure(connection, opts={"compare_server_default": True})
        return compare_metadata(context, Base.metadata)

    assert await db_connection.run_sync(differences) == []
