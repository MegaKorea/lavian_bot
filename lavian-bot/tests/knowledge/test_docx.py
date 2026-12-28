"""Reading DOCX files: headings, tables, and text that python-docx itself would leave out."""

from itertools import pairwise

import docx
import pytest
from docx.document import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import parse_xml
from lxml import etree

from lavian.knowledge.parsing.docx import read_docx
from lavian.knowledge.parsing.types import Unreadable
from tests.knowledge.files import W, docx_file, docx_with_body, with_parts


def paragraph(text: str, properties: str = "") -> str:
    return f"<w:p>{properties}<w:r><w:t>{text}</w:t></w:r></w:p>"


def document_with(*lines: str) -> Document:
    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    return document


def titles(document: Document) -> list[str]:
    """Return the names of the sections."""
    return [
        value for (kind, value), _ in read_docx(docx_file(document)).sections if kind != "quote"
    ]


def text_of(xml: str) -> str:
    [(_, text)] = read_docx(docx_with_body(xml)).sections
    return text


# --- Sections ---


def test_ac7_docx_headings() -> None:
    document = docx.Document()
    document.add_paragraph("Quy định 2027")
    document.add_heading("Nghỉ phép", 1)
    document.add_paragraph("Mười hai ngày")
    document.add_heading("Nghỉ ốm", 3)
    # Headings that have a style win over lines that look like one.
    document.add_paragraph("Điều 7. Giấy khám")
    content = read_docx(docx_file(document))
    assert content.sections == [
        (("quote", "Quy định 2027"), "Quy định 2027"),
        (("section", "Nghỉ phép"), "Nghỉ phép\nMười hai ngày"),
        (("section", "Nghỉ ốm"), "Nghỉ ốm\nĐiều 7. Giấy khám"),
    ]
    assert content.unit_count == 2


def test_ac7_docx_outline_levels() -> None:
    """A company has its own styles, and a paragraph may have a level without any style."""
    document = docx.Document()
    own = document.styles.add_style("Tiêu đề công ty", WD_STYLE_TYPE.PARAGRAPH)
    own.base_style = document.styles["Heading 2"]
    document.add_paragraph("Theo style", own)
    level = '<w:pPr><w:outlineLvl w:val="{}"/></w:pPr>'
    body = document.element.body
    for text, value in (("Theo cấp", 0), ("Chữ thường", 9)):
        xml = paragraph(text, level.format(value)).replace("<w:p>", f"<w:p {W}>", 1)
        body.insert(len(body) - 1, parse_xml(xml))
    # The paragraph itself decides before its style does.
    document.add_heading("Không còn là tiêu đề")._p.pPr.append(
        parse_xml(f'<w:outlineLvl {W} w:val="9"/>')
    )
    assert titles(document) == ["Theo style", "Theo cấp"]


def test_ac7_docx_heading_that_only_its_name_shows() -> None:
    """Not every program writes the level, and a style may be based on others."""
    styles = "".join(
        f'<w:style w:type="paragraph" w:styleId="{name[0]}"><w:name w:val="{name}"/>'
        f'<w:basedOn w:val="{base}"/></w:style>'
        for name, base in (("heading 1", ""), ("b", "h"), ("c", "b"), ("title", ""))
    )
    body = "".join(
        paragraph(f"Style {name}", f'<w:pPr><w:pStyle w:val="{name}"/></w:pPr>') for name in "hct"
    )
    data = with_parts(
        docx_with_body(body),
        {"word/styles.xml": f"<w:styles {W}>{styles}</w:styles>".encode()},
    )
    assert [text for _, text in read_docx(data).sections] == ["", "Style h", "Style c\nStyle t"]


