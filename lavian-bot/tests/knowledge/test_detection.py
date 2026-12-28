"""Files that are not what their name claims, and archives that would unpack to too much (AC-3)."""

import io
import struct
import zipfile

import pytest

from lavian.knowledge.parsing.detection import (
    MAX_UNPACKED_BYTES,
    MAX_XML_RATIO,
    MAX_ZIP_ENTRIES,
    check_content,
)
from lavian.knowledge.parsing.types import Unreadable
from tests.knowledge.files import XML, office_file, ole_file, zip_file


def with_claimed_size(data: bytes, size: int) -> bytes:
    """Change the unpacked size that the directory gives for the first file."""
    return with_directory_bytes(data, 24, struct.pack("<L", size))


def with_directory_bytes(data: bytes, offset: int, value: bytes) -> bytes:
    """Change the entry of the first file in the directory."""
    start = data.index(b"PK\x01\x02") + offset
    return data[:start] + value + data[start + len(value) :]


def reason_for(data: bytes, file_format: str) -> str | None:
    """Return why the content is refused, or None if it is accepted."""
    try:
        check_content(data, file_format)
    except Unreadable as error:
        return error.reason
    return None


SAMPLES = {
    "pdf": b"%PDF-1.7\n",
    "docx": office_file("docx"),
    "xlsx": office_file("xlsx"),
    "other_zip": zip_file({"readme.xml": XML}),
    "empty_zip": zip_file({}),
    "old_office": ole_file("WordDocument"),
    "text": "Quy định nghỉ phép".encode(),
    "empty": b"",
}


@pytest.mark.parametrize(
    ("file_format", "sample"),
    [("pdf", "pdf"), ("docx", "docx"), ("xlsx", "xlsx"), ("txt", "text"), ("md", "text")],
)
def test_ac1_content_that_matches_is_accepted(file_format: str, sample: str) -> None:
    assert reason_for(SAMPLES[sample], file_format) is None


def test_ac1_main_part_may_have_a_number() -> None:
    assert reason_for(zip_file({"word/document2.xml": XML}), "docx") is None
    assert reason_for(zip_file({"xl/workbook2.xml": XML}), "xlsx") is None
    assert reason_for(zip_file({"word/document2.xml.rels": XML}), "docx") == "wrong_format"


@pytest.mark.parametrize(
    ("file_format", "sample"),
    [
        *(("pdf", sample) for sample in SAMPLES if sample != "pdf"),
        *(("docx", sample) for sample in SAMPLES if sample != "docx"),
        *(("xlsx", sample) for sample in SAMPLES if sample != "xlsx"),
        *(("txt", sample) for sample in ("pdf", "docx", "xlsx", "other_zip", "old_office")),
        *(("md", sample) for sample in ("pdf", "docx", "xlsx", "other_zip", "old_office")),
    ],
)
def test_ac3_content_of_another_format_is_refused(file_format: str, sample: str) -> None:
    assert reason_for(SAMPLES[sample], file_format) == "wrong_format"


def test_pdf_mark_may_follow_other_bytes_but_only_near_the_beginning() -> None:
    assert reason_for(b"\n" * 1019 + b"%PDF-1.7", "pdf") is None
    assert reason_for(b"\n" * 1020 + b"%PDF-1.7", "pdf") == "wrong_format"


@pytest.mark.parametrize("file_format", ["docx", "xlsx"])
def test_ac3_office_file_with_a_password_is_recognised(file_format: str) -> None:
    assert reason_for(ole_file("EncryptionInfo", "EncryptedPackage"), file_format) == "encrypted"


@pytest.mark.parametrize("file_format", ["docx", "xlsx"])
@pytest.mark.parametrize("missing_bytes", [1, 22, 60])
def test_ac3_cut_archive_is_corrupt(file_format: str, missing_bytes: int) -> None:
    assert reason_for(office_file(file_format)[:-missing_bytes], file_format) == "corrupt"


def test_ac3_part_with_a_password_is_recognised() -> None:
    data = with_directory_bytes(office_file("docx"), 8, b"\x01\x00")
    assert reason_for(data, "docx") == "encrypted"


def test_ac3_broken_directory_is_corrupt() -> None:
    data = office_file("docx")
    needs_unknown_version = with_directory_bytes(data, 6, b"\xff\x00")
    name_is_not_utf8 = with_directory_bytes(with_directory_bytes(data, 8, b"\x00\x08"), 46, b"\xff")
    assert reason_for(needs_unknown_version, "docx") == "corrupt"
    assert reason_for(name_is_not_utf8, "docx") == "corrupt"


@pytest.mark.parametrize("name", ["word/document.xml", "word/_rels/a.rels", "word/STYLES.XML"])
def test_ac3_bomb_in_xml_is_refused_before_it_is_unpacked(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    bomb = office_file("docx", {name: bytes(2_000_000)})
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda *_: pytest.fail("a part was unpacked"))
    assert reason_for(bomb, "docx") == "too_large"


def test_ac1_picture_that_is_compressed_like_a_bomb_is_accepted() -> None:
    data = office_file("docx", {"word/media/image1.bmp": bytes(2_000_000)})
    picture = zipfile.ZipFile(io.BytesIO(data)).getinfo("word/media/image1.bmp")
    assert picture.file_size > 900 * picture.compress_size
    assert reason_for(data, "docx") is None


def test_ac3_limit_for_the_ratio_of_xml() -> None:
    data = zip_file({"word/document.xml": bytes(100_000)})
    compressed = zipfile.ZipFile(io.BytesIO(data)).getinfo("word/document.xml").compress_size
    assert MAX_XML_RATIO == 200
    assert reason_for(with_claimed_size(data, compressed * 200), "docx") is None
    assert reason_for(with_claimed_size(data, compressed * 200 + 1), "docx") == "too_large"


def test_ac3_limit_for_the_unpacked_size_includes_pictures() -> None:
    data = zip_file({"word/media/image1.bmp": b"", "word/document.xml": XML})
    allowed = MAX_UNPACKED_BYTES - len(XML)
    assert MAX_UNPACKED_BYTES == 200 * 1024 * 1024
    assert reason_for(with_claimed_size(data, allowed), "docx") is None
    assert reason_for(with_claimed_size(data, allowed + 1), "docx") == "too_large"


def test_ac3_limit_for_the_number_of_parts() -> None:
    parts = {f"word/media/{number}": b"" for number in range(MAX_ZIP_ENTRIES - 1)}
    assert MAX_ZIP_ENTRIES == 5_000
    assert reason_for(office_file("docx", parts), "docx") is None
    assert reason_for(office_file("docx", parts | {"word/media/x": b""}), "docx") == "too_large"
