"""Types of long-term memory. Texts are left out of `repr` so that they cannot reach a log."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, assert_never
from uuid import UUID

from lavian.db.models import MemoryCategory as MemoryCategory
from lavian.i18n.types import Lang


@dataclass(frozen=True)
class LocalizedText:
    """One sentence in every supported language (ADR-009)."""

    vi: str = field(repr=False)
    en: str = field(repr=False)
    id_: str = field(repr=False)

    def get(self, lang: Lang) -> str:
        match lang:
            case Lang.VI:
                return self.vi
            case Lang.EN:
                return self.en
            case Lang.ID:
                return self.id_
            case _:
                assert_never(lang)

    @classmethod
    def from_json(cls, data: Mapping[str, str]) -> "LocalizedText":
        """Read `{"vi": ..., "en": ..., "id": ...}`.

        A missing version becomes empty, which `MemoryService.apply_ops` refuses to store.
        """
        return cls(vi=data.get(Lang.VI, ""), en=data.get(Lang.EN, ""), id_=data.get(Lang.ID, ""))

    def to_json(self) -> dict[str, str]:
        return {lang.value: self.get(lang) for lang in Lang}


@dataclass(frozen=True)
class SourceRef:
    """A conversation turn. `at` is when the turn happened, not when it was processed."""

    session_id: UUID
    turn: int
    at: datetime


@dataclass(frozen=True)
class MemoryItem:
    id: int
    content: LocalizedText
    # Language the user spoke; None means none of the supported ones.
    source_language: Lang | None
    category: MemoryCategory
    # The latest turn that contributed to the content.
    source: SourceRef
    updated_at: datetime


@dataclass(frozen=True, kw_only=True)
class MemoryOp:
    """A change proposed by the extraction model: untrusted until `apply_ops` has checked it."""

    op: Literal["add", "update", "delete"]
    id: int | None = None
    content: LocalizedText | None = None
    source_language: Lang | None = None
    category: MemoryCategory


@dataclass
class ApplyResult:
    """Number of operations by outcome. Operations dropped for other reasons are not counted."""

    added: int = 0
    updated: int = 0
    deleted: int = 0
    dropped_sensitive: int = 0
    dropped_instruction: int = 0