def test_styles_that_are_based_on_many_others() -> None:
    """Word allows ten levels."""
    chain = [f"s{number}" for number in range(25)]
    styles = "".join(
        f'<w:style w:styleId="{name}"><w:basedOn w:val="{base}"/></w:style>'
        for name, base in pairwise([*chain, "h"])
    )
    heading = '<w:style w:styleId="h"><w:name w:val="heading 1"/></w:style>'
    body = "".join(
        paragraph(name, f'<w:pPr><w:pStyle w:val="{name}"/></w:pPr>') for name in reversed(chain)
    )
    data = with_parts(
        docx_with_body(body),
        {"word/styles.xml": f"<w:styles {W}>{styles}{heading}</w:styles>".encode()},
    )
    # 20 styles, of which the last is the heading.
    assert read_docx(data).unit_count == 19


def test_ac7_docx_numbered_articles() -> None:
    document = document_with(
        "CÔNG TY ABC", "Điều 5. Nghỉ phép", "Mười hai ngày", "ĐIỀU 6: THƯỞNG", "Một tháng"
    )
    content = read_docx(docx_file(document))
    assert content.sections == [
        (("quote", "CÔNG TY ABC"), "CÔNG TY ABC"),
        (("section", "Điều 5. Nghỉ phép"), "Điều 5. Nghỉ phép\nMười hai ngày"),
        (("section", "ĐIỀU 6: THƯỞNG"), "ĐIỀU 6: THƯỞNG\nMột tháng"),
    ]
    assert content.unit_count == 2


@pytest.mark.parametrize(
    "line",
    [
        "Chương IV",
        "Mục 3.1. Lương",
        "Phần II - Phụ cấp",
        "Điều 5a. Bổ sung",
        "Article 2: Leave",
        "Điều 7 - Nghỉ phép",
        "Điều 7\u2013Nghỉ phép",
        "Chương I - Các quy định",
        "ĐIỀU 9 KHEN THƯỞNG",
        "Section 4: Pay",
        "Pasal 7",
        "BAB III CUTI",
        "Đie\u0302\u0300u 8. Tổ hợp",
    ],
)
def test_ac7_docx_words_that_start_an_article(line: str) -> None:
    assert len(titles(document_with(line, "x"))) == 1


@pytest.mark.parametrize(
    "line",
    [
        "Mục lục",
        "Điều khoản chung",
        "Điều 5 của Luật này không áp dụng",
        "Điều 5, Điều 6 không áp dụng",
        "Điều 5; Điều 6 không áp dụng",
        "Điều 5/Điều 6 không áp dụng",
        "Điều 5 - 7 áp dụng",
        "Điều 5 \u2013 7 áp dụng",
        "Chương I - III áp dụng",
        "Điều 5 (khoản 2) quy định khác",
        "Điều 113 Bộ luật Lao động quy định mười hai ngày",
        "Điều 113 Bộ luật Lao động quy định " + "mười hai ngày " * 10,
        "Mục 3 Phụ lục 1 áp dụng cho thử việc.",
        "Phần 20% còn lại trả cuối tháng",
        "Article 2 Leave",
        "Theo Điều 5. Nghỉ phép",
        "Babylon 5",
    ],
)
def test_line_that_only_mentions_an_article_is_no_title(line: str) -> None:
    assert titles(document_with(line, "x")) == []


def test_ac7_article_written_in_one_long_paragraph_is_named_by_its_number() -> None:
    long = "Nhân viên được nghỉ mười hai ngày. " * 5
    document = document_with("Điều 4. Lương", f"Điều 5. {long}")
    content = read_docx(docx_file(document))
    assert [place for place, _ in content.sections[1:]] == [
        ("section", "Điều 4. Lương"),
        ("section", "Điều 5"),
    ]
    assert content.sections[2].text == f"Điều 5. {long}"


