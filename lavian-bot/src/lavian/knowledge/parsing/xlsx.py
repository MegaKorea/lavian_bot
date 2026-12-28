"""Reads XLSX files."""

import io
import re
from collections.abc import Iterator
from datetime import datetime, time
from functools import lru_cache
from typing import Any, Final

from openpyxl.reader.excel import ExcelReader

from lavian.knowledge.parsing.child import MAX_CHARS
from lavian.knowledge.parsing.types import DAMAGED_ARCHIVE, Content, Section, Unreadable

MAX_CELLS: Final = 1_000_000
# No sheet of Excel has more.
MAX_ROWS: Final = 1_048_576

_SEPARATOR: Final = " | "
# Empty cells in a row that keep their place; more than a table with a column for each day has. A
# single value far to the right would otherwise add thousands of separators to a line.
MAX_EMPTY_CELLS: Final = 40

# What a number format shows as it is, such as the "%" in `0"%"`.
_LITERAL: Final = re.compile(r'"[^"]*"|\\.')

# A cell of a read-only sheet. The class in the stubs is that of an ordinary sheet.
type _Cell = Any


def read_xlsx(data: bytes) -> Content:
    """Make a section of each sheet that Excel shows."""
    try:
        # What `load_workbook` uses. It also knows the sheets whose data is missing, which the
        # workbook leaves out.
        reader = ExcelReader(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        reader.read()
        if any(link.target not in reader.valid_files for _, link in reader.parser.find_sheets()):
            raise Unreadable("corrupt")
        sheets = [sheet for sheet in reader.wb.worksheets if sheet.sheet_state == "visible"]
        budget = _Budget()
        sections = [Section(("sheet", sheet.title), _text(sheet, budget)) for sheet in sheets]
    except DAMAGED_ARCHIVE:
        raise Unreadable("corrupt") from None
    return Content(sections, unit_count=len(sheets))


class _Budget:
    """Stops the reading when the whole file has too much content."""

    def __init__(self) -> None:
        self._cells = MAX_CELLS
        # `child.py` has the exact limit, after cleaning, which makes the text shorter.
        self._chars = 2 * MAX_CHARS

    def spend(self, cells: int, chars: int) -> None:
        self._cells -= cells
        self._chars -= chars
        if self._cells < 0 or self._chars < 0:
            raise Unreadable("too_long")


def _text(sheet: Any, budget: _Budget) -> str:
    """Write each row on a line, with the names of the columns if the sheet has them."""
    names: dict[int, str] = {}
    may_find_names = True
    # Each with its first column that has a value.
    lines: list[tuple[int, str]] = []
    for cells in _rows(sheet):
        texts = {cell.column: text for cell in cells if (text := _shown(cell))}
        if names:
            line = _SEPARATOR.join(
                f"{names[column]}: {text}" if column in names else text
                for column, text in texts.items()
            )
        elif may_find_names and len(texts) > 1:
            may_find_names = False
            if all(cell.data_type == "s" for cell in cells):
                names = texts
            line = _SEPARATOR.join(texts.values()) if names else _in_columns(texts)
        else:
            line = _in_columns(texts)
        budget.spend(len(cells), len(line))
        if texts:
            lines.append((min(texts), line))

    if not names:
        left = min((first for first, _ in lines), default=0)
        lines = [(first, _skip(first - left) + line) for first, line in lines]
    return "\n".join(line for _, line in lines)


def _in_columns(texts: dict[int, str]) -> str:
    """Join the values so that an empty cell between two of them keeps its place."""
    line = ""
    last = min(texts, default=0)
    for column, text in texts.items():
        line += _skip(column - last) + text
        last = column
    return line


def _skip(columns: int) -> str:
    return _SEPARATOR * min(columns, MAX_EMPTY_CELLS + 1)


def _rows(sheet: Any) -> Iterator[list[_Cell]]:
    """Yield the cells that have a value."""
    # The size in the file may be wrong: rows would be missing, or a million empty ones be added.
    sheet.reset_dimensions()
    for number, row in enumerate(sheet.iter_rows(), 1):
        if number > MAX_ROWS:
            raise Unreadable("corrupt")
        if cells := [cell for cell in row if cell.value is not None]:
            yield cells


def _shown(cell: _Cell) -> str:
    """Return the value on one line, readable without the format of the cell."""
    value = cell.value
    if isinstance(value, bool):
        return str(value).upper()
    # 15 digits are what Excel keeps. More would show 0.1 + 0.2 as 0.30000000000000004.
    if isinstance(value, int | float) and _is_percent(cell.number_format):
        return f"{value * 100:.15g}%"
    if isinstance(value, float):
        return f"{value:.15g}"
    if isinstance(value, datetime):
        is_day = value.time() == time()
        return value.date().isoformat() if is_day else value.isoformat(" ", "minutes")
    return " ".join(str(value).split())


@lru_cache
def _is_percent(number_format: str) -> bool:
    return "%" in _LITERAL.sub("", number_format)
