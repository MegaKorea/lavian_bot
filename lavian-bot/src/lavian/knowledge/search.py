"""Finding the passages closest to a question among the documents an employee may read (ADR-011)."""

import time
from collections.abc import Sequence
from typing import Final
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import BigInteger, Float, Select, any_, exists, func, literal, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lavian.core.config import Settings
from lavian.db.models import Document as DocumentRow
from lavian.db.models import DocumentFormat, DocumentStatus
from lavian.db.models import DocumentPassage as PassageRow
from lavian.knowledge.access import document_labels, select_visible
from lavian.knowledge.types import Passage, Place, PlaceKind, VisibleDocument
from lavian.llm.embeddings import EmbeddingGateway

MAX_PASSAGES: Final = 8
# Leaves room for a second document that says something else (AC-13).
MAX_PASSAGES_PER_DOCUMENT: Final = 5

# All statements of a search see the same data, so rights cannot change between them.
_SNAPSHOT: Final = {"isolation_level": "REPEATABLE READ", "postgresql_readonly": True}

log = structlog.get_logger()


class EmbeddingModelChanged(Exception):  # noqa: N818 (name fixed by DESIGN-002)
    """A document was embedded with another model, so its vectors cannot be compared."""


class DocumentSearch:
    """Finds passages with the rights that the employee has at that moment."""

    def __init__(
        self,
        gateway: EmbeddingGateway,
        sessions: async_sessionmaker[AsyncSession],
        settings: Settings,
    ) -> None:
        self._gateway = gateway
        self._sessions = sessions
        self._timeout_seconds = settings.embedding_timeout_seconds
        self._timezone = ZoneInfo(settings.timezone)

    async def search(self, employee_id: int, queries: Sequence[str]) -> list[Passage]:
        """Return the passages closest to any of the queries, closest first.

        An empty list only means that there is no passage the employee may read. Everything else
        raises: `LLMUnavailable`, `EmbeddingModelChanged` or the database's error (AC-21).
        """
        started = time.perf_counter()
        embedding = await self._gateway.embed(queries, timeout_seconds=self._timeout_seconds)
        async with self._sessions() as session:
            await session.connection(execution_options=_SNAPSHOT)
            await _require_one_model(session, embedding.model)
            visible = await session.execute(select_visible(employee_id))
            labels = document_labels([VisibleDocument(*row) for row in visible], self._timezone)
            rows = (await session.execute(_select_closest(embedding.vectors, list(labels)))).all()
        passages = [
            Passage(
                passage_id=row.id,
                document_id=row.document_id,
                label=labels[row.document_id],
                file_format=row.file_format,
                place=Place(PlaceKind(row.place_kind), row.place) if row.place_kind else None,
                content=row.content,
            )
            for row in rows
        ]
        log.info(
            "documents.search",
            employee_id=employee_id,
            passages=len(passages),
            latency_ms=round((time.perf_counter() - started) * 1000),
        )
        return passages


async def _require_one_model(session: AsyncSession, model: str) -> None:
    """Refuse to compare vectors of different models, whose numbers have nothing in common.

    Looks at every ready document: an error that depended on the rights of the employee would
    reveal that a hidden document exists.
    """
    other_model = exists().where(
        DocumentRow.status == DocumentStatus.READY,
        # Also true for NULL, where the model is unknown.
        DocumentRow.embedding_model.is_distinct_from(model),
    )
    if await session.scalar(select(other_model)):
        log.error("documents.model_mismatch", model=model)
        raise EmbeddingModelChanged


def _select_closest(
    vectors: Sequence[list[float]], document_ids: Sequence[int]
) -> Select[int, int, DocumentFormat, str | None, str | None, str]:
    """Select the passages with the smallest distance to any vector, from these documents only."""
    cosine_distance = PassageRow.embedding.op("<=>", return_type=Float())
    distance = func.least(*(cosine_distance(vector) for vector in vectors))
    # Passages at the same distance are ordered by ID, so that a search can be repeated.
    ranked = (
        select(
            PassageRow.id,
            distance.label("distance"),
            func.row_number()
            .over(partition_by=PassageRow.document_id, order_by=(distance, PassageRow.id))
            .label("rank"),
        )
        .where(PassageRow.document_id == any_(literal(document_ids, ARRAY(BigInteger))))
        .subquery()
    )
    closest = (
        select(ranked.c.id, ranked.c.distance)
        .where(ranked.c.rank <= MAX_PASSAGES_PER_DOCUMENT)
        .order_by(ranked.c.distance, ranked.c.id)
        .limit(MAX_PASSAGES)
        .subquery()
    )
    # The contents are read last, for these few passages, and not sorted with all others.
    return (
        select(
            PassageRow.id,
            PassageRow.document_id,
            DocumentRow.file_format,
            PassageRow.place_kind,
            PassageRow.place,
            PassageRow.content,
        )
        .join(closest, closest.c.id == PassageRow.id)
        .join(DocumentRow, DocumentRow.id == PassageRow.document_id)
        .order_by(closest.c.distance, PassageRow.id)
    )
