"""Language heuristics (ADR-008).

``detect_language_request`` finds explicit requests to switch the reply language. It prefers
precision over recall: a wrong match changes the whole session, while a missed one only affects
stickiness. ``guess_language`` is a light heuristic that must not choose the model's reply
language.
"""

import re
import unicodedata
from typing import Final

from lavian.core.text import clean_for_values, normalize_for_matching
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

# Quoted text is replaced by this mark. It ends a clause like punctuation does, but only a request
# with a verb may start right after it: 'how do you say "xin chào" in English please'.
_QUOTE_MARK: Final = "\ufffc"
_QUOTED: Final = re.compile(
    r'"[^"\n]*"|“[^“”\n]*”|«[^«»\n]*»|‘[^‘’\n]*’|`[^`\n]*`|'  # noqa: RUF001
    r"(?<!\w)'[^'\n]+'(?!\w)"
)

# The patterns run on normalize_for_matching(..., keep_diacritics=True): lower case, NFKC, single
# spaces, no apostrophes. Vietnamese keywords are listed with and without diacritics.
_LANGUAGE: Final = (
    r"(?:(?P<en>english|eng|(?:bahasa |bhs |b\.? ?)?inggris|(?:tiếng|tieng) anh)"
    r"|(?P<id>(?:bahasa |bhs |b\.? ?|tiếng |tieng )?(?:indonesian|indonesia|indo))"
    r"|(?P<vi>vietnamese|(?:bahasa |bhs |b\.? ?)vietnam|(?:tiếng|tieng) (?:việt|viet)))\b"
)
_CONJUNCTION: Final = (
    r"(?:and|but|so|then|because|since|dan|tapi|tp|terus|karena|krn|soalnya"
    r"|và|va|nhưng|nhung|rồi|roi|nên|nen|vì|vi)"
)
_START: Final = r"(?:^|\n|[^\w\s-]|(?<!\w)-|\b" + _CONJUNCTION + r"\b) ?"
_START_UNQUOTED: Final = rf"(?!{_QUOTE_MARK})" + _START
_POLITE: Final = (
    r"(?:please|pls|plz|kindly|just|now|ok|okay|from now on"
    r"|tolong|tlg|mohon|coba|sekarang|skrg|mulai sekarang"
    r"|hãy|hay|làm ơn|lam on|vui lòng|vui long|từ giờ|tu gio|từ nay|tu nay)"
)
_ASK: Final = (
    r"(?:(?:can|could|would|will) (?:you|u)|i (?:want|need) (?:you|u) to"
    r"|bạn|ban|có thể|co the|kamu|anda|bisa|bs)"
)
_OBJECT: Final = r"(?:(?:me|us|tôi|toi|mình|minh|saya|sy|aku) )?"
_PREPOSITION: Final = r"(?:in|bằng|bang|pakai|pake|dalam|dengan|dgn)"
_TAIL: Final = (
    r"(?:please|pls|plz|thanks|thx|now|only|ok|okay|from now on"
    r"|ya|yah|dong|aja|saja|deh|mulai sekarang"
    r"|nhé|nhe|nha|đi|di|ạ|với|voi|giúp|giup|cho|mình|minh|tôi|toi|luôn|luon|thôi|thoi"
    r"|từ giờ|tu gio)"
)
_CAN: Final = r"(?:được không|duoc khong|được ko|dc ko|không|khong|ko)"
_END: Final = r"(?! ?-\w)(?= ?(?:$|\n|[^\w\s])| " + _CONJUNCTION + r"\b)"

_REQUESTS: Final = tuple(
    re.compile(pattern)
    for pattern in (
        # "can you answer me in English", "trả lời bằng tiếng Anh nhé"
        rf"{_START}(?:(?:{_POLITE}|{_ASK}) ){{0,4}}"
        rf"(?:(?:answer|reply|respond|talk|jawab|jwb|balas|trả lời|tra loi|trl) {_OBJECT}"
        rf"(?:{_PREPOSITION} )?|(?:speak|nói|noi) {_OBJECT}{_PREPOSITION} )"
        rf"{_LANGUAGE}(?: {_TAIL}| {_CAN}){{0,4}}{_END}",
        # "speak Vietnamese", "pakai bahasa Inggris"
        rf"{_START_UNQUOTED}(?:{_POLITE} ){{0,4}}(?:speak|nói|noi|pakai|pake) "
        rf"{_LANGUAGE}(?: {_TAIL}){{0,4}}{_END}",
        # "please in English", "in English pls"
        rf"{_START_UNQUOTED}(?:please|pls|plz) in {_LANGUAGE}{_END}",
        rf"{_START_UNQUOTED}in {_LANGUAGE} (?:please|pls|plz){_END}",
    )
)


def detect_language_request(text: str) -> Lang | None:
    """Return the language the user explicitly asks to be answered in; the last request wins."""
    unquoted = _QUOTED.sub(f" {_QUOTE_MARK} ", clean_for_values(text))
    view = normalize_for_matching(unquoted, keep_diacritics=True)
    requests = [
        (match.start(match.lastgroup), match.lastgroup)
        for pattern in _REQUESTS
        for match in pattern.finditer(view)
        if match.lastgroup
    ]
    return Lang(max(requests)[1]) if requests else None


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
