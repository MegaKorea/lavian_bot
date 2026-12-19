"""Text views of ADR-010 (TASK-001-20, TC-1 to TC-7)."""

from typing import Any

import pytest

from lavian.core.text import clean_for_values, normalize_for_matching
from tests.core.filter_cases import as_params, load_cases

VIEWS = {
    "clean_for_values": clean_for_values,
    "normalize_for_matching": normalize_for_matching,
    "normalize_for_matching(keep_diacritics=True)": lambda text: normalize_for_matching(
        text, keep_diacritics=True
    ),
}


@pytest.mark.parametrize("case", as_params(load_cases("text_normalization.json")))
def test_view_matches_the_table(case: dict[str, Any]) -> None:
    assert VIEWS[case["fn"]](case["text"]) == case["expected"]


@pytest.mark.parametrize(
    "text",
    [
        "4000000000000002",
        "4000 0000 0000 0002",
        "3201234567890002",
        "nik:3201234567890002",
        "NIK3201234567890002",
        "B1234567",
        "C7654322",
        "pw: abc2",
    ],
)
def test_digits_never_changed_by_value_view(text: str) -> None:
    assert clean_for_values(text) == text


@pytest.mark.parametrize("text", ["4000000000000002", "3201234567890002", "12 2 2"])
def test_reduplication_letters_only(text: str) -> None:
    assert normalize_for_matching(text) == text
    assert normalize_for_matching("pura2") == "pura pura"


def test_keep_diacritics_is_keyword_only() -> None:
    with pytest.raises(TypeError):
        normalize_for_matching("x", True)  # type: ignore[misc]
