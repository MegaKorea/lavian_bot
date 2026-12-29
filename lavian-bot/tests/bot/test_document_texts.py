"""What an administrator reads after a document was processed (REQ-002 AC-2, AC-3 and AC-22)."""

import pytest
from telegram.constants import MessageLimit

from lavian.bot.document_texts import report_text, scope_text
from lavian.i18n.types import Lang
from lavian.identity.types import Role
from lavian.knowledge.ingestion import IngestOutcome
from lavian.knowledge.types import (
    TITLE_LIMIT,
    DocumentFormat,
    DocumentScope,
    RejectReason,
    Scope,
)

DEPARTMENTS = {4: "Kho", 3: "Phòng Kinh doanh", 5: "Kỹ thuật"}
TITLE = "Quy định nghỉ phép 2027"


def report(lang=Lang.VI, **values) -> str:
    defaults = {
        "document_id": 1,
        "responsible_id": 2,
        "title": TITLE,
        "file_format": DocumentFormat.PDF,
        "scope": Scope(DocumentScope.COMPANY),
        "failure": None,
        "can_retry": values.get("failure") == RejectReason.SYSTEM,
        "replaced_document_id": None,
    }
    return report_text(IngestOutcome(**defaults | values), DEPARTMENTS, lang)


@pytest.mark.parametrize(
    ("scope", "lang", "expected"),
    [
        (Scope(DocumentScope.COMPANY), Lang.VI, "Toàn công ty"),
        (Scope(DocumentScope.COMPANY), Lang.EN, "Whole company"),
        (Scope(DocumentScope.COMPANY), Lang.ID, "Seluruh perusahaan"),
        (Scope(DocumentScope.DEPARTMENTS, (3,)), Lang.EN, "Phòng Kinh doanh"),
        (Scope(DocumentScope.DEPARTMENTS, (3, 4)), Lang.VI, "Kho, Phòng Kinh doanh"),
        (Scope(DocumentScope.ROLES, roles=(Role.DIRECTOR,)), Lang.VI, "Giám đốc"),
        (
            Scope(DocumentScope.ROLES, roles=(Role.DIRECTOR, Role.EMPLOYEE, Role.MANAGER)),
            Lang.VI,
            "Nhân viên, Quản lý, Giám đốc",
        ),
        (
            Scope(DocumentScope.ROLES, roles=(Role.EMPLOYEE, Role.MANAGER)),
            Lang.ID,
            "Karyawan, Manajer",
        ),
    ],
)
def test_ac2_scope_is_described(scope, lang, expected):
    assert scope_text(scope, DEPARTMENTS, lang) == expected


@pytest.mark.parametrize(
    ("file_format", "count", "expected"),
    [
        ("pdf", 12, ("12 trang", "12 pages", "12 halaman")),
        ("pdf", 1, ("1 trang", "1 page", "1 halaman")),
        ("xlsx", 3, ("3 sheet", "3 sheets", "3 sheet")),
        ("xlsx", 1, ("1 sheet", "1 sheet", "1 sheet")),
        ("docx", 9, ("9 mục", "9 sections", "9 bagian")),
        ("md", 1, ("1 mục", "1 section", "1 bagian")),
        ("docx", None, None),
        ("txt", None, None),
    ],
)
def test_ac2_report_of_a_document_in_use(file_format, count, expected):
    texts = [
        report(lang, file_format=DocumentFormat(file_format), unit_count=count) for lang in Lang
    ]
    units = [f" · {unit}" for unit in expected] if expected else [""] * 3
    assert texts == [
        f"Đã dùng được: {TITLE} · Toàn công ty{units[0]}.",
        f"Ready to use: {TITLE} · Whole company{units[1]}.",
        f"Siap digunakan: {TITLE} · Seluruh perusahaan{units[2]}.",
    ]


@pytest.mark.parametrize(
    ("pages", "expected"),
    [
        ((3,), "3"),
        ((2, 5, 6, 7, 9, 10), "2, 5-7, 9-10"),
        (tuple(range(1, 300)), "1-299"),
    ],
)
def test_ac2_report_names_the_pages_without_text(pages, expected):
    first, second = report(unit_count=300, image_pages=pages).split("\n")
    assert first.startswith("Đã dùng được:")
    assert second == f"Các trang chỉ có ảnh nên mình không đọc được: {expected}."


