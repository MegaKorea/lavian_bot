"""Choice of the display language (AC-20)."""

from typing import Literal

from lavian.i18n.types import DEFAULT_LANG, Lang

# Android and older Java clients still send the withdrawn ISO 639 code for Indonesian.
_LEGACY_INDONESIAN = "in"


def normalize_language_code(code: str | None) -> Lang | None:
    """Return the supported language of an IETF tag such as ``en-US``, or None."""
    prefix = (code or "").strip().casefold().replace("_", "-").partition("-")[0]
    if prefix == _LEGACY_INDONESIAN:
        return Lang.ID
    return Lang(prefix) if prefix in Lang else None


def resolve_display_language(
    preferred: Lang | None, update_code: str | None, stored_code: str | None
) -> tuple[Lang, Literal["preferred", "telegram", "stored", "default"]]:
    """Return the display language and where it came from.

    The stored code only counts when Telegram sent no code (missing or blank). A code outside
    the supported languages means Vietnamese, not the older stored code.
    """
    if preferred:
        return preferred, "preferred"
    if update_code and update_code.strip():
        if lang := normalize_language_code(update_code):
            return lang, "telegram"
    elif lang := normalize_language_code(stored_code):
        return lang, "stored"
    return DEFAULT_LANG, "default"
