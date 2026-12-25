"""How documents with the same name are told apart (REQ-002 AC-14, AC-15).

tests/db/test_document_access.py covers which documents an employee may read.
"""

from datetime import date, datetime
from itertools import permutations
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from lavian.knowledge.access import DocumentAccess, document_labels
from lavian.knowledge.types import DocumentLabel, VisibleDocument

VIETNAM = ZoneInfo("Asia/Ho_Chi_Minh")
UTC = ZoneInfo("UTC")
TITLE = "Quy định nghỉ phép"


def _document(document_id: int, uploaded_at: str, title: str = TITLE) -> VisibleDocument:
    return VisibleDocument(document_id, title, datetime.fromisoformat(uploaded_at))


def test_unique_name_needs_no_date() -> None:
    documents = [
        _document(1, "2026-12-23T09:00+07:00"),
        _document(2, "2026-12-23T09:00+07:00", "Bảng giá"),
    ]
    day = date(2026, 12, 23)
    assert document_labels(documents, VIETNAM) == {
        1: DocumentLabel(TITLE, day, show_date=False, number=None),
        2: DocumentLabel("Bảng giá", day, show_date=False, number=None),
    }
    assert document_labels([], VIETNAM) == {}


def test_same_name_on_different_days_shows_the_date() -> None:
    documents = [
        _document(1, "2026-12-22T09:00+07:00"),
        _document(2, "2026-12-23T09:00+07:00", TITLE.upper()),
    ]
    assert document_labels(documents, VIETNAM) == {
        1: DocumentLabel(TITLE, date(2026, 12, 22), show_date=True, number=None),
        2: DocumentLabel(TITLE.upper(), date(2026, 12, 23), show_date=True, number=None),
    }


def test_same_name_on_the_same_day_is_numbered_by_upload_time_and_id() -> None:
    documents = [
        _document(9, "2026-12-23T08:00+07:00"),
        _document(3, "2026-12-23T09:00+07:00", TITLE.lower()),
        _document(4, "2026-12-23T09:00+07:00"),
        _document(1, "2026-12-22T09:00+07:00"),
    ]
    for order in permutations(documents):
        labels = document_labels(order, VIETNAM)
        assert {key: label.number for key, label in labels.items()} == {9: 1, 3: 2, 4: 3, 1: None}
        assert all(label.show_date for label in labels.values())


AROUND_MIDNIGHT_IN_VIETNAM = ("2026-12-22T16:59Z", "2026-12-22T17:01Z")
AROUND_MIDNIGHT_IN_UTC = ("2026-12-22T23:59Z", "2026-12-23T00:01Z")


@pytest.mark.parametrize(
    ("times", "timezone", "expected"),
    [
        (AROUND_MIDNIGHT_IN_VIETNAM, VIETNAM, [(22, None), (23, None)]),
        (AROUND_MIDNIGHT_IN_VIETNAM, UTC, [(22, 1), (22, 2)]),
        (AROUND_MIDNIGHT_IN_UTC, VIETNAM, [(23, 1), (23, 2)]),
        (AROUND_MIDNIGHT_IN_UTC, UTC, [(22, None), (23, None)]),
    ],
)
def test_same_day_follows_the_given_time_zone(
    times: tuple[str, str], timezone: ZoneInfo, expected: list[tuple[int, int | None]]
) -> None:
    labels = document_labels([_document(1, times[0]), _document(2, times[1])], timezone)
    assert [(labels[key].uploaded_on.day, labels[key].number) for key in (1, 2)] == expected


def test_replacing_one_document_does_not_rename_the_other() -> None:
    first = _document(1, "2026-12-01T09:00+07:00")
    second = _document(2, "2026-12-02T09:00+07:00")
    replacement = _document(3, "2026-12-03T09:00+07:00")
    before = document_labels([first, second], VIETNAM)
    after = document_labels([second, replacement], VIETNAM)
    assert after[2] == before[2]
    assert after[3] == DocumentLabel(TITLE, date(2026, 12, 3), show_date=True, number=None)


async def test_readable_without_ids_needs_no_query() -> None:
    sessions = Mock()
    assert await DocumentAccess(sessions).readable(1, []) == frozenset()
    sessions.assert_not_called()