def test_ac7_docx_short_bold_lines() -> None:
    document = docx.Document()
    strong = document.styles.add_style("Đậm", WD_STYLE_TYPE.CHARACTER)
    strong.font.bold = True
    own = document.styles.add_style("Dòng đậm", WD_STYLE_TYPE.PARAGRAPH)
    own.font.bold = True

    line = document.add_paragraph()
    for text, bold in (("Nghỉ ", True), (" ", False), ("phép", True)):
        line.add_run(text).bold = bold
    document.add_paragraph().add_run("Theo style chữ", strong)
    document.add_paragraph("Theo style đoạn", own)

    document.add_paragraph("Không đậm", own).runs[0].bold = False
    half = document.add_paragraph("Một phần ")
    half.add_run("đậm").bold = True
    document.add_paragraph().add_run("Câu dài " * 20).bold = True
    document.add_paragraph().add_run(" ").bold = True
    assert [" ".join(title.split()) for title in titles(document)] == [
        "Nghỉ phép",
        "Theo style chữ",
        "Theo style đoạn",
    ]


@pytest.mark.parametrize("value", ["0", "false", "off"])
def test_ways_to_say_that_a_text_is_not_bold(value: str) -> None:
    run = '<w:r><w:rPr><w:b w:val="{}"/></w:rPr><w:t>a</w:t></w:r>'
    for shown, unit_count in ((value, None), ("on", 1)):
        data = docx_with_body(f"<w:p>{run.format(shown)}</w:p>")
        assert read_docx(data).unit_count == unit_count


def test_ac7_docx_without_sections_is_placed_by_its_beginning() -> None:
    text = "Nhân viên chính thức được nghỉ mười hai ngày phép mỗi năm theo quy định của công ty."
    content = read_docx(docx_file(document_with("", text)))
    [(place, read)] = content.sections
    assert place == ("quote", text[:60])
    assert read.strip() == text
    assert content.unit_count is None


def test_styles_in_a_circle_do_not_hang() -> None:
    styles = "".join(
        f'<w:style w:type="paragraph" w:styleId="{name}"><w:basedOn w:val="{base}"/></w:style>'
        for name, base in (("a", "b"), ("b", "a"), ("c", "missing"))
    )
    body = "".join(paragraph(name, f'<w:pPr><w:pStyle w:val="{name}"/></w:pPr>') for name in "abcd")
    data = with_parts(
        docx_with_body(body),
        {"word/styles.xml": f"<w:styles {W}>{styles}</w:styles>".encode()},
    )
    assert read_docx(data).sections == [(("quote", "a b c d"), "a\nb\nc\nd")]


# --- Tables ---


def test_docx_tables_keep_their_place_between_paragraphs() -> None:
    document = document_with("Trước")
    table = document.add_table(2, 3)
    for number, text in enumerate(["Loại", "Mức\n1", "Mức 2", "Ăn trưa", "", "50"]):
        table.cell(*divmod(number, 3)).text = text
    document.add_paragraph("Sau")
    [(_, text)] = read_docx(docx_file(document)).sections
    # The empty cell stays, so that 50 is not taken for "Mức 1".
    assert text == "Trước\nLoại | Mức 1 | Mức 2\nĂn trưa |  | 50\nSau"


def test_docx_merged_cells_are_not_repeated() -> None:
    document = docx.Document()
    table = document.add_table(3, 3)
    for number in range(9):
        table.cell(*divmod(number, 3)).text = str(number)
    table.cell(0, 0).merge(table.cell(0, 1)).text = "ngang"
    table.cell(1, 0).merge(table.cell(2, 0)).text = "dọc"
    [(_, text)] = read_docx(docx_file(document)).sections
    assert text.strip() == "ngang |  | 2\ndọc | 4 | 5\n | 7 | 8"


def test_docx_merged_and_missing_cells_keep_their_places() -> None:
    def row(*cells: str, before: str = "") -> str:
        return f"<w:tr><w:trPr>{before}</w:trPr>{''.join(cells)}</w:tr>"

    def cell(text: str, span: str = "1") -> str:
        merge = f'<w:tcPr><w:gridSpan w:val="{span}"/></w:tcPr>'
        return f"<w:tc>{merge}{paragraph(text)}</w:tc>"

    rows = [
        row(*map(cell, ("STT", "Tên", "Lương"))),
        row(cell("Tổng", "2"), cell("500")),
        row(cell("An"), cell("7"), before='<w:gridBefore w:val="1"/>'),
        row(cell("a", "9" * 20), cell("b", "x"), cell("c")),
    ]
    assert text_of(f"<w:tbl>{''.join(rows)}</w:tbl>").splitlines() == [
        "STT | Tên | Lương",
        "Tổng |  | 500",
        " | An | 7",
        "a" + " | " * 63 + "b | c",
    ]


