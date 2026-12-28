"""Cutting a document into passages (REQ-002 AC-7)."""

import random
import time

import pytest

from lavian.knowledge.parsing.reader import ParsedDocument, read_document
from lavian.knowledge.passages import (
    MAX_PASSAGE_CHARS,
    OVERLAP_CHARS,
    PassageText,
    split_document,
    text_to_embed,
)
from lavian.knowledge.types import DocumentFormat, Place, PlaceKind
from tests.knowledge.files import xlsx_file

PDF, DOCX, XLSX, TXT, MD = DocumentFormat
SENTENCE = "Nhân viên chính thức được nghỉ mười hai ngày phép mỗi năm. "


def parsed(*sections: tuple[Place | None, str]) -> ParsedDocument:
    return ParsedDocument(sections, unit_count=None, image_pages=())


def page(number: int) -> Place:
    return Place(PlaceKind.PAGE, str(number))


def contents(text: str, file_format: DocumentFormat) -> list[str]:
    place = None if file_format == TXT else Place(PlaceKind.SECTION, "Điều 5")
    return [passage.content for passage in split_document(parsed((place, text)), file_format)]


def overlaps(text: str, passages: list[str]) -> list[int]:
    """Return how much each passage repeats, after checking that nothing is left out."""
    end, repeated = 0, []
    for passage in passages:
        # The first place where it adds something, as texts of a test repeat themselves.
        start = text.index(passage, max(0, end - len(passage) + 1, end - OVERLAP_CHARS))
        assert not text[end:start].strip()
        repeated.append(end - start)
        end = start + len(passage)
    assert end == len(text.rstrip())
    return repeated


def random_text(seed: int) -> str:
    choose = random.Random(seed)
    ends = [" "] * 12 + [". ", "! ", ", ", "\n", "\n", "\n\n", " | ", "   \n  \n", " " * 700]
    words = [f"từ{number}" + choose.choice(ends) for number in range(1500)]
    words[700] = "x" * 5000
    return "".join(words).strip()


@pytest.mark.parametrize("file_format", DocumentFormat)
@pytest.mark.parametrize("seed", range(5))
def test_no_passage_is_too_long_and_no_text_is_lost(file_format, seed):
    text = random_text(seed)
    passages = contents(text, file_format)
    assert all(0 < len(passage) <= MAX_PASSAGE_CHARS for passage in passages)
    assert max(overlaps(text, passages)) <= OVERLAP_CHARS


@pytest.mark.parametrize("extra", [0, 1])
def test_text_is_cut_only_when_it_is_too_long(extra):
    assert len(contents("x" * (MAX_PASSAGE_CHARS + extra), TXT)) == 1 + extra


def test_ac7_passage_never_spans_two_pages():
    texts = [f"Trang {number}. " + SENTENCE * 30 for number in (1, 2)]
    passages = split_document(parsed(*zip([page(1), page(3)], texts, strict=True)), PDF)
    places = [passage.place for passage in passages]
    assert places == [page(1)] * 2 + [page(3)] * 2
    # Nor does the overlap.
    assert passages[2].content.startswith("Trang 2.")


@pytest.mark.parametrize("file_format", DocumentFormat)
def test_passage_ends_with_a_sentence_and_repeats_whole_words(file_format):
    text = (SENTENCE * 50).strip()
    passages = contents(text, file_format)
    assert all(passage.endswith("mỗi năm.") for passage in passages)
    assert all(size > OVERLAP_CHARS - 10 for size in overlaps(text, passages)[1:])
    assert {passage.split()[0] for passage in passages} <= set(SENTENCE.split())


@pytest.mark.parametrize("file_format", [PDF, TXT, MD])
def test_line_that_breaks_a_sentence_is_no_place_to_end(file_format):
    text = (SENTENCE.replace(" phép ", " phép\n") * 50).strip()
    assert all(passage.endswith("mỗi năm.") for passage in contents(text, file_format))


def test_blank_line_is_the_best_place_to_end():
    first = SENTENCE * 13 + "Hết phần một"
    passages = contents(f"{first}\n\n" + SENTENCE * 20, TXT)
    assert passages[0] == first


