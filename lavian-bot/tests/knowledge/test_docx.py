"""Reading DOCX files: headings, tables, and text that python-docx itself would leave out."""

import docx
import pytest
from docx.document import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import parse_xml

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
        "Article 2 Leave",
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
    assert text.strip() == "ngang | 2\ndọc | 4 | 5\n | 7 | 8"


def test_docx_cell_that_belongs_to_the_one_above_is_not_read_again() -> None:
    cell = "<w:tc><w:tcPr><w:vMerge{}/></w:tcPr>" + paragraph("dọc") + "</w:tc>"
    rows = [cell.format(value) for value in (' w:val="restart"', "", ' w:val="continue"')]
    table = "".join(f"<w:tr>{row}<w:tc>{paragraph('x')}</w:tc></w:tr>" for row in rows)
    assert text_of(f"<w:tbl>{table}</w:tbl>") == "dọc | x\n | x\n | x"


def test_docx_table_in_a_cell() -> None:
    inner = (
        f"<w:tbl><w:tr><w:tc>{paragraph('b')}</w:tc><w:tc>{paragraph('c')}</w:tc></w:tr></w:tbl>"
    )
    table = f"<w:tbl><w:tr><w:tc>{paragraph('a')}{inner}{paragraph('d')}</w:tc></w:tr></w:tbl>"
    assert text_of(table) == "a b | c d"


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


def test_docx_text_box_is_read_once() -> None:
    box = f"<w:txbxContent>{paragraph('hộp')}</w:txbxContent>"
    compatibility = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    both = (
        f'<mc:AlternateContent xmlns:mc="{compatibility}">'
        f"<mc:Choice>{box}</mc:Choice><mc:Fallback>{box}</mc:Fallback></mc:AlternateContent>"
    )
    xml = f"<w:p><w:r><w:t>a</w:t></w:r><w:r>{both}</w:r><w:r><w:t>b</w:t></w:r></w:p>"
    assert text_of(xml) == "a\nhộp\nb"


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