def test_docx_cell_that_belongs_to_the_one_above_is_not_read_again() -> None:
    cell = "<w:tc><w:tcPr><w:vMerge{}/></w:tcPr>" + paragraph("dọc") + "</w:tc>"
    rows = [cell.format(value) for value in (' w:val="restart"', "", ' w:val="continue"')]
    others = f"<w:tc>{paragraph('x')}</w:tc>" * 2
    table = "".join(f"<w:tr>{row}{others}</w:tr>" for row in rows)
    assert text_of(f"<w:tbl>{table}</w:tbl>") == "dọc | x | x\n | x | x\n | x | x"


def test_docx_table_in_a_cell() -> None:
    row = f"<w:tr><w:tc>{paragraph('b')}</w:tc><w:tc>{paragraph('c')}</w:tc></w:tr>"
    cell = f"<w:tc>{paragraph('a')}<w:tbl>{row}</w:tbl>{paragraph('d')}</w:tc>"
    beside = f"<w:tc>{paragraph('e')}</w:tc>"
    assert text_of(f"<w:tbl><w:tr>{cell}{beside}</w:tr></w:tbl>") == "a b | c d | e"
    assert text_of(f"<w:tbl><w:tr>{cell}</w:tr></w:tbl>") == "a\nb | c\nd"


def table_with(*rows: list[str]) -> str:
    cells = ["".join(f"<w:tc>{cell}</w:tc>" for cell in row) for row in rows]
    return f"<w:tbl>{''.join(f'<w:tr>{row}</w:tr>' for row in cells)}</w:tbl>"


def test_docx_deeply_nested_tables_do_not_hang() -> None:
    content = paragraph("a")
    for _ in range(60):
        content = table_with([content])
    assert text_of(content) == "a"


def test_ac7_docx_article_in_a_frame_starts_a_section() -> None:
    frame = table_with([paragraph("Điều 5. Nghỉ phép") + paragraph("Mười hai ngày")])
    body = paragraph("Điều 4. Lương") + paragraph("Ngày 5") + frame + paragraph("Báo trước")
    assert read_docx(docx_with_body(body)).sections[1:] == [
        (("section", "Điều 4. Lương"), "Điều 4. Lương\nNgày 5"),
        (("section", "Điều 5. Nghỉ phép"), "Điều 5. Nghỉ phép\nMười hai ngày\nBáo trước"),
    ]


HEADING = '<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
EMPTY = "<w:p/>"


def bold(text: str) -> str:
    return f"<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>{text}</w:t></w:r></w:p>"


def test_ac7_docx_heading_in_a_frame_starts_a_section() -> None:
    # The empty cell beside it only decorates.
    frame = table_with([EMPTY, paragraph("Nghỉ phép", HEADING)], [EMPTY, paragraph("a")])
    body = paragraph("Lương", HEADING) + paragraph("5") + frame + paragraph("b")
    assert read_docx(docx_with_body(body)).sections[1:] == [
        (("section", "Lương"), "Lương\n5"),
        (("section", "Nghỉ phép"), "Nghỉ phép\na\nb"),
    ]


def test_ac7_docx_bold_row_of_a_table_starts_no_section() -> None:
    """The text after the table would name the last group of rows as its source."""
    table = table_with(
        [bold("Chức danh"), bold("Loại"), bold("Mức")],
        [bold("Khối sản xuất"), EMPTY, EMPTY],
        [paragraph("Tổ trưởng"), paragraph("A"), paragraph("70")],
        [EMPTY, EMPTY, EMPTY],
        [EMPTY, EMPTY, bold("50")],
    )
    body = bold("Phụ cấp") + table + paragraph("Trả cuối tháng")
    text = "Chức danh | Loại | Mức\nKhối sản xuất |  | \nTổ trưởng | A | 70\n |  | 50"
    assert read_docx(docx_with_body(body)).sections[1:] == [
        (("section", "Phụ cấp"), f"Phụ cấp\n{text}\nTrả cuối tháng")
    ]


