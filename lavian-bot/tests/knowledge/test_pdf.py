"""Reading PDF files: pages, scans, passwords and damage."""

import io

import pytest
from pypdf import PdfReader, PdfWriter

from lavian.knowledge.parsing.pdf import read_pdf
from lavian.knowledge.parsing.types import Unreadable
from tests.knowledge.files import pdf_file

LONG_TEXT = "Nhân viên chính thức được nghỉ mười hai ngày phép mỗi năm theo quy định"
SCAN = "Scanned with CamScanner\n12"
ZEROS = "00" * 48


def reason_for(data: bytes) -> str:
    with pytest.raises(Unreadable) as caught:
        read_pdf(data)
    return caught.value.reason


def encrypted(user_password: str) -> bytes:
    writer = PdfWriter(io.BytesIO(pdf_file(LONG_TEXT)))
    writer.encrypt(user_password, "owner", algorithm="RC4-128")
    data = io.BytesIO()
    writer.write(data)
    return data.getvalue()


def test_ac7_pdf_sections_carry_page_numbers() -> None:
    content = read_pdf(pdf_file("Điều 1. Nghỉ phép\nMười hai ngày", "", "Điều 2. Thưởng Tết"))
    assert [(place, text.strip()) for place, text in content.sections] == [
        (("page", "1"), "Điều 1. Nghỉ phép\nMười hai ngày"),
        (("page", "2"), ""),
        (("page", "3"), "Điều 2. Thưởng Tết"),
    ]
    assert content.unit_count == 3
    assert content.image_pages == []


@pytest.mark.parametrize("form", [False, True], ids=["on_the_page", "in_a_form"])
def test_ac3_pdf_that_has_only_scans_has_no_text(form: bool) -> None:
    assert reason_for(pdf_file(SCAN, SCAN, "", pictures={1, 2}, form=form)) == "no_text"


def test_ac3_pdf_with_blank_pages_has_no_text() -> None:
    assert reason_for(pdf_file("", " ")) == "no_text"


def test_ac1_short_page_without_a_picture_is_accepted() -> None:
    assert read_pdf(pdf_file("Nghỉ lễ 2/9")).image_pages == []


def test_ac3_page_that_is_only_a_picture_is_named() -> None:
    content = read_pdf(pdf_file(LONG_TEXT, SCAN, LONG_TEXT, pictures={2, 3}))
    assert content.image_pages == [2]
    assert content.unit_count == 3
    # The few words of the scan are kept.
    assert content.sections[1].text.strip() == SCAN


def test_only_letters_decide_whether_a_page_is_a_scan() -> None:
    enough, too_few = "ế" * 50, "ế" * 49 + " 0123456789.,-" * 9
    content = read_pdf(pdf_file(enough, too_few, pictures={1, 2}))
    assert content.image_pages == [2]


def test_ac3_locked_pdf_is_recognised() -> None:
    assert reason_for(encrypted("secret")) == "encrypted"


def test_ac3_pdf_that_only_forbids_copying_is_refused() -> None:
    data = encrypted("")
    assert LONG_TEXT in PdfReader(io.BytesIO(data)).pages[0].extract_text()
    assert reason_for(data) == "encrypted"


@pytest.mark.parametrize(
    "encryption",
    [
        # AES-256, for which pypdf needs another library.
        "/Filter /Standard /V 5 /R 6 /Length 256 /P -4 /StmF /StdCF /StrF /StdCF"
        f" /CF << /StdCF << /CFM /AESV3 >> >> /O <{ZEROS}> /U <{ZEROS}>"
        f" /OE <{ZEROS}> /UE <{ZEROS}> /Perms <{ZEROS}>",
        "/Filter /Adobe.PubSec /V 4",
    ],
    ids=["aes_256", "public_key"],
)
def test_ac3_cipher_that_cannot_be_read_counts_as_locked(encryption: str) -> None:
    assert reason_for(pdf_file(LONG_TEXT, trailer=f"/Encrypt << {encryption} >>")) == "encrypted"


def test_ac3_cut_pdf_is_corrupt() -> None:
    data = pdf_file(LONG_TEXT, LONG_TEXT)
    for missing_bytes in (3, 20, len(data) // 4, len(data) // 2, len(data) - 10):
        assert reason_for(data[:-missing_bytes]) == "corrupt"


def test_ac3_pdf_whose_last_change_is_cut_is_corrupt() -> None:
    """Changes are added to the end, after the mark. pypdf would read the version before them."""
    data = pdf_file(LONG_TEXT) + b"20 0 obj\n<< /Length 5000 >>\nstream\n" + b"x" * 2_000
    assert len(PdfReader(io.BytesIO(data)).pages) == 1
    assert reason_for(data) == "corrupt"


def test_ac3_pdf_without_pages_is_corrupt() -> None:
    assert reason_for(b"%PDF-1.7\n%%EOF") == "corrupt"


def test_other_bytes_may_follow_the_end() -> None:
    data = pdf_file(LONG_TEXT)
    assert read_pdf(data + b"\n" * 5_000).unit_count == 1
    assert read_pdf(data + b"x" * 1_000).unit_count == 1
    assert reason_for(data + b"x" * 1_100) == "corrupt"
