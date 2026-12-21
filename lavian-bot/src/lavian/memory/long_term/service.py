"""Long-term memory of one employee: reading, removal and the final check before storing.

Memory items are text derived from what a user wrote. They must never be read to decide a role
or a permission (ADR-006, ADR-010).
"""

from collections.abc import Sequence
from datetime import timedelta
from typing import Final, Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lavian.core.config import Settings
from lavian.core.injection import claims_privileged_role, is_instruction_like
from lavian.db.engine import session_scope
from lavian.i18n.types import Lang
from lavian.identity.types import clean_text
from lavian.memory.long_term.repository import MemoryRepository
from lavian.memory.long_term.sensitive import contains_sensitive
from lavian.memory.long_term.types import (
    ApplyResult,
    LocalizedText,
    MemoryItem,
    MemoryOp,
    SourceRef,
)

MAX_TEXT_CHARS: Final = 300


def _storable(content: LocalizedText) -> LocalizedText | None:
    """Return the text to store, or None if a language version is missing or blank."""
    # Cleaning also removes NUL and lone surrogates, which PostgreSQL rejects in jsonb.
    texts = {lang.value: clean_text(content.get(lang))[:MAX_TEXT_CHARS].rstrip() for lang in Lang}
    return LocalizedText.from_json(texts) if all(texts.values()) else None


def _forbidden(
    original: LocalizedText, stored: LocalizedText
) -> Literal["sensitive", "instruction"] | None:
    """Tell why the content must not be stored, judging every language version (AC-22)."""
    # Cutting can hide part of a card number, but also turn "director of X" into "director".
    texts = {version.get(lang) for version in (original, stored) for lang in Lang}
    if any(contains_sensitive(text) for text in texts):
        return "sensitive"
    if any(is_instruction_like(text) or claims_privileged_role(text) for text in texts):
        return "instruction"
    return None


class MemoryService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], settings: Settings) -> None:
        self._sessions = sessions
        self._max_items = settings.memory_max_items

    async def relevant_for(self, owner_id: int, query: str, limit: int) -> list[MemoryItem]:
        """Return the items to use when answering `query`; for now simply the newest ones."""
        items, _ = await self.list(owner_id, limit=limit)
        return items

    async def delete(self, owner_id: int, item_id: int) -> bool:
        """Delete one item; False if it does not exist or belongs to somebody else."""
        async with session_scope(self._sessions) as session:
            return await MemoryRepository(session).delete(owner_id, item_id)

    async def delete_all(self, owner_id: int) -> int:
        async with session_scope(self._sessions) as session:
            return await MemoryRepository(session).delete_all(owner_id)

    async def delete_by_source(self, owner_id: int, session_id: UUID, turn: int) -> int:
        """Forget a turn: delete every item it created or was merged into (AC-14)."""
        async with session_scope(self._sessions) as session:
            return await MemoryRepository(session).delete_by_source(owner_id, session_id, turn)

    async def apply_ops(
        self, owner_id: int, ops: Sequence[MemoryOp], source: SourceRef
    ) -> ApplyResult:
        """Check and store the operations extracted from one turn, in order, all or nothing.

        An invalid operation is dropped without affecting the others. The caller must hold the
        owner's `MemoryWriteLock`, which also keeps the item limit exact.
        """
        result = ApplyResult()
        async with session_scope(self._sessions) as session:
            repository = MemoryRepository(session)
            for op in ops:
                await self._apply(repository, owner_id, op, source, result)
        return result

    async def _apply(
        self,
        repository: MemoryRepository,
        owner_id: int,
        op: MemoryOp,
        source: SourceRef,
        result: ApplyResult,
    ) -> None:
        if op.op == "delete":
            # Unlike a request of the user, a late retry must not remove what a later turn wrote.
            if op.id is not None and await repository.delete(
                owner_id, op.id, unless_written_after=source.at
            ):
                result.deleted += 1
            return

        content = _storable(op.content) if op.content is not None else None
        if op.content is None or content is None:
            return
        match _forbidden(op.content, content):
            case "sensitive":
                result.dropped_sensitive += 1
                return
            case "instruction":
                result.dropped_instruction += 1
                return

        if op.op == "add":
            if await repository.count(owner_id) < self._max_items:
                await repository.add(owner_id, content, op.source_language, op.category, source)
                result.added += 1
        # The item may have been deleted or rewritten by a later turn since the model saw it:
        # never add it back.
        elif op.id is not None and await repository.update(
            owner_id, op.id, content, op.source_language, op.category, source
        ):
            result.updated += 1

    async def purge_blocked(self, older_than: timedelta) -> int:
        """Delete the items of employees blocked for longer than this; return how many."""
        async with session_scope(self._sessions) as session:
            return await MemoryRepository(session).purge_for_blocked(older_than)

    # Last, because in the rest of the class body `list` means this method.
    async def list(
        self, owner_id: int, *, offset: int = 0, limit: int = 10
    ) -> tuple[list[MemoryItem], int]:
        """Return one page, newest first, and the number of items on all pages."""
        async with self._sessions() as session:
            return await MemoryRepository(session).list(owner_id, offset, limit)
