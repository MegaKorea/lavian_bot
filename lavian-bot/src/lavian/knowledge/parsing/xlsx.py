"""Reads XLSX files."""

import io
import re
from collections.abc import Iterator
from datetime import datetime, time
from functools import lru_cache
from typing import Any, Final

import openpyxl

from lavian.knowledge.parsing.child import MAX_CHARS
from lavian.knowledge.parsing.types import DAMAGED_ARCHIVE, Content, Section, Unreadable

MAX_CELLS: Final = 1_000_000
# No sheet of Excel has more.
MAX_ROWS: Final = 1_048_576

# What a number format shows as it is, such as the "%" in `0"%"`.
_LITERAL: Final = re.compile(r'"[^"]*"|\\.')

# A cell of a read-only sheet. The class in the stubs is that of an ordinary sheet.
type _Cell = Any


def read_xlsx(data: bytes) -> Content:
    """Make a section of each sheet that Excel shows."""
    try:
        workbook = openpyxl.load_workbook(
            io.BytesIO(data), read_only=True, data_only=True, keep_links=False
        )
        sheets = [sheet for sheet in workbook.worksheets if sheet.sheet_state == "visible"]
        budget = _Budget()
        sections = [
            Section(("sheet", sheet.title), "\n".join(_lines(sheet, budget))) for sheet in sheets
        ]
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


def _lines(sheet: Any, budget: _Budget) -> Iterator[str]:
    """Write each row on a line, with the names of the columns once these are known."""
    names: dict[int, str] = {}
    may_find_names = True
    for cells in _rows(sheet):
        texts = {cell.column: text for cell in cells if (text := _shown(cell))}
        line = " | ".join(
            f"{names[column]}: {text}" if column in names else text
            for column, text in texts.items()
        )
        budget.spend(len(cells), len(line))
        if line:
            yield line
        if may_find_names and len(texts) > 1:
            may_find_names = False
            if all(cell.data_type == "s" for cell in cells):
                names = texts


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
