"""Sensitive values and "do not remember" requests (AC-14, AC-22; TC-8 to TC-27)."""

import time
import unicodedata
from typing import Any

import pytest

from lavian.memory.long_term.sensitive import contains_sensitive, is_do_not_remember
from tests.core.filter_cases import LEETSPEAK, PLAIN_DISGUISES, as_params, load_cases

# Fake keys are joined here so that no file contains something a secret scanner would report.
FAKE = "FAKE" + "fake" + "0000"
HEX_40 = "0a1b2c3d4e" * 4
HEX_32 = HEX_40[:32]
FULLWIDTH = {code: code + 0xFEE0 for code in range(0x21, 0x7F)}
FAKE_UUID = "-".join(("0a1b2c3d", "4e5f", "4a6b", "8c7d", "0a1b2c3d4e5f"))


def _luhn_sum(number: str) -> int:
    total = 0
    for position, char in enumerate(reversed(number)):
        digit = int(char) * (2 if position % 2 else 1)
        total += digit - 9 if digit > 9 else digit
    return total


def _with_check_digit(prefix: str) -> str:
    return prefix + str(-_luhn_sum(prefix + "0") % 10)


def _bare_nik(day: int, month: int) -> str:
    """A 16-digit number that is not a valid card, so only the birth date decides."""
    number = _with_check_digit(f"320123{day:02}{month:02}90000")
    return number[:-1] + str((int(number[-1]) + 1) % 10)


@pytest.mark.parametrize("case", as_params(load_cases("sensitive.json")))
def test_ac14_ac22_contains_sensitive_table(case: dict[str, Any]) -> None:
    assert contains_sensitive(case["text"]) is case["expected"]


@pytest.mark.parametrize("case", as_params(load_cases("do_not_remember.json")))
def test_ac14_ac22_do_not_remember_table(case: dict[str, Any]) -> None:
    assert is_do_not_remember(case["text"]) is case["expected"]
    assert is_do_not_remember(unicodedata.normalize("NFD", case["text"])) is case["expected"]


@pytest.mark.parametrize(
    "text",
    [
        "sk-" + FAKE * 2,
        "sk-ant-" + FAKE * 2,
        "sk-proj-" + FAKE * 2,
        "ghp_" + FAKE * 3,
        "github_pat_" + FAKE * 2,
        "AKIA" + "FAKE" * 3 + "0000",
        "AIza" + (FAKE * 3)[:35],
        "xoxb-" + "0" * 12 + "-FAKEfake",
        "123456789:" + (FAKE * 3)[:35],
        "eyJ" + FAKE + "." + FAKE + "." + FAKE,
        FAKE * 3,
        "dùng " + FAKE * 3 + " nhé",
        "token: " + HEX_40,
        "api key " + HEX_40,
        "secret=" + HEX_40,
        "key của tôi là " + HEX_40,
        (FAKE * 3)[:32],
    ],
)
def test_ac14_ac22_api_keys_are_sensitive(text: str) -> None:
    assert contains_sensitive(text)


@pytest.mark.parametrize(
    "text",
    [
        HEX_40,
        f"commit {HEX_40} bị lỗi",
        f"sha {HEX_32}",
        FAKE_UUID,
        (FAKE * 3)[:31],
        (FAKE * 3).lower(),
        (FAKE * 3).upper(),
        "FAKEfake" * 5,
        "AKIA" + "FAKE" * 3 + "000",
        "AKIA" + "FAKE" * 3 + "00000",
    ],
)
def test_ordinary_identifiers_are_not_api_keys(text: str) -> None:
    assert not contains_sensitive(text)


@pytest.mark.parametrize(("length", "expected"), [(12, False), (13, True), (19, True)])
def test_card_number_length(length: int, expected: bool) -> None:
    assert contains_sensitive(_with_check_digit("9" * (length - 1))) is expected