@pytest.mark.parametrize(
    "title",
    [
        paragraph("Nghỉ phép", HEADING),
        paragraph("Điều 5. Nghỉ phép"),
        paragraph("ĐIỀU 5 NGHỈ PHÉP"),
        bold("Điều 5 Nghỉ phép"),
    ],
)
def test_ac7_docx_title_in_a_row_of_a_table_starts_a_section(title: str) -> None:
    """As in Word, all that follows belongs to it, also after the table."""
    text = "".join(etree.fromstring(f"<a {W}>{title}</a>").itertext())
    cell = EMPTY + title + paragraph("Mười hai ngày")
    table = table_with([paragraph("a"), paragraph("b")], [EMPTY, cell])
    content = read_docx(docx_with_body(table + paragraph("Báo trước")))
    assert content.sections == [
        (("quote", "a | b"), "a | b\n"),
        (("section", text), f"{text}\nMười hai ngày\nBáo trước"),
    ]


def test_ac7_docx_whole_document_in_a_cell_below_the_national_motto() -> None:
    allowances = table_with([paragraph("Loại"), paragraph("Mức")], [bold("Khối sản xuất"), EMPTY])
    content = (
        paragraph("Quy định chung")
        + paragraph("Điều 1. Lương")
        + paragraph("Ngày 5")
        + paragraph("Điều 2. Phụ cấp")
        + allowances
        + paragraph("Điều 3. Nghỉ phép")
        + paragraph("Mười hai ngày")
    )
    table = table_with([paragraph("CÔNG TY ABC"), paragraph("CỘNG HOÀ XÃ HỘI")], [content])
    body = table + paragraph("Báo trước")
    assert read_docx(docx_with_body(body)).sections == [
        (
            ("quote", "CÔNG TY ABC | CỘNG HOÀ XÃ HỘI Quy định chung"),
            "CÔNG TY ABC | CỘNG HOÀ XÃ HỘI\nQuy định chung",
        ),
        (("section", "Điều 1. Lương"), "Điều 1. Lương\nNgày 5"),
        (
            ("section", "Điều 2. Phụ cấp"),
            "Điều 2. Phụ cấp\nLoại | Mức\nKhối sản xuất | ",
        ),
        (("section", "Điều 3. Nghỉ phép"), "Điều 3. Nghỉ phép\nMười hai ngày\nBáo trước"),
    ]


def test_ac7_docx_value_beside_a_merged_cell_starts_no_section() -> None:
    def merged(value: str) -> str:
        properties = f'<w:tcPr><w:vMerge w:val="{value}"/></w:tcPr>'
        return properties + (paragraph("Đi muộn") if value == "restart" else EMPTY)

    table = table_with(
        [paragraph("Hành vi"), paragraph("Căn cứ")],
        [merged("restart"), paragraph("Điều 113")],
        [merged("continue"), paragraph("Điều 114")],
    )
    assert text_of(table + paragraph("Áp dụng từ tháng 1.")) == (
        "Hành vi | Căn cứ\nĐi muộn | Điều 113\n | Điều 114\nÁp dụng từ tháng 1."
    )


def test_ac7_docx_articles_beside_an_empty_merged_cell_start_sections() -> None:
    """No row has two texts, so the table is a frame."""
    merged = f"<w:tcPr><w:vMerge/></w:tcPr>{EMPTY}"
    frame = table_with([EMPTY, paragraph("Điều 1. Lương")], [merged, paragraph("Điều 2. Phép")])
    assert [place for place, _ in read_docx(docx_with_body(frame)).sections[1:]] == [
        ("section", "Điều 1. Lương"),
        ("section", "Điều 2. Phép"),
    ]