@pytest.mark.parametrize("lang", Lang)
def test_ac3_every_reason_has_its_own_text(lang):
    texts = {
        reason: report(lang, failure=reason, page_units=123, free_page_units=45)
        for reason in RejectReason
    }
    assert len(set(texts.values())) == len(RejectReason)
    for text in texts.values():
        title, reason = text.split("\n")
        assert title.endswith(TITLE)
        assert reason
        assert "{" not in text and "None" not in text


# The words of each language for the cases that one reason covers.
CASES = {
    RejectReason.NO_TEXT: [("trống", "ảnh"), ("empty", "images"), ("kosong", "gambar")],
    RejectReason.CORRUPT: [("hỏng", "phức tạp"), ("damaged", "complex"), ("rusak", "rumit")],
    RejectReason.TOO_LARGE: [("20 MB", "giải nén"), ("20 MB", "unpacked"), ("20 MB", "ekstrak")],
    RejectReason.ENCRYPTED: [("mật khẩu", "sao chép"), ("password", "copying"), ("sandi", "salin")],
    RejectReason.TOO_LONG: [
        ("1.000 trang", "3 triệu ký tự", "1 triệu ô", "mục nhỏ", "tách"),
        ("1,000 pages", "3 million characters", "1 million cells", "small sections", "split"),
        ("1.000 halaman", "3 juta karakter", "1 juta sel", "bagian kecil", "bagi "),
    ],
    RejectReason.CAPACITY: [("123", "45", "/docs")] * 3,
    RejectReason.ENCODING: [("UTF-8",)] * 3,
    RejectReason.WRONG_FORMAT: [("PDF", "DOCX", "XLSX", "TXT", "MD")] * 3,
    RejectReason.SYSTEM: [("Thử lại", "24"), ("Try again", "24"), ("Coba lagi", "24")],
}


@pytest.mark.parametrize("reason", CASES)
def test_ac3_text_covers_every_case_of_its_reason(reason):
    for lang, parts in zip(Lang, CASES[reason], strict=True):
        text = report(lang, failure=reason, page_units=123, free_page_units=45)
        assert [part for part in parts if part not in text] == []


def test_failure_after_the_time_for_a_retry_does_not_mention_the_button():
    texts = [report(lang, failure=RejectReason.SYSTEM, can_retry=False) for lang in Lang]
    assert [text.split("\n")[1] for text in texts] == [
        "Hệ thống gặp lỗi khi xử lý file. Anh/chị vui lòng gửi lại file.",
        "Something went wrong on our side. Please send the file again.",
        "Terjadi kesalahan pada sistem. Silakan kirim ulang file ini.",
    ]


@pytest.mark.parametrize("reason", RejectReason)
def test_failed_replacement_says_that_the_old_version_is_still_in_use(reason):
    kept = [
        "Bản cũ vẫn đang được dùng.",
        "The old version is still in use.",
        "Versi lama masih digunakan.",
    ]
    for lang, sentence in zip(Lang, kept, strict=True):
        alone = report(lang, failure=reason)
        replacement = report(lang, failure=reason, replaced_document_id=9)
        # It is of no use to somebody who has lost the role.
        added = "" if reason == RejectReason.ADMIN_REVOKED else f"\n{sentence}"
        assert replacement == alone + added


def test_successful_replacement_does_not_mention_the_old_version():
    assert report(replaced_document_id=9) == report()


@pytest.mark.parametrize("lang", Lang)
def test_failure_fits_in_one_message(lang):
    for reason in RejectReason:
        text = report(
            lang,
            title="🙂" * TITLE_LIMIT,
            failure=reason,
            page_units=9999,
            free_page_units=9999,
            replaced_document_id=9,
        )
        assert len(text.encode("utf-16-le")) // 2 <= MessageLimit.MAX_TEXT_LENGTH
