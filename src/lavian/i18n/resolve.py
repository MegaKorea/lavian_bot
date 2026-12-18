from typing import Literal

from lavian.i18n.types import DEFAULT_LANG, Lang


def normalize_language_code(code: str | None) -> Lang | None:
    prefix = (code or "").strip().casefold().replace("_", "-").partition("-")[0]
    if prefix == "in":
        return Lang.ID
    return Lang(prefix) if prefix in Lang else None


def resolve_display_language(
    preferred: Lang | None, update_code: str | None, stored_code: str | None
) -> tuple[Lang, Literal["preferred", "telegram", "stored", "default"]]:
    if preferred:
        return preferred, "preferred"
    if update_code is not None:
        if lang := normalize_language_code(update_code):
            return lang, "telegram"
    elif lang := normalize_language_code(stored_code):
        return lang, "stored"
    return DEFAULT_LANG, "default"
