"""Encodings of text files, and the sections of Markdown files (REQ-002 AC-1, AC-3, AC-7)."""

import codecs
import unicodedata

import pytest

from lavian.knowledge.parsing.text import read_md, read_txt
from lavian.knowledge.parsing.types import Section, Unreadable

TEXT = "Quy định nghỉ phép: 12 ngày 🏖"


@pytest.mark.parametrize("read", [read_txt, read_md])
@pytest.mark.parametrize(
    "data",
    [
        TEXT.encode(),
        codecs.BOM_UTF8 + TEXT.encode(),
        codecs.BOM_UTF16_LE + TEXT.encode("utf-16-le"),
        codecs.BOM_UTF16_BE + TEXT.encode("utf-16-be"),
    ],
    ids=["utf8", "utf8_with_mark", "utf16_le", "utf16_be"],
)
def test_ac1_unicode_text_is_read(read, data: bytes) -> None:
    [section] = read(data).sections
    assert section.text == TEXT


@pytest.mark.parametrize("read", [read_txt, read_md])
@pytest.mark.parametrize(
    "data",
    [
        unicodedata.normalize("NFD", "nghỉ phép").encode("cp1258"),
        # How "Quy định nghỉ phép" looks in the old TCVN3 fonts.
        "Quy ®Þnh nghØ phÐp".encode("cp1252"),
        "휴가 규정".encode("cp949"),
        TEXT.encode("utf-16-le"),
        TEXT.encode("utf-16-be"),
        TEXT.encode("utf-32"),
        TEXT.encode()[:-1],
        TEXT.encode("utf-16")[:-1],
        b"\x00\x01\x02",
    ],
    ids=[
        "windows_1258",
        "tcvn3",
        "korean",
        "utf16_le_without_mark",
        "utf16_be_without_mark",
        "utf32",
        "cut_utf8",
        "cut_utf16",
        "binary",
    ],
)
def test_ac3_other_encoding_is_refused(read, data: bytes) -> None:
    with pytest.raises(Unreadable) as caught:
        read(data)
    assert caught.value.reason == "encoding"


def test_ac7_txt_has_no_places() -> None:
    content = read_txt("# Điều 1\nMột\n\nHai".encode())
    assert content.sections == [Section(None, "# Điều 1\nMột\n\nHai")]
    assert content.unit_count is None


def test_ac7_md_sections_keep_the_names_of_their_headings() -> None:
    lines = [
        "Áp dụng từ năm 2027.",
        "# Chương 1. Nghỉ phép",
        "Mỗi năm 12 ngày.",
        "## Điều 2: Nghỉ ốm ##",
        "Cần giấy của bác sĩ.",
    ]
    content = read_md("\r\n".join(lines).encode())
    assert content.sections == [
        Section(("quote", "Áp dụng từ năm 2027."), "Áp dụng từ năm 2027."),
        Section(("section", "Chương 1. Nghỉ phép"), "\n".join(lines[1:3])),
        Section(("section", "Điều 2: Nghỉ ốm"), "\n".join(lines[3:])),
    ]
    assert content.unit_count == 2


def test_ac7_md_without_headings_is_placed_by_its_first_words() -> None:
    text = "Nhân viên\n\n  được nghỉ " + "rất " * 40
    content = read_md(text.encode())
    [section] = content.sections
    assert section.text == text
    assert section.place == ("quote", ("Nhân viên được nghỉ " + "rất " * 40)[:60])
    assert content.unit_count is None


@pytest.mark.parametrize(
    ("line", "title"),
    [
        ("# Điều 1", "Điều 1"),
        ("###### Điều 1", "Điều 1"),
        ("   ## Điều 1", "Điều 1"),
        ("#\tĐiều 1\t", "Điều 1"),
        ("## Điều 1 ####  ", "Điều 1"),
        ("# Ngôn ngữ C#", "Ngôn ngữ C#"),
        ("# Mục #2", "Mục #2"),
    ],
)
def test_md_heading(line: str, title: str) -> None:
    assert read_md(line.encode()).sections[-1] == Section(("section", title), line)


@pytest.mark.parametrize(
    "line", ["#nghỉphép", "####### Điều 1", "    # Điều 1", "Mục # 1", "#", "# ", "# ##", r"\# x"]
)
def test_md_line_that_is_not_a_heading(line: str) -> None:
    assert read_md(line.encode()).unit_count is None


@pytest.mark.parametrize(
    "block",
    [
        "```\n# chú thích\n```",
        "~~~ python\n# chú thích\n~~~",
        "````\n```\n# chú thích\n````",
        "```\n~~~\n# chú thích\n```",
        "```\n``` x\n# chú thích\n`````",
    ],
)
def test_md_comment_in_code_is_not_a_heading(block: str) -> None:
    content = read_md(f"# Một\n{block}\n# Hai".encode())
    assert [section.place for section in content.sections[1:]] == [
        ("section", "Một"),
        ("section", "Hai"),
    ]


def test_md_code_within_a_line_does_not_hide_the_headings_after_it() -> None:
    assert read_md(b"```x```\n# Hai").unit_count == 1
