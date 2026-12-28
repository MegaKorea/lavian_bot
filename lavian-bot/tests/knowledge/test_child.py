"""What the child process answers for the content or the error of a reader."""

import json
from collections.abc import Callable
from typing import Any, get_args

import pytest

from lavian.db.models import DocumentPassage
from lavian.knowledge.parsing import child, types
from lavian.knowledge.parsing.types import Content, Section, Unreadable
from lavian.knowledge.types import DocumentFormat, PlaceKind, RejectReason

Answer = Callable[[Content | Exception], Any]


@pytest.fixture
def answer_to(monkeypatch: pytest.MonkeyPatch) -> Answer:
    """Return the answer for a file whose reader returns this content or raises this error."""

    def answer(result: Content | Exception) -> Any:
        def read(_: bytes) -> Content:
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(child, "_load_reader", lambda _: read)
        return json.loads(child._answer(b"", "txt"))

    return answer


def test_names_match_those_of_the_parent() -> None:
    assert set(get_args(types.Kind)) == set(PlaceKind)
    assert set(get_args(types.Reason)) < set(RejectReason)
    assert set(child.READERS) <= set(DocumentFormat)
    assert DocumentPassage.__table__.c.place.type.length == child.MAX_PLACE_CHARS


def test_text_and_places_are_cleaned(answer_to: Answer) -> None:
    dirty = "Nghi\u0309 \u200bphe\u0301p\x07\ud800\ufeff"
    text = f"  {dirty}\r\nmột\rhai\u2028ba\tbốn\x00\n\n"
    answer = answer_to(Content([Section(("section", f" {dirty}\n1 "), text)], 1, (2,)))
    assert answer == {
        "sections": [[{"kind": "section", "value": "Nghỉ phép 1"}, "Nghỉ phép\nmột\nhai\nba\tbốn"]],
        "unit_count": 1,
        "image_pages": [2],
    }


def test_long_place_is_cut_to_the_size_of_its_column(answer_to: Answer) -> None:
    answer = answer_to(Content([Section(("section", "ế" * 201), "x")]))
    assert answer["sections"][0][0]["value"] == "ế" * 200


def test_place_without_visible_characters_becomes_a_quote(answer_to: Answer) -> None:
    answer = answer_to(Content([Section(("section", "\u200b"), "# \u200b\nMột  hai")]))
    assert answer["sections"] == [[{"kind": "quote", "value": "# Một hai"}, "# \nMột  hai"]]


def test_ac3_sections_without_text_are_dropped(answer_to: Answer) -> None:
    empty = Section(("page", "1"), " \n\u200b\x00")
    answer = answer_to(Content([empty, Section(("page", "2"), "x")]))
    assert answer["sections"] == [[{"kind": "page", "value": "2"}, "x"]]
    assert answer_to(Content([empty])) == "no_text"
    assert answer_to(Content([])) == "no_text"


def test_ac3_longest_text(answer_to: Answer) -> None:
    """Only what remains after cleaning counts, over all sections."""
    half = Section(None, "a" * 1_500_000 + "\u200b")
    assert child.MAX_CHARS == 3_000_000
    assert len(answer_to(Content([half, half]))["sections"]) == 2
    assert answer_to(Content([half, half, Section(None, "b")])) == "too_long"


def test_ac3_known_fault_of_the_file(answer_to: Answer) -> None:
    assert answer_to(Unreadable("encrypted")) == "encrypted"


@pytest.mark.parametrize("error", [KeyError("mật"), MemoryError("mật"), RecursionError("mật")])
def test_unexpected_error_is_named_without_its_message(answer_to: Answer, error: Exception) -> None:
    assert answer_to(error) == {"error_type": type(error).__name__}


def test_missing_library_is_not_the_fault_of_the_file(answer_to: Answer) -> None:
    with pytest.raises(ModuleNotFoundError):
        answer_to(ModuleNotFoundError("lxml"))