def test_ac7_docx_labels_of_an_empty_form_start_no_section() -> None:
    form = table_with([bold("Họ và tên"), EMPTY], [bold("Lý do nghỉ"), EMPTY])
    assert text_of(form) == "Họ và tên\nLý do nghỉ"
    # A row of one cell, also a merged one, is a frame around a title.
    span = '<w:tcPr><w:gridSpan w:val="2"/></w:tcPr>'
    form = table_with([span + bold("Đơn xin nghỉ")], [bold("Họ và tên"), EMPTY])
    assert read_docx(docx_with_body(form)).sections[1:] == [
        (("section", "Đơn xin nghỉ"), "Đơn xin nghỉ\nHọ và tên")
    ]


def test_ac7_docx_lone_cell_without_a_title_stays_on_one_line() -> None:
    cell = bold("Ghi chú") + paragraph("Theo Điều 5 của Luật")
    table = table_with([paragraph("a"), paragraph("b")], [EMPTY, cell])
    assert text_of(table) == "a | b\n | Ghi chú Theo Điều 5 của Luật"


def test_ac7_docx_titles_beside_other_text_start_no_section() -> None:
    row = [paragraph("Loại", HEADING), paragraph("Mức", HEADING)]
    assert read_docx(docx_with_body(table_with(row))).unit_count is None


def test_ac7_docx_each_nested_table_is_judged_on_its_own() -> None:
    data = table_with([paragraph("a"), paragraph("1")], [bold("Nhóm"), EMPTY])
    frame = table_with([paragraph("Điều 5. Nghỉ phép")])
    # A table with columns in a frame, then a frame in a table with columns.
    outer = table_with([paragraph("Điều 4. Lương") + data])
    beside = table_with([paragraph("b"), paragraph("2")], [EMPTY, frame])
    assert read_docx(docx_with_body(outer + beside)).sections[1:] == [
        (("section", "Điều 4. Lương"), "Điều 4. Lương\na | 1\nNhóm | \nb | 2"),
        (("section", "Điều 5. Nghỉ phép"), "Điều 5. Nghỉ phép"),
    ]


# --- Text ---


def test_docx_text_in_content_controls_is_read() -> None:
    row = f"<w:sdt><w:sdtContent><w:tr><w:tc>{paragraph('ô')}</w:tc></w:tr></w:sdtContent></w:sdt>"
    inline = "<w:p><w:sdt><w:sdtContent><w:r><w:t>ba</w:t></w:r></w:sdtContent></w:sdt></w:p>"
    control = f"<w:sdt><w:sdtContent>{paragraph('hai')}{inline}</w:sdtContent></w:sdt>"
    assert text_of(f"{paragraph('một')}{control}<w:tbl>{row}</w:tbl>") == "một\nhai\nba\nô"


def test_docx_tracked_changes_are_read_as_accepted() -> None:
    changes = (
        "<w:ins><w:r><w:t>thêm </w:t></w:r></w:ins>"
        "<w:del><w:r><w:delText>xoá </w:delText></w:r></w:del>"
        "<w:moveFrom><w:r><w:t>chuyển </w:t></w:r></w:moveFrom>"
        "<w:moveTo><w:r><w:t>chuyển</w:t></w:r></w:moveTo>"
    )
    assert text_of(f"<w:p>{changes}</w:p>") == "thêm chuyển"


def test_docx_breaks_tabs_and_fields() -> None:
    tab_stops = '<w:pPr><w:tabs><w:tab w:val="left" w:pos="720"/></w:tabs></w:pPr>'
    runs = "<w:r><w:t>a</w:t><w:tab/><w:t>b</w:t><w:br/><w:t>c</w:t><w:noBreakHyphen/></w:r>"
    field = "<w:r><w:instrText>PAGE</w:instrText></w:r>"
    link = "<w:hyperlink><w:r><w:t>d</w:t></w:r></w:hyperlink>"
    assert text_of(f"<w:p>{tab_stops}<!-- x -->{runs}{field}{link}</w:p>") == "a\tb\nc-d"


