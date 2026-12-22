"""Tables of TASK-001-23, printed at the end of the session. They never quote a reply (AC-18)."""

from collections.abc import Callable, Sequence

import pytest

type FormatLines = Callable[[], list[str]]


def align(rows: Sequence[Sequence[str]]) -> list[str]:
    """Return one line for each row, with columns of equal width."""
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    return [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]


class SummaryTable:
    """A pytest plugin with one table; what has run is also shown after an interruption."""

    def __init__(self, title: str, format_lines: FormatLines) -> None:
        self._title = title
        self._format_lines = format_lines

    def pytest_terminal_summary(self, terminalreporter: pytest.TerminalReporter) -> None:
        terminalreporter.section(self._title)
        for line in self._format_lines():
            terminalreporter.write_line(line)
