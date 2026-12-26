"""Measures a document search at the size that REQ-002 allows (ADR-011: at most one second).

Not a test: pytest ignores the name, as this writes some 200 MB twice. From `lavian-bot/`, with
`TEST_DATABASE_URL` set: `python -m tests.db.measure_document_search`
"""

import asyncio
import random
import sys
import time
from collections.abc import Sequence
from typing import Final

from alembic import command
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from lavian.core.config import Settings
from lavian.db.engine import DatabaseSettings, create_engine, create_session_factory
from lavian.knowledge.search import MAX_PASSAGES, DocumentSearch
from lavian.llm.embeddings import EmbeddingResult
from tests.conftest import FAKE_ENV
from tests.db.conftest import _alembic_config, _temporary_database

DOCUMENTS: Final = 500
PASSAGES_PER_DOCUMENT: Final = 60
DIMENSIONS: Final = 1536
QUERIES: Final = 3
# More than five: PostgreSQL may then choose another plan for a prepared statement.
SEARCHES: Final = 10
MODEL: Final = "fake/random"

ADD_EMPLOYEE: Final = text("""
    INSERT INTO employees (telegram_user_id, status, created_at, updated_at)
    VALUES (1, 'active', now(), now())
    RETURNING id
""")
ADD_DOCUMENTS: Final = text("""
    INSERT INTO documents
        (title, file_format, scope, status, responsible_id, created_at, embedding_model)
    SELECT 'Document ' || n, 'pdf', 'company', 'ready', :employee_id, now(), :model
    FROM generate_series(1, :documents) AS n
""")
# The condition on `p` is always true. It makes PostgreSQL create a new vector for each row.
ADD_PASSAGES: Final = text("""
    INSERT INTO document_passages (document_id, ordinal, place_kind, place, content, embedding)
    SELECT d.id, p.ordinal, 'page', CAST(p.ordinal AS text),
        repeat(md5(CAST(random() AS text)), 37),
        CAST((
            SELECT array_agg(random() - 0.5)
            FROM generate_series(1, :dimensions) AS g(i)
            WHERE g.i + p.ordinal > 0
        ) AS vector)
    FROM documents AS d CROSS JOIN generate_series(1, :passages) AS p(ordinal)
""")


class RandomEmbeddingGateway:
    """Answers at once, so that only the database is measured."""

    async def embed(self, texts: Sequence[str], *, timeout_seconds: float) -> EmbeddingResult:
        vectors = [[random.uniform(-0.5, 0.5) for _ in range(DIMENSIONS)] for _ in texts]
        return EmbeddingResult(vectors, MODEL)


async def _measure(engine: AsyncEngine, employee_id: int, storage: str) -> None:
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE document_passages"))
        # Only applies to new rows.
        await connection.execute(
            text(f"ALTER TABLE document_passages ALTER COLUMN embedding SET STORAGE {storage}")
        )
        await connection.execute(
            ADD_PASSAGES, {"dimensions": DIMENSIONS, "passages": PASSAGES_PER_DOCUMENT}
        )
        await connection.execute(text("ANALYZE"))

    settings = Settings(_env_file=None, **{name.lower(): FAKE_ENV[name] for name in FAKE_ENV})
    search = DocumentSearch(RandomEmbeddingGateway(), create_session_factory(engine), settings)
    milliseconds = []
    for _ in range(SEARCHES):
        started = time.perf_counter()
        passages = await search.search(employee_id, ["query"] * QUERIES)
        milliseconds.append(round((time.perf_counter() - started) * 1000))
        if len(passages) != MAX_PASSAGES:
            raise RuntimeError(f"expected {MAX_PASSAGES} passages, found {len(passages)}")
    sys.stdout.write(
        f"STORAGE {storage}: {DOCUMENTS * PASSAGES_PER_DOCUMENT} passages,"
        f" {DIMENSIONS} dimensions, {QUERIES} queries:"
        f" slowest {max(milliseconds)} ms, all {milliseconds} ms\n"
    )


async def _run(database: DatabaseSettings) -> None:
    engine = create_engine(database)
    try:
        async with engine.begin() as connection:
            employee_id = await connection.scalar(ADD_EMPLOYEE)
            await connection.execute(
                ADD_DOCUMENTS,
                {"employee_id": employee_id, "model": MODEL, "documents": DOCUMENTS},
            )
        # The first is the default of pgvector.
        for storage in ("EXTERNAL", "PLAIN"):
            await _measure(engine, employee_id, storage)
    finally:
        await engine.dispose()


def main() -> None:
    with _temporary_database() as database:
        command.upgrade(_alembic_config(database), "head")
        asyncio.run(_run(database))


if __name__ == "__main__":
    main()
