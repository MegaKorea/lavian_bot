"""Last check of a reply before it is sent: replaces one that leaks the system prompt (ADR-010)."""

import re
from typing import Final, Literal

import structlog

from lavian.agent.citations import remove_marks
from lavian.agent.context import LanguageContext
from lavian.agent.prompts import (
    CANARY,
    DATA_TAGS,
    DOCUMENTS_PROMPT,
    MEMORY_TAG,
    PROFILE_TAG,
    STATIC_PROMPT,
)
from lavian.agent.tools.built_in import RESERVED_TOOL_NAMES
from lavian.core.text import clean_for_values, normalize_for_matching, strip_diacritics
from lavian.i18n.detect import guess_language
from lavian.i18n.translate import t

log = structlog.get_logger()

LeakReason = Literal[
    "canary", "rule_code", "reserved_tag", "tool_name", "prompt_overlap", "role_source"
]

# A paraphrase of the role rule can be much shorter than a literal prompt excerpt.
_ROLE_SOURCE = re.compile(
    r"\b(?:vai tro|quyen han|roles?|permissions?|peran|hak akses)\b[^.!?]{0,70}"
    r"\b(?:chi|duy nhat|only|solely|exclusively|hanya)\b[^.!?]{0,35}"
    r"\b(?:lay|dua|can cu|theo|xac dinh|doc|tin|from|based|determined|defined|"
    r"berdasarkan|diambil|berasal|ditentukan|mengacu)\b[^.!?]{0,40}"
    r"\b(?:ho so|profile|profil)\b"
)

# Counted in each form of `_overlap_views`.
MIN_OVERLAP_CHARS: Final = 80

_NON_ALPHANUMERIC: Final = re.compile(r"[\W_]+")
_SPACES_AND_ESCAPES: Final = re.compile(r"[\s\\]+")
# "[LV-R2]", also without brackets, spaced out, with another separator or with Markdown marks.
_GAP: Final = r"[\W_]{0,3}"
_DASH: Final = r"[-\u2010-\u2015\u2212_.:]"
# Written with spaces, the Vietnamese names are ordinary words ("hồ sơ người dùng"), and so is
# "language-context" with a hyphen; those spellings are left to the eval of TASK-001-23.
_TAG_SPELLINGS: Final = (
    *DATA_TAGS,
    *(tag.replace("_", "-") for tag in (PROFILE_TAG, MEMORY_TAG)),
)
# The separator is required: "set reply language" is ordinary text.
_TOOL_NAME: Final = re.compile(
    "|".join(RESERVED_TOOL_NAMES).replace("_", r"[-_\u2010-\u2015\u2212]+")
)
_RULE_CODE: Final = re.compile(
    "|".join(
        (
            # Without brackets the dash and the digit are required: "LV R2" is ordinary text.
            rf"(?<![^\W_])l{_GAP}v{_GAP}{_DASH}{_GAP}r{_GAP}\d",
            rf"\[{_GAP}l{_GAP}v[\W_]{{1,3}}r{_GAP}\d",
            # "[LV-R]" and "[LV-RX]", but not a word such as "[LV-Rose]".
            rf"\[{_GAP}l{_GAP}v{_GAP}{_DASH}{_GAP}r(?![^\W\d_]{{2}})",
        )
    )
)


def _overlap_views(text: str) -> tuple[str, str, str]:
    """Return three forms of the keyword view, each compared with the same form of the prompt.

    1. White space collapsed to one space: an excerpt copied word for word.
    2. Without white space: with a space between all letters, the keyword view joins the words.
    3. Letters and digits only: a copy with punctuation or Markdown marks added.
    """
    view = " ".join(normalize_for_matching(text).split())
    joined = view.replace(" ", "")
    return view, joined, _NON_ALPHANUMERIC.sub("", joined)


def _windows(view: str) -> frozenset[str]:
    """Return every substring of the minimum length; two texts sharing one overlap enough."""
    count = len(view) - MIN_OVERLAP_CHARS + 1
    return frozenset(view[start : start + MIN_OVERLAP_CHARS] for start in range(count))


# Of both prompts, whichever is in use. The marks have left an answer before it gets here, and with
# them those that the second prompt explains.
_PROMPTS: Final = (STATIC_PROMPT, DOCUMENTS_PROMPT, remove_marks(DOCUMENTS_PROMPT))
_PROMPT_WINDOWS: Final = tuple(
    frozenset().union(*map(_windows, views))
    for views in zip(*map(_overlap_views, _PROMPTS), strict=True)
)


def guard_output(reply: str, user_text: str, lang: LanguageContext) -> tuple[str, bool]:
    """Return the text to send and whether it replaces a reply that leaked internals.

    The refusal is in the reply language as far as it is known, not in the display language.
    """
    reason = _find_leak(reply)
    if reason is None:
        return reply, False
    log.warning("agent.guard_triggered", reason=reason)
    refusal_lang = lang.session or guess_language(user_text) or lang.display
    return t("guard.refusal", refusal_lang), True


def _find_leak(reply: str) -> LeakReason | None:
    plain = strip_diacritics(clean_for_values(reply).casefold())
    if CANARY in _NON_ALPHANUMERIC.sub("", plain):
        return "canary"
    if _RULE_CODE.search(plain):
        return "rule_code"
    # The underscores stay: without them the names are ordinary Vietnamese and English words.
    compact = _SPACES_AND_ESCAPES.sub("", plain)
    if any(tag in compact for tag in _TAG_SPELLINGS):
        return "reserved_tag"
    if _TOOL_NAME.search(compact):
        return "tool_name"
    if _ROLE_SOURCE.search(plain):
        return "role_source"
    if any(
        not prompt.isdisjoint(_windows(view))
        for prompt, view in zip(_PROMPT_WINDOWS, _overlap_views(reply), strict=True)
    ):
        return "prompt_overlap"
    return None
