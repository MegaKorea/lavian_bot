"""Builders of the objects a prompt is made from, and of a model's answer."""

import json
from datetime import UTC, datetime
from uuid import UUID

from lavian.agent.context import LanguageContext, build_messages
from lavian.agent.tools.forget_recent import FORGET_RECENT_MESSAGE
from lavian.agent.tools.reply_language import SET_REPLY_LANGUAGE
from lavian.i18n.types import Lang
from lavian.identity.types import EmployeeStatus, Principal, Role
from lavian.llm.types import ChatMessage, LLMResult, ToolCall
from lavian.memory.long_term.types import LocalizedText, MemoryCategory, MemoryItem, SourceRef
from lavian.memory.short_term import Session, SessionMessage

NOW = datetime(2026, 1, 1, tzinfo=UTC)
TELEGRAM_ID = 987654321
PRINCIPAL = Principal(
    employee_id=7,
    telegram_user_id=TELEGRAM_ID,
    full_name="Nguyễn Văn An",
    department="Kinh doanh",
    role=Role.MANAGER,
    status=EmployeeStatus.ACTIVE,
)


def memory(vi="", en="", id_="", *, source=Lang.VI) -> MemoryItem:
    return MemoryItem(
        id=1,
        content=LocalizedText(vi=vi, en=en, id_=id_),
        source_language=source,
        category=MemoryCategory.WORK,
        source=SourceRef(session_id=UUID(int=1), turn=1, at=NOW),
        updated_at=NOW,
    )


def session_of(*messages: tuple[str, str, int]) -> Session:
    """Build a session from (role, content, turn)."""
    return Session(
        turn=messages[-1][2] if messages else 0,
        messages=[
            SessionMessage(role=role, content=content, ts=NOW, turn=turn)
            for role, content, turn in messages
        ],
    )


def build(
    user_text="xin chào",
    *,
    principal=PRINCIPAL,
    session=None,
    memories=(),
    display=Lang.VI,
    session_language=None,
    injection_suspected=False,
    **options,
) -> list[ChatMessage]:
    return build_messages(
        principal,
        session or session_of(("user", user_text, 1)),
        user_text,
        memories,
        LanguageContext(display, session_language),
        injection_suspected,
        **options,
    )


def block(text: str, tag: str) -> str:
    """Return the content of the last block with this tag; the rules mention the names earlier."""
    return text.rpartition(f"<{tag}>\n")[2].partition(f"\n</{tag}>")[0]


def chooses(language: str) -> LLMResult:
    """Return the answer of a model that asks to keep a reply language."""
    arguments = json.dumps({"language": language})
    return LLMResult(text="", tool_calls=(ToolCall("1", SET_REPLY_LANGUAGE, arguments),))


def forgets(text="", arguments="{}") -> LLMResult:
    """Return the answer of a model that recognised a request to forget."""
    return LLMResult(text=text, tool_calls=(ToolCall("1", FORGET_RECENT_MESSAGE, arguments),))