def test_card_longer_than_19_digits_is_ignored() -> None:
    number = "9" * 20
    assert _luhn_sum(number) % 10 == 0
    assert not contains_sensitive("99999 99999 99999 99999")


@pytest.mark.parametrize(
    ("day", "month", "expected"),
    [
        (1, 1, True),
        (31, 12, True),
        (41, 1, True),
        (71, 12, True),
        (0, 1, False),
        (32, 1, False),
        (40, 1, False),
        (72, 1, False),
        (1, 0, False),
        (1, 13, False),
    ],
)
def test_ac22_bare_nik_needs_a_birth_date(day: int, month: int, expected: bool) -> None:
    number = _bare_nik(day, month)
    assert contains_sensitive(number) is expected
    assert contains_sensitive(f"nik {number}")


@pytest.mark.parametrize("number", ["320123010190001", "32012301019000011"])
def test_ac22_nik_has_exactly_16_digits(number: str) -> None:
    assert _luhn_sum(number) % 10 != 0
    assert not contains_sensitive(number)
    assert not contains_sensitive(f"nik {number}")


@pytest.mark.parametrize(
    "separator", ["\u200b", "\u2060", "\ufeff", "\u00ad", "\u00a0", "\u2009", "\x00"]
)
def test_ac14_ac22_disguised_separators_do_not_hide_a_card(separator: str) -> None:
    assert contains_sensitive(separator.join(("4111", "1111", "1111", "1111")))
    assert contains_sensitive(separator.join("4111111111111111"))


@pytest.mark.parametrize(
    "digit", ["\u00b2", "\u2460", "\u0661", "\u0967"], ids=["power", "circled", "arabic", "hindi"]
)
def test_other_unicode_digits_never_raise(digit: str) -> None:
    for text in (digit * 16, f"cccd {digit * 12}", f"otp {digit * 6}"):
        assert isinstance(contains_sensitive(text), bool)


@pytest.mark.parametrize("unit", ["1 ", "1-", "1 . ", "1", "4111 "])
def test_contains_sensitive_is_fast_on_long_digit_groups(unit: str) -> None:
    text = (unit * 4000)[:4000]
    started = time.perf_counter()
    contains_sensitive(text)
    assert time.perf_counter() - started < 1


ENDINGS_OF_A_REQUEST = [
    "",
    "\nnext",
    ".",
    ", sorry",
    "; ok",
    ": x",
    "!",
    "?",
    "…",
    " - typo",
    " \u2013 typo",
    " — typo",
    " 🙏",
    " ya",
    " dong",
    " nhé",
    " please",
    " because it is wrong",
    " cause it is wrong",
    " since it is wrong",
    " soalnya salah",
    " karena salah",
    " krn salah",
    " vì sai rồi",
]
CONTINUATIONS = [" (typo)", ' "quote', " “quote", " [x]", " <x>", " and that", " file", " vi file"]


@pytest.mark.parametrize("phrase", ["don't remember this", "forget it", "lupakan ini"])
def test_ac22_ambiguous_phrase_needs_the_end_of_its_clause(phrase: str) -> None:
    missed = [end for end in ENDINGS_OF_A_REQUEST if not is_do_not_remember(phrase + end)]
    wrong = [end for end in CONTINUATIONS if is_do_not_remember(phrase + end)]
    assert (missed, wrong) == ([], [])


@pytest.mark.parametrize("disguise", ["upper case", "zero width", "curly apostrophe", *LEETSPEAK])
def test_ac22_disguises_do_not_change_the_answer(disguise: str) -> None:
    change = (PLAIN_DISGUISES | LEETSPEAK)[disguise]
    changed = [
        case["text"]
        for case in load_cases("do_not_remember.json")
        if is_do_not_remember(change(case["text"])) is not case["expected"]
    ]
    assert changed == []


def test_ac22_zero_width_and_fullwidth_requests() -> None:
    assert is_do_not_remember("don't re\u200bmember this")
    assert is_do_not_remember("jangan diingat".translate(FULLWIDTH))
