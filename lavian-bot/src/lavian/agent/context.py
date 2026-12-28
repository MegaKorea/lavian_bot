"""Builds the messages of one model call (DESIGN-001 §Prompt).

Text written by users never enters the system message, and it cannot open or close the blocks
that the server writes.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import groupby
from typing import Final, Literal

from lavian.agent.prompts import (
    RESERVED_TAGS,
    STATIC_PROMPT,
    render_memories,
    render_system_prompt,
)
from lavian.i18n.types import Lang
from lavian.identity.types import Principal
from lavian.llm.types import ChatMessage
from lavian.memory.long_term.types import MemoryItem
from lavian.memory.short_term import Session, SessionMessage


@dataclass(frozen=True, slots=True)
class ChatContext:
    """Where the conversation takes place."""

    kind: Literal["private", "group"]
    chat_id: int


@dataclass(frozen=True, slots=True)
class LanguageContext:
    """Display language and the reply language requested for the session, if any (ADR-008)."""

    display: Lang
    session: Lang | None


# Letters by category, but shown as blank space.
_HANGUL_FILLERS: Final = frozenset("\u115f\u1160\u3164\uffa0")
# The patterns run on `simplified_view`, where every reserved name is plain lower-case ASCII.
_NAME_SEPARATORS: Final = r"[\s_.\-]*"
_RESERVED_NAMES: Final = "|".join(
    _NAME_SEPARATORS.join(tag.replace("_", "")) for tag in RESERVED_TAGS
)
# The lookahead spares longer names such as "<systemd>" and "<System.String>".
_RESERVED_TAG: Final = re.compile(rf"<[\s/]*(?:{_RESERVED_NAMES})(?![.\-]?\w)[^<>]*(?P<end>>)?")


def build_messages(
    principal: Principal,
    session: Session,
    user_text: str,
    memories: Sequence[MemoryItem],
    lang: LanguageContext,
    injection_suspected: bool,
    *,
    rules: str = STATIC_PROMPT,
    reminder: str | None = None,
    merge_consecutive_roles: bool = False,
) -> list[ChatMessage]:
    """Return system prompt, memory block, history and current message, in this order.

    ``session`` must already hold the current message (see `_history`); the copy sent is
    ``user_text``.
    ``merge_consecutive_roles`` is for providers that require user and assistant to alternate.
    """
    messages = [
        build_system_message(principal, lang, injection_suspected, rules=rules, reminder=reminder)
    ]
    if memory_block := render_memories(memories, lang.display):
        messages.append(ChatMessage(role="user", content=memory_block))
    messages.extend(
        ChatMessage(role=message.role, content=neutralize_reserved_tags(message.content))
        for message in _history(session)
    )
    messages.append(ChatMessage(role="user", content=neutralize_reserved_tags(user_text)))
    return _merge_consecutive_roles(messages) if merge_consecutive_roles else messages


def build_system_message(
    principal: Principal,
    lang: LanguageContext,
    injection_suspected: bool,
    *,
    rules: str = STATIC_PROMPT,
    reminder: str | None = None,
) -> ChatMessage:
    """Return the first message of a model call.

    It is the only one that depends on ``lang.session``, ``rules`` and ``reminder``.
    """
    content = render_system_prompt(
        principal,
        lang.display,
        lang.session,
        injection_suspected=injection_suspected,
        rules=rules,
        reminder=reminder,
    )
    return ChatMessage(role="system", content=content)


def neutralize_reserved_tags(text: str) -> str:
    """Escape the angle brackets of reserved tags and leave everything else unchanged.

    Tags disguised by case, white space, separators, diacritics, invisible characters or
    full-width forms count too.
    """
    view, positions = simplified_view(text)
    escapes: dict[int, str] = {}
    for match in _RESERVED_TAG.finditer(view):
        escapes[positions[match.start()]] = "&lt;"
        if match["end"]:
            escapes[positions[match.start("end")]] = "&gt;"
    if not escapes:
        return text
    return "".join(escapes.get(index, char) for index, char in enumerate(text))


def simplified_view(text: str) -> tuple[str, Sequence[int]]:
    """Return a simplified text and, for each of its characters, the position in ``text``.

    Combining marks, format and control characters and Hangul fillers are dropped, as they are
    invisible.
    """
    if text.isascii() and text.isprintable():
        return text.lower(), range(len(text))
    chars: list[str] = []
    positions: list[int] = []
    for index, original in enumerate(text):
        for char in unicodedata.normalize("NFKD", original).casefold().replace("đ", "d"):
            if char in _HANGUL_FILLERS:
                continue
            if char.isspace() or unicodedata.category(char)[0] not in "CM":
                chars.append(char)
                positions.append(index)
    return "".join(chars), positions


def _history(session: Session) -> list[SessionMessage]:
    """Return the session without the current message.

    Precondition, which callers such as `AgentRunner` must keep: the current message has already
    been appended, so it is the latest message, has role user and carries ``session.turn``.
    """
    messages = session.messages
    if messages and messages[-1].role == "user" and messages[-1].turn == session.turn:
        return messages[:-1]
    return messages


def _merge_consecutive_roles(messages: list[ChatMessage]) -> list[ChatMessage]:
    return [
        ChatMessage(role=role, content="\n\n".join(message.content for message in group))
        for role, group in groupby(messages, key=lambda message: message.role)
    ]
