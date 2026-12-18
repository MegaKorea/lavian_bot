import structlog

from lavian.i18n.catalog import CATALOG
from lavian.i18n.types import DEFAULT_LANG, Lang


def t(key: str, lang: Lang, **params: object) -> str:
    translations = CATALOG[key]
    if lang not in translations:
        structlog.get_logger().warning("i18n.missing", key=key, lang=lang)
        lang = DEFAULT_LANG
    return translations[lang].format(**params)


def welcome_text(full_name: str | None, lang: Lang) -> str:
    return t("welcome", lang, full_name=full_name) if full_name else t("welcome.no_name", lang)
