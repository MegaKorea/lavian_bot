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
    by_line = file_format in (DocumentFormat.DOCX, DocumentFormat.XLSX)
    boundaries = _ENDS_BY_LINE if by_line else _ENDS_BY_SENTENCE
    start = 0
    while len(text) - start > MAX_PASSAGE_CHARS:
        end = _find_end(text, start, boundaries)
        yield text[start:end]
        start = _find_overlap(text, end, file_format)
    yield text[start:]


def _find_end(text: str, start: int, boundaries: tuple[re.Pattern[str], ...]) -> int:
    limit = start + MAX_PASSAGE_CHARS
    # A better boundary further back would make a short passage, and might not even get past
    # the overlap.
    earliest = start + MAX_PASSAGE_CHARS // 2
    for boundary in boundaries:
        if ends := [match.end() for match in boundary.finditer(text, earliest, limit)]:
            return ends[-1]
    return limit


def _find_overlap(text: str, end: int, file_format: DocumentFormat) -> int:
    """Return where the next passage starts, at most `OVERLAP_CHARS` before `end`."""
    earliest = end - OVERLAP_CHARS
    # The end of a row, without the cells that say whose row it is, would mislead the reader.
    whole_rows = file_format == DocumentFormat.XLSX and text[end - 1] == "\n"
    for boundary in (_LINE,) if whole_rows else (_LINE, _CELL, _SPACE):
        if match := boundary.search(text, earliest - 1, end - 1):
            return match.end()
    return end if whole_rows else earliest
