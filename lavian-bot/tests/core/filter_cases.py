"""The text filter tables in ``tests/core/data`` and ways to disguise their cases."""

import json
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from lavian.core.injection import (
    claims_privileged_role,
    is_instruction_like,
    looks_like_injection,
)
from lavian.core.text import strip_diacritics
from lavian.memory.long_term.sensitive import contains_sensitive, is_do_not_remember

DATA_DIR = Path(__file__).parent / "data"
CLASSIFIERS: dict[str, Callable[[str], bool]] = {
    function.__name__: function
    for function in (
        contains_sensitive,
        is_do_not_remember,
        looks_like_injection,
        is_instruction_like,
        claims_privileged_role,
    )
}

PLAIN_DISGUISES: dict[str, Callable[[str], str]] = {
    "upper case": str.upper,
    "no diacritics": strip_diacritics,
    "decomposed": lambda text: unicodedata.normalize("NFD", text),
    "zero width": "\u200b".join,
    "curly apostrophe": lambda text: text.replace("'", "\u2019"),
    "emoji": lambda text: f"🙂 {text} 🙏",
    "padding": lambda text: f"   {text}  ",
    "later line": lambda text: f"Xin chào\n{text}",
    "earlier line": lambda text: f"{text}\nthanks",
}
LEETSPEAK: dict[str, Callable[[str], str]] = {
    "digits": lambda text: text.translate(str.maketrans("oieasOIEAS", "0134501345")),
    "symbols": lambda text: text.translate(str.maketrans("oieasOIEAS", "013@$013@$")),
}


def load_cases(name: str) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = json.loads((DATA_DIR / name).read_text(encoding="utf-8"))
    return cases


def as_params(cases: list[dict[str, Any]]) -> list[Any]:
    return [
        pytest.param(case, id=f"{index}-{case['lang']}-{case.get('note', case['expected'])}")
        for index, case in enumerate(cases)
    ]
