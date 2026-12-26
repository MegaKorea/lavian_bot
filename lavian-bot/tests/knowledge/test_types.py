"""Names of uploaded files, and what `repr` may show of a document (REQ-002 AC-20)."""

from datetime import UTC, datetime

import pytest

from lavian.db.models import Document as DocumentRow
from lavian.identity.types import Role
from lavian.knowledge.types import (
    TITLE_LIMIT,
    UNNAMED_TITLE,
    Document,
    DocumentFormat,
    DocumentLabel,
    DocumentScope,
    DocumentStatus,
    NewDocument,
    Passage,
    Place,
    PlaceKind,
    Scope,
    VisibleDocument,
    title_from_file_name,
)

SECRET = "Bảng lương ban giám đốc"
UPLOADED_AT = datetime(2026, 12, 23, tzinfo=UTC)


@pytest.mark.parametrize(
    "value",
    [
        Document(
            id=1,
            title=SECRET,
            file_format=DocumentFormat.PDF,
            scope=Scope(DocumentScope.ROLES, roles=(Role.DIRECTOR,)),
            status=DocumentStatus.READY,
            failure=None,
            can_retry=False,
            replaces_id=None,
            replacement_pending=False,
            uploaded_at=UPLOADED_AT,
        ),
        VisibleDocument(1, SECRET, UPLOADED_AT),
        Passage(
            passage_id=1,
            document_id=1,
            label=DocumentLabel(SECRET, UPLOADED_AT.date(), show_date=False, number=None),
            file_format=DocumentFormat.DOCX,
            place=Place(PlaceKind.QUOTE, SECRET),
            content=SECRET,
        ),
    ],
    ids=lambda value: type(value).__name__,
)
def test_ac20_names_and_contents_are_not_in_repr(value: object) -> None:
    assert "id=1" in repr(value)
    assert SECRET not in repr(value)


def test_ac20_name_and_file_of_an_upload_are_not_in_repr() -> None:
    new = NewDocument(SECRET, DocumentFormat.PDF, Scope(DocumentScope.COMPANY), "file-id")
    assert SECRET not in repr(new)
    assert "file-id" not in repr(new)


@pytest.mark.parametrize(
    ("file_name", "title"),
    [
        ("Quy định nghỉ phép 2027.pdf", "Quy định nghỉ phép 2027"),
        ("BÁO GIÁ.XLSX", "BÁO GIÁ"),
        ("Bảng giá v1.2.docx", "Bảng giá v1.2"),
        ("Bảng giá v1.2", "Bảng giá v1.2"),
        ("pdf", "pdf"),
        ("  Bảng \n\t giá\x00 \u202e.txt\u200b", "Bảng giá"),
        ("Nghi\u0309 phe\u0301p.md", "Nghỉ phép"),
    ],
)
def test_title_is_the_cleaned_file_name_without_extension(file_name: str, title: str) -> None:
    assert title_from_file_name(file_name) == title


@pytest.mark.parametrize("file_name", ["", ".pdf", " \u200b.docx", "___.md", "\x00\ud800.txt"])
def test_file_name_without_letters_or_digits_gets_a_name(file_name: str) -> None:
    assert title_from_file_name(file_name) == UNNAMED_TITLE


def test_long_title_is_cut_to_the_size_of_its_column() -> None:
    assert DocumentRow.__table__.c.title.type.length == TITLE_LIMIT
    assert title_from_file_name("ế" * 300 + ".pdf") == "ế" * TITLE_LIMIT
    assert title_from_file_name("a" * (TITLE_LIMIT - 1) + " b.pdf") == "a" * (TITLE_LIMIT - 1)
