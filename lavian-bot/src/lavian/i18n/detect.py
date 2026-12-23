"""A light heuristic for the language of a text (ADR-008).

It must not choose the language of the model's replies: the model does that itself.
"""

import re
import unicodedata
from typing import Final

from lavian.core.text import clean_for_values
from lavian.i18n.types import Lang


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


FUNCTION_WORDS: Final[dict[Lang, frozenset[str]]] = {
    Lang.VI: _words(
        "là của và không được cho với anh chị tôi này có những để các một trong bạn mình cần thể "
        "nếu thì ạ nhé ko dc đc"
    ),
    Lang.EN: _words(
        "the is are you what how please of and to in for with your can this that it not have will "
        "pls plz idk btw i im my a do but on we be has"
    ),
    Lang.ID: _words(
        "yang dan untuk adalah anda dengan tidak ini itu dari ke akan atau bisa dapat saya pada "
        "karena jika di apa tolong yg gk gak nggak tdk sy aja udah blm gimana dgn krn bgt kamu "
        "jelasin gue serta atas berarti oleh sebagai"
    ),
}

_LETTERS: Final = re.compile(r"[^\W\d_]+")


def guess_language(text: str) -> Lang | None:
    """Guess the main language from the share of function words, or None when unclear.

    Vietnamese marks alone do not decide, because English and Indonesian sentences may contain
    Vietnamese names. The thresholds are compared as integers to stay exact at the limits.
    """
    tokens = _LETTERS.findall(clean_for_values(text).casefold())
    total = len(tokens)
    if not total:
        return None
    hits = {lang: sum(token in words for token in tokens) for lang, words in FUNCTION_WORDS.items()}
    marked = sum(_has_vietnamese_mark(token) for token in tokens)
    # At least half of the tokens are marked and the other languages score under 0.15.
    if 2 * marked >= total and all(100 * hits[lang] < 15 * total for lang in (Lang.EN, Lang.ID)):
        return Lang.VI
    second, best = sorted(hits, key=hits.__getitem__)[-2:]
    # The best score must be at least 0.1 and at least 1.5 times the second one.
    if 10 * hits[best] < total or 2 * hits[best] < 3 * hits[second]:
        return None
    return best


def _has_vietnamese_mark(token: str) -> bool:
    if token.isascii():
        return False
    return "đ" in token or any(map(unicodedata.combining, unicodedata.normalize("NFD", token)))
