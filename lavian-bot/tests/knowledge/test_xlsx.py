"""Reading XLSX files: the names of the columns, readable values, and sheets of a wrong size."""

from datetime import date, datetime, time, timedelta

import openpyxl
import pytest

from lavian.knowledge.parsing import xlsx
from lavian.knowledge.parsing.types import Unreadable
from lavian.knowledge.parsing.xlsx import read_xlsx
from tests.knowledge.files import part_of, saved_workbook, with_parts, xlsx_file

SHEET = "xl/worksheets/sheet1.xml"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def text_of(*rows: list[object]) -> str:
    [(_, text)] = read_xlsx(xlsx_file(S=list(rows))).sections
    return text


def sheet_xml(rows: str, before: str = "") -> bytes:
    """Return a workbook whose sheet has this XML, for what openpyxl cannot write."""
    xml = f'<worksheet xmlns="{MAIN}">{before}<sheetData>{rows}</sheetData></worksheet>'
    return with_parts(xlsx_file(S=[]), {SHEET: xml.encode()})


def with_shared_strings(xml: str) -> bytes:
    """Return a workbook whose only cell shows the second of these strings."""
    data = sheet_xml('<row r="1"><c r="A1" t="s"><v>1</v></c></row>')
    types = part_of(data, "[Content_Types].xml").decode()
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"
    entry = f'<Override PartName="/xl/sharedStrings.xml" ContentType="{kind}"/></Types>'
    types = types.replace("</Types>", entry)
    parts = {"[Content_Types].xml": types, "xl/sharedStrings.xml": xml}
    return with_parts(data, {name: part.encode() for name, part in parts.items()})


def shown(value: object, number_format: str) -> str:
    workbook = openpyxl.Workbook()
    workbook.active["A1"] = value
    workbook.active["A1"].number_format = number_format
    [(_, text)] = read_xlsx(saved_workbook(workbook)).sections
    return text


def reason_for(data: bytes) -> str:
    with pytest.raises(Unreadable) as caught:
        read_xlsx(data)
    return caught.value.reason


# --- Sheets and columns ---


def test_ac7_xlsx_sheets_with_column_names() -> None:
    data = xlsx_file(
        **{
            "Phụ cấp": [["Loại", "Mức"], ["Ăn trưa", 50], ["Xăng", 30]],
            "Ca làm": [["Ca", "Giờ"], ["Sáng", "8-12"]],
        }
    )
    content = read_xlsx(data)
    assert content.sections == [
        (("sheet", "Phụ cấp"), "Loại | Mức\nLoại: Ăn trưa | Mức: 50\nLoại: Xăng | Mức: 30"),
        (("sheet", "Ca làm"), "Ca | Giờ\nCa: Sáng | Giờ: 8-12"),
    ]
    assert content.unit_count == 2


def test_xlsx_names_of_columns_may_follow_the_name_of_the_table() -> None:
    text = text_of(["Bảng phụ cấp"], [], ["Loại", "Mức"], ["Ăn trưa", 50])
    assert text == "Bảng phụ cấp\nLoại | Mức\nLoại: Ăn trưa | Mức: 50"


@pytest.mark.parametrize(
    ("value", "text"), [(2027, "2027"), (date(2027, 1, 2), "2027-01-02"), (True, "TRUE")]
)
def test_xlsx_first_row_that_is_not_all_text_has_no_names(value: object, text: str) -> None:
    rows = text_of(["Tháng", value], ["Một", "Hai"], ["Ba", 4])
    assert rows == f"Tháng | {text}\nMột | Hai\nBa | 4"


def test_xlsx_empty_cells_and_columns_without_a_name() -> None:
    text = text_of([None, "Tên", " ", "Tuổi"], ["x", "An", None, 30], [None, None, 7], [None] * 4)
    assert text == "Tên | Tuổi\nx | Tên: An | Tuổi: 30\n7"


def test_xlsx_without_names_keeps_the_place_of_empty_cells() -> None:
    """Otherwise 50 would seem to belong to 2025."""
    text = text_of([None, None, 2025, 2026], [None, "Lương", None, 50], [None, "Thưởng", " ", 7])
    # No cell of the first column has a value. `child.py` strips the first line.
    assert text == " | 2025 | 2026\nLương |  | 50\nThưởng |  | 7"
    assert text_of([1, 2], [None, 3]) == "1 | 2\n | 3"


def test_xlsx_value_far_to_the_right_adds_few_separators() -> None:
    gap = [None] * 40
    far = [None] * 5_000
    assert text_of([1, *gap, 2]) == "1" + " | " * 41 + "2"
    assert text_of([1, *gap, None, 2]) == "1" + " | " * 41 + "2"
    assert text_of([1, 2], [*far, 3]) == "1 | 2\n" + " | " * 41 + "3"


def test_xlsx_with_names_does_not_keep_empty_cells() -> None:
    text = text_of([None, None, "Bảng"], ["Tên", None, "Mức"], [None, None, 5], ["An", None, 6])
    assert text == "Bảng\nTên | Mức\nMức: 5\nTên: An | Mức: 6"