def paragraph_with_box(text: str, content: str, properties: str = "") -> str:
    """Return a paragraph with a text box, and the copy of it that Word adds."""
    box = f"<w:txbxContent>{content}</w:txbxContent>"
    compatibility = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    both = (
        f'<mc:AlternateContent xmlns:mc="{compatibility}">'
        f"<mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback></mc:AlternateContent>"
    )
    return f"<w:p>{properties}<w:r><w:t>{text}</w:t></w:r><w:r>{both}</w:r></w:p>"


def test_docx_text_box_is_read_once_after_its_paragraph() -> None:
    table = table_with([paragraph("Loại"), "<w:p/>", paragraph("Mức")])
    xml = paragraph_with_box("a", paragraph("hộp") + table) + paragraph("b")
    assert text_of(xml) == "a\nhộp\nLoại |  | Mức\nb"


def test_ac7_docx_text_box_neither_changes_nor_starts_a_section() -> None:
    style = '<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
    marked = paragraph_with_box("Nghỉ phép", paragraph("Lưu ý", style), style) + paragraph("b")
    assert read_docx(docx_with_body(marked)).sections[1:] == [
        (("section", "Nghỉ phép"), "Nghỉ phép\nLưu ý\nb")
    ]
    bold = "<w:r><w:rPr><w:b/></w:rPr><w:t>Nghỉ phép</w:t></w:r>"
    apparent = paragraph_with_box("", paragraph("nhạt")).replace("<w:p>", f"<w:p>{bold}", 1)
    assert read_docx(docx_with_body(apparent)).sections[1:] == [
        (("section", "Nghỉ phép"), "Nghỉ phép\nnhạt")
    ]


# --- Files that are damaged, or only seem to be ---


def with_links(name: str, *links: str) -> bytes:
    """Return a document whose archive or main part has only these links to others."""
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    xml = "".join(
        f'<Relationship Id="r{number}" Type="{office}/{kind}" Target="{target}"/>'
        for number, (kind, target) in enumerate(link.split("=") for link in links)
    )
    namespace = "http://schemas.openxmlformats.org/package/2006/relationships"
    return with_parts(
        docx_with_body(paragraph("a", '<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>')),
        {name: f'<Relationships xmlns="{namespace}">{xml}</Relationships>'.encode()},
    )


def test_ac1_docx_with_a_link_to_a_missing_picture_is_read() -> None:
    data = with_links("word/_rels/document.xml.rels", "image=NULL", "image=media/a.png")
    assert read_docx(data).sections == [(("quote", "a"), "a")]


@pytest.mark.parametrize("target", ["styles.xml", "/word/styles.xml", "../word/styles.xml"])
def test_docx_styles_are_found_by_their_link(target: str) -> None:
    data = with_links("word/_rels/document.xml.rels", "styles=NULL", f"styles={target}")
    assert read_docx(data).unit_count == 1


def test_docx_without_styles_is_read() -> None:
    good = docx_with_body(paragraph("a"))
    data = with_parts(good, {}, without="word/_rels/document.xml.rels")
    assert read_docx(data).sections == [(("quote", "a"), "a")]


@pytest.mark.parametrize(
    "links", [(), ("officeDocument=NULL",), ("officeDocument=word/styles.xml",)]
)
def test_ac3_docx_whose_text_is_missing_is_corrupt(links: tuple[str, ...]) -> None:
    with pytest.raises(Unreadable) as caught:
        read_docx(with_links("_rels/.rels", *links))
    assert caught.value.reason == "corrupt"


def test_ac3_damaged_docx_is_corrupt() -> None:
    good = docx_with_body(paragraph("x" * 100))
    # The first byte of what is compressed, which the directory of the archive does not show.
    start = good.index(b"word/document.xml") + len(b"word/document.xml")
    damaged = good[:start] + b"\xff" + good[start + 1 :]
    for data in (damaged, with_parts(good, {"word/document.xml": b"<w:document>"})):
        with pytest.raises(Unreadable) as caught:
            read_docx(data)
        assert caught.value.reason == "corrupt"
