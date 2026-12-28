"""Cutting the text of a document into passages, the pieces that a search finds (AC-7)."""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Final

from lavian.knowledge.parsing.reader import ParsedDocument
from lavian.knowledge.parsing.types import quote
from lavian.knowledge.types import DocumentFormat, Place, PlaceKind

MAX_PASSAGE_CHARS: Final = 1200
# Repeated from the end of the passage before, within the same page, section or sheet.
OVERLAP_CHARS: Final = 150

_BLANK_LINE: Final = re.compile(r"\n\s*\n")
_LINE: Final = re.compile(r"\n")
# Between the cells of a table, as the readers of DOCX and XLSX write them.
_CELL: Final = re.compile(r" \| ")
# Not after a digit: "Điều 5. Nghỉ phép" is one sentence.
_SENTENCE: Final = re.compile(r"(?<!\d)[.!?…][\"'\u201d\u2019»)\]]*\s")
_SPACE: Final = re.compile(r"\s")

# Where a passage may end, best first. In DOCX and XLSX files a line is a whole paragraph or a
# whole row. In the others it may end in the middle of a sentence.
_LINES_ARE_WHOLE: Final = (DocumentFormat.DOCX, DocumentFormat.XLSX)
_ENDS_BY_LINE: Final = (_LINE, _CELL, _SENTENCE, _SPACE)
_ENDS_BY_SENTENCE: Final = (_BLANK_LINE, _SENTENCE, _LINE, _SPACE)


@dataclass(frozen=True)
class PassageText:
    """A passage that is not stored yet."""

    # None for plain text files.
    place: Place | None
    content: str = field(repr=False)


def split_document(document: ParsedDocument, file_format: DocumentFormat) -> list[PassageText]:
    """Return the passages in the order of the document. None spans two pages or sections."""
    return [
        PassageText(_place_of(content, place), content)
        for place, text in document.sections
        for part in _split(text, file_format)
        if (content := part.strip())
    ]


def text_to_embed(title: str, passage: PassageText) -> str:
    """Return the passage below the names of its document and section, which it may not repeat."""
    place = passage.place
    named = place is not None and place.kind in (PlaceKind.SECTION, PlaceKind.SHEET)
    return "\n".join([title, *([place.value] if place and named else []), passage.content])


def _place_of(content: str, section: Place | None) -> Place | None:
    if section is None or section.kind != PlaceKind.QUOTE:
        return section
    # The reader quoted the beginning of the section, which only the first passage has.
    _, words = quote(content)
    return Place(PlaceKind.QUOTE, words)


def _split(text: str, file_format: DocumentFormat) -> Iterator[str]:
    start = 0
    while len(text) - start > MAX_PASSAGE_CHARS:
        end = _find_end(text, start, file_format)
        yield text[start:end]
        start = _find_next_start(text, end, file_format)
    yield text[start:]


def _find_end(text: str, start: int, file_format: DocumentFormat) -> int:
    # One more, because every boundary ends with a space or line break, which is not kept.
    limit = start + MAX_PASSAGE_CHARS + 1
    # An end further back would make a short passage, and might not even get past the overlap.
    earliest = start + MAX_PASSAGE_CHARS // 2
    boundaries = _ENDS_BY_SENTENCE
    if file_format in _LINES_ARE_WHOLE:
        boundaries = _ENDS_BY_LINE
        line_end = text.rfind("\n", start, limit) + 1
        # A short passage is better than a row in two parts, if the row can be kept whole at all.
        if (
            line_end
            and len(next_line := _line_at(text, line_end)) <= MAX_PASSAGE_CHARS
            and _is_row(next_line, file_format)
        ):
            return line_end
    for boundary in boundaries:
        if ends := [match.end() for match in boundary.finditer(text, earliest, limit)]:
            return ends[-1]
    return limit - 1


def _find_next_start(text: str, end: int, file_format: DocumentFormat) -> int:
    """Return where the next passage starts, at most `OVERLAP_CHARS` before `end`."""
    # Lines are looked at only where one ends. A text without line breaks is a single line, and to
    # go through it for every passage would take too long.
    after_line = text[end - 1] == "\n"
    # The end of a row, without the cells that say whose row it is, would mislead the reader.
    whole_rows = after_line and _is_row(
        text[text.rfind("\n", 0, end - 1) + 1 : end - 1], file_format
    )
    start = end if whole_rows else end - OVERLAP_CHARS
    for boundary in (_LINE,) if whole_rows else (_LINE, _CELL, _SPACE):
        if match := boundary.search(text, max(0, end - OVERLAP_CHARS - 1), end - 1):
            start = match.end()
            break
    # Repeating something must not be why the next row is cut in two.
    if (
        after_line
        and _is_row(next_line := _line_at(text, end), file_format)
        and end + len(next_line) - start > MAX_PASSAGE_CHARS
    ):
        return end
    return start


def _line_at(text: str, start: int) -> str:
    end = text.find("\n", start)
    return text[start:] if end < 0 else text[start:end]


def _is_row(line: str, file_format: DocumentFormat) -> bool:
    """Tell whether the line is a row of a table, as the readers of DOCX and XLSX write it."""
    return file_format == DocumentFormat.XLSX or (
        file_format == DocumentFormat.DOCX and _CELL.search(line) is not None
    )