@pytest.mark.parametrize("file_format", [TXT, DOCX])
def test_long_text_without_line_breaks_is_split_quickly(file_format):
    text = SENTENCE * (3_000_000 // len(SENTENCE))
    started = time.perf_counter()
    assert len(contents(text, file_format)) > 2500
    # It takes about 0.2 seconds, or more than 10 if every passage goes through the whole rest.
    assert time.perf_counter() - started < 5


def test_number_of_an_article_is_not_a_sentence():
    text = "x " * 400 + "Điều 5. " + "y " * 400
    assert not contents(text, PDF)[0].endswith("Điều 5.")


def test_docx_passage_ends_with_a_paragraph():
    paragraph = SENTENCE * 5 + "Hết đoạn"
    passages = contents("\n".join([paragraph] * 8), DOCX)
    assert all(passage.endswith("Hết đoạn") for passage in passages)


async def test_ac7_every_row_of_a_sheet_keeps_the_names_of_its_columns(settings):
    rows = [["Mã", "Tên hàng", "Giá"], *[[f"SP{n}", "Bút bi " * 5, n] for n in range(200)]]
    document = await read_document(xlsx_file(Giá=rows), XLSX, settings)
    passages = split_document(document, XLSX)
    assert len(passages) > 5
    lines = [line for passage in passages for line in passage.content.splitlines()]
    assert lines[0] == "Mã | Tên hàng | Giá"
    assert all(line.startswith("Mã: SP") and " | Giá: " in line for line in lines[1:])
    assert {passage.place for passage in passages} == {Place(PlaceKind.SHEET, "Giá")}


def test_long_row_is_cut_between_cells():
    row = " | ".join(f"Cột {number}: giá trị. Khác" for number in range(120))
    passages = contents(row, XLSX)
    assert all(passage.startswith("Cột ") for passage in passages)
    assert all(passage.endswith("Khác |") for passage in passages[:-1])


def test_end_of_a_long_row_is_not_repeated_without_its_beginning():
    rows = [f"Tên: Nhân viên {number} | Ghi chú: " + "tốt " * 100 for number in range(6)]
    passages = contents("\n".join(rows), XLSX)
    assert all(passage.startswith("Tên: ") for passage in passages)
    assert max(overlaps("\n".join(rows), passages)) <= 0


def rows_of(lengths: list[int]) -> list[str]:
    """Return a row of each length, which begins with a name of its own."""
    return [
        (f"Tên: Người {number} | " + "Lương: 5 | " * 200)[: length - 1] + "."
        for number, length in enumerate(lengths)
    ]


@pytest.mark.parametrize("file_format", [XLSX, DOCX])
@pytest.mark.parametrize("seed", range(20))
def test_ac7_row_that_fits_is_whole_in_a_passage(file_format, seed):
    choose = random.Random(seed)
    lengths = [choose.choice([100, 1200, choose.randint(100, 1200)]) for _ in range(200)]
    rows = rows_of(lengths)
    text = "\n".join(rows)
    passages = contents(text, file_format)
    assert max(map(len, passages)) <= MAX_PASSAGE_CHARS
    # Nor is there ever a part of a row.
    assert {line for passage in passages for line in passage.splitlines()} == set(rows)
    assert max(overlaps(text, passages)) <= OVERLAP_CHARS


def test_ac7_row_after_a_short_row_is_not_cut():
    rows = rows_of([593, 763, 763, 763])
    assert contents("\n".join(rows), XLSX) == rows


@pytest.mark.parametrize("file_format", [XLSX, DOCX])
def test_only_a_row_that_is_too_long_is_cut(file_format):
    rows = rows_of([700, 100, 3000, 100, 1150, 1201, 300])
    passages = contents("\n".join(rows), file_format)
    lines = [line for passage in passages for line in passage.splitlines()]
    assert {row for row in rows if len(row) <= MAX_PASSAGE_CHARS} <= set(lines)
    assert all(line.startswith(("Tên: ", "Lương: ")) for line in lines)
    assert max(map(len, passages)) <= MAX_PASSAGE_CHARS


def test_overlap_of_a_docx_table_has_whole_rows():
    long_rows = rows_of([400] * 9)
    assert all(passage.startswith("Tên: ") for passage in contents("\n".join(long_rows), DOCX))
    text = "\n".join(rows_of([60] * 60))
    passages = contents(text, DOCX)
    assert all(passage.startswith("Tên: ") for passage in passages)
    assert all(size == 121 for size in overlaps(text, passages)[1:])


def test_docx_row_after_a_paragraph_is_not_cut():
    [row] = rows_of([1150])
    passages = contents("\n".join([SENTENCE * 3, row, SENTENCE * 3]), DOCX)
    assert row in passages


def test_ac7_each_passage_without_a_heading_quotes_its_own_beginning():
    text = " ".join(f"từ{number}" for number in range(600))
    passages = split_document(parsed((Place(PlaceKind.QUOTE, text[:60]), text)), DOCX)
    assert len(passages) > 2
    for passage in passages:
        assert passage.place == Place(PlaceKind.QUOTE, passage.content[:60])


def test_ac7_plain_text_has_no_place():
    assert split_document(parsed((None, "Nội quy")), TXT) == [PassageText(None, "Nội quy")]


@pytest.mark.parametrize(
    ("place", "expected"),
    [
        (None, "Quy định\nNghỉ 12 ngày"),
        (Place(PlaceKind.PAGE, "3"), "Quy định\nNghỉ 12 ngày"),
        (Place(PlaceKind.QUOTE, "Nghỉ"), "Quy định\nNghỉ 12 ngày"),
        (Place(PlaceKind.SECTION, "Điều 5"), "Quy định\nĐiều 5\nNghỉ 12 ngày"),
        (Place(PlaceKind.SHEET, "Phép"), "Quy định\nPhép\nNghỉ 12 ngày"),
    ],
)
def test_names_of_document_and_section_are_embedded_with_a_passage(place, expected):
    assert text_to_embed("Quy định", PassageText(place, "Nghỉ 12 ngày")) == expected


def test_ac20_content_is_not_in_repr():
    assert "Nghỉ" not in repr(PassageText(None, "Nghỉ 12 ngày"))
