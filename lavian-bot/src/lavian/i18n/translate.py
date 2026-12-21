"""Lookup of fixed messages."""

import structlog

from lavian.i18n.catalog import CATALOG
from lavian.i18n.types import DEFAULT_LANG, Lang

log = structlog.get_logger()


def t(key: str, lang: Lang, **params: object) -> str:
    """Return the message in ``lang``, or in Vietnamese when that translation is missing.

    An empty translation counts as missing. An unknown key, a key without Vietnamese text and
    a missing parameter are programming errors and raise ``KeyError``.
    """
    translations = CATALOG[key]
    text = translations.get(lang)
    if not text:
        log.warning("i18n.missing", key=key, lang=lang)
        text = translations.get(DEFAULT_LANG)
        if not text:
            raise KeyError(key)
    return text.format(**params)


def welcome_text(full_name: str | None, lang: Lang) -> str:
    """Return the greeting. This is the only place that decides how to greet without a name."""
    return t("welcome", lang, full_name=full_name) if full_name else t("welcome.no_name", lang)
