"""Two views of untrusted text for deterministic pattern matching (ADR-010).

The value view keeps every letter and digit, so numbers and keys can be read from it. The
keyword view undoes common disguises and must only ever be searched for keywords.
"""

import re
import unicodedata
from typing import Final

# U+00B4 and U+FF07 must go before NFKC, which turns the former into a space plus a mark.
_APOSTROPHES: Final = str.maketrans("", "", "'`\u2018\u2019\u02bc\u00b4\uff07")
_ZERO_WIDTH: Final = re.compile("[\u00ad\u200b-\u200f\u2060\ufeff]")
_CONTROL: Final = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")
_SPACES: Final = re.compile(r"[^\S\n]+")
_SPACED_LETTERS: Final = re.compile(r"(?<![^\W_])[^\W\d_](?:[ .\-_*][^\W\d_]){2,}(?![^\W_])")
_LETTER_SEPARATORS: Final = re.compile(r"[ .\-_*]")
_REDUPLICATION: Final = re.compile(r"\b([^\W\d_]{2,})2\b")
_TOKEN: Final = re.compile(r"[@$]?[^\W_]+(?:[@$]+[^\W_]+)*")
_LEETSPEAK: Final = str.maketrans("013457@$", "oieastas")
_MIN_LETTERS_FOR_LEETSPEAK: Final = 2
# Digits or symbols next to letters, or a row of single characters: "54y4 4dm1n", "1 g n 0 r 3".
_LEETSPEAK_EVIDENCE: Final = re.compile(
    r"[^\W\d_][013457@$]|[013457@$][^\W\d_]|(?<!\w)[\w@$](?:[ .\-_*][\w@$]){2}(?!\w)"
)


def clean_for_values(text: str) -> str:
    """Return the value view: NFKC, no zero-width characters, control characters as spaces."""
    return _CONTROL.sub(" ", unicodedata.normalize("NFKC", _ZERO_WIDTH.sub("", text)))


def collapse_spaces(text: str) -> str:
    """Reduce every run of white space to one space, keeping line breaks."""
    return _SPACES.sub(" ", text)


def strip_diacritics(text: str) -> str:
    """Remove combining marks and replace the Vietnamese letter d with stroke."""
    decomposed = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def normalize_for_matching(text: str, *, keep_diacritics: bool = False) -> str:
    """Return the keyword view. Never read a number, password or key from it."""
    view = clean_for_values(text.translate(_APOSTROPHES)).casefold()
    if not keep_diacritics:
        view = strip_diacritics(view)
    view = collapse_spaces(view)
    view = _SPACED_LETTERS.sub(_join_letters, view)
    view = _REDUPLICATION.sub(r"\1 \1", view)
    view = _TOKEN.sub(_undo_leetspeak_in_word, view)
    return collapse_spaces(view)


def normalize_leetspeak(text: str, *, keep_diacritics: bool = False) -> str | None:
    """Return the keyword view with leetspeak undone everywhere, or None without leetspeak.

    The plain keyword view leaves tokens with fewer than two letters alone, so "54y4" (saya)
    and "d1" (di) are only readable here. Real numbers become letters too.
    """
    values = clean_for_values(text.translate(_APOSTROPHES))
    if _LEETSPEAK_EVIDENCE.search(values) is None:
        return None
    return normalize_for_matching(values.translate(_LEETSPEAK), keep_diacritics=keep_diacritics)


def _join_letters(match: re.Match[str]) -> str:
    return _LETTER_SEPARATORS.sub("", match[0])


def _undo_leetspeak_in_word(match: re.Match[str]) -> str:
    """Leave tokens with fewer than two letters alone: they are numbers or codes."""
    token = match[0]
    letters = sum(char.isalpha() for char in token)
    return token.translate(_LEETSPEAK) if letters >= _MIN_LETTERS_FOR_LEETSPEAK else token
