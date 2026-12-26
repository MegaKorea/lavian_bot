"""Queries on `documents` for administrators. The caller checks their rights and commits."""

from typing import Final

from sqlalchemy import ColumnElement, Select, delete, exists, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from lavian.db.models import Document as DocumentRow
from lavian.db.models import DocumentStatus

_MAX_BIGINT: Final = 2**63 - 1
# Any number that no other advisory lock in this database uses.
_COUNT_LOCK: Final = 2_002_015


def _has_id(document_id: int) -> ColumnElement[bool]:
    """IDs come from a button; the driver raises for one that is not a bigint."""
    return DocumentRow.id == document_id if 0 < document_id <= _MAX_BIGINT else false()


def _select_with_replacement() -> Select[DocumentRow, bool]:
    """Select each document, newest first, and whether another one would replace it."""
    replacement = aliased(DocumentRow)
    has_replacement = exists().where(replacement.replaces_id == DocumentRow.id)
    return select(DocumentRow, has_replacement).order_by(
        DocumentRow.created_at.desc(), DocumentRow.id.desc()
    )


async def _read(
    session: AsyncSession, statement: Select[DocumentRow, bool]
) -> list[tuple[DocumentRow, bool]]:
    rows = await session.execute(statement)
    return [(document, has_replacement) for document, has_replacement in rows]


async def read_document(session: AsyncSession, document_id: int) -> tuple[DocumentRow, bool] | None:
    found = await _read(session, _select_with_replacement().where(_has_id(document_id)))
    return found[0] if found else None


async def read_by_title(session: AsyncSession, title: str) -> list[tuple[DocumentRow, bool]]:
    same_title = func.lower(DocumentRow.title) == func.lower(title)
    return await _read(session, _select_with_replacement().where(same_title))


async def read_page(
    session: AsyncSession, offset: int, limit: int
) -> tuple[list[tuple[DocumentRow, bool]], int]:
    """Return one page and the number of documents on all pages."""
    page = await _read(session, _select_with_replacement().offset(offset).limit(limit))
    total = await session.scalar(select(func.count(DocumentRow.id)))
    return page, total or 0


async def lock_document(session: AsyncSession, document_id: int) -> DocumentRow | None:
    """Keep others from changing or deleting the document until the transaction ends.

    None if there is no such document, also if it disappears while this waits for its lock.
    """
    return await session.scalar(select(DocumentRow).where(_has_id(document_id)).with_for_update())


async def lock_with_replacement(
    session: AsyncSession, document_id: int
) -> tuple[DocumentRow | None, DocumentRow | None]:
    """Lock the document and then the one that would replace it, if any.

    Every transaction that needs both rows must lock them in this order, or two of them could
    wait for each other. It takes two statements: a single one would lock the rows in the order
    of its scan, and miss a replacement added by the transaction that it waited for.
    """
    document = await lock_document(session, document_id)
    if document is None:
        return None, None
    replacement = await session.scalar(
        select(DocumentRow).where(DocumentRow.replaces_id == document_id).with_for_update()
    )
    return document, replacement


async def lock_count(session: AsyncSession) -> int:
    """Return how many documents count towards the limit, which no replacement does.

    Whoever makes this number grow must call this first: one transaction at a time gets past
    it, and the next one waits until that one has ended. Documents must be locked before, never
    after, so that the one that got past it waits for nobody and there is no deadlock.
    """
    # In its own statement: the count sees only what was committed before it started.
    await session.execute(select(func.pg_advisory_xact_lock(_COUNT_LOCK)))
    total = await session.scalar(
        select(func.count(DocumentRow.id)).where(
            DocumentRow.status != DocumentStatus.FAILED, DocumentRow.replaces_id.is_(None)
        )
    )
    return total or 0


async def delete_document(session: AsyncSession, document_id: int) -> None:
    """Delete the document. The database also deletes its passages and its replacement."""
    await session.execute(delete(DocumentRow).where(DocumentRow.id == document_id))