def test_xlsx_hidden_sheets_are_left_out() -> None:
    workbook = openpyxl.Workbook()
    workbook.active["A1"] = "thấy"
    for state in ("hidden", "veryHidden"):
        sheet = workbook.create_sheet(state)
        sheet["A1"] = "lương"
        sheet.sheet_state = state
    content = read_xlsx(saved_workbook(workbook))
    assert content.sections == [(("sheet", "Sheet"), "thấy")]
    assert content.unit_count == 1


# --- Values ---


def test_xlsx_calculated_values_instead_of_formulas() -> None:
    cells = '<c r="A1"><f>1+1</f><v>2</v></c><c r="B1" t="str"><f>A2</f><v>chữ</v></c>'
    [(_, text)] = read_xlsx(sheet_xml(f'<row r="1">{cells}</row>')).sections
    assert text == "2 | chữ"


@pytest.mark.parametrize(
    ("value", "number_format", "text"),
    [
        (0.07, "0%", "7%"),
        (0.125, "0.00%", "12.5%"),
        (1, "0%", "100%"),
        (5, '0"%"', "5"),
        (5, r"0\%", "5"),
        (12_000_000, "#,##0", "12000000"),
        (date(2027, 1, 2), "dd/mm/yyyy", "2027-01-02"),
        (datetime(2027, 1, 2, 8, 30), "dd/mm/yyyy hh:mm", "2027-01-02 08:30"),
        (time(8, 30), "hh:mm", "08:30:00"),
        (timedelta(hours=2), "[h]:mm", "2:00:00"),
        (False, "General", "FALSE"),
        ("  hai\n dòng ", "General", "hai dòng"),
    ],
)
def test_xlsx_values_are_readable(value: object, number_format: str, text: str) -> None:
    assert shown(value, number_format) == text


def test_xlsx_numbers_as_excel_writes_them() -> None:
    numbers = ("0.30000000000000004", "12000000.0", "1.2E7", "1234567890123456")
    cells = "".join(f"<c><v>{number}</v></c>" for number in numbers)
    [(_, text)] = read_xlsx(sheet_xml(f'<row r="1">{cells}</row>')).sections
    assert text == "0.3 | 12000000 | 12000000 | 1234567890123456"


def test_xlsx_shared_strings() -> None:
    """Excel keeps the texts in a part of their own, which openpyxl does not write."""
    strings = "<si><t>a</t></si><si><r><t>Ăn </t></r><r><t>trưa</t></r></si>"
    data = with_shared_strings(f'<sst xmlns="{MAIN}">{strings}</sst>')
    assert read_xlsx(data).sections[0].text == "Ăn trưa"


# --- Size ---


def test_xlsx_size_that_the_file_claims_is_ignored() -> None:
    rows = "".join(f'<row r="{r}"><c r="A{r}"><v>{r}</v></c></row>' for r in (1, 3))
    for claimed in ("A1", "A1:XFD1048576"):
        data = sheet_xml(rows, f'<dimension ref="{claimed}"/>')
        assert [text for _, text in read_xlsx(data).sections] == ["1\n3"]


def test_ac3_xlsx_row_that_no_sheet_can_have() -> None:
    row = '<row r="{0}"><c r="A{0}"><v>1</v></c></row>'
    assert read_xlsx(sheet_xml(row.format(1_048_576))).sections[0].text == "1"
    assert reason_for(sheet_xml(row.format(10**12))) == "corrupt"


def test_ac3_xlsx_with_too_many_cells(monkeypatch: pytest.MonkeyPatch) -> None:
    assert xlsx.MAX_CELLS == 1_000_000
    monkeypatch.setattr(xlsx, "MAX_CELLS", 6)
    rows = [[1, None, 2]]
    assert read_xlsx(xlsx_file(A=rows * 2, B=rows)).unit_count == 2
    assert reason_for(xlsx_file(A=rows * 2, B=[*rows, [3]])) == "too_long"


def test_ac3_xlsx_stops_before_long_names_fill_the_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(xlsx, "MAX_CHARS", 1_000)
    names = ["a" * 100, "b" * 100]
    assert reason_for(xlsx_file(S=[names, *[[1, 2]] * 20])) == "too_long"


# --- Files that are damaged ---


def test_ac3_xlsx_without_the_data_of_a_sheet_is_corrupt() -> None:
    data = xlsx_file(A=[[1]], B=[[2]], C=[[3]])
    assert reason_for(with_parts(data, {}, without="xl/worksheets/sheet2.xml")) == "corrupt"


def test_ac3_damaged_xlsx_is_corrupt() -> None:
    good = xlsx_file(S=[["x" * 100]])
    start = good.index(SHEET.encode()) + len(SHEET)
    damaged = good[:start] + b"\xff" + good[start + 1 :]
    assert reason_for(damaged) == "corrupt"
    assert reason_for(sheet_xml("<row>")) == "corrupt"
