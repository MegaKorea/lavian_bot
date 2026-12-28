"""What the function that reads a format returns or raises, inside the child process.

Strings stand for the values of `PlaceKind` and `RejectReason`: `lavian.knowledge.types` would load
the database models, which the child must not do. `reader.py` turns them into the enums.
"""

import zipfile
import zlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final, Literal, NamedTuple

Kind = Literal["page", "section", "sheet", "quote"]
Reason = Literal[
    "wrong_format", "too_large", "encrypted", "corrupt", "no_text", "encoding", "too_long"
]

QUOTE_CHARS: Final = 60

# What the libraries raise for a DOCX or XLSX file with damaged data. The parsers of XML that they
# use derive their errors from `SyntaxError`.
DAMAGED_ARCHIVE: Final = (zipfile.BadZipFile, zlib.error, SyntaxError)


class Unreadable(Exception):  # noqa: N818
    """The file has a fault that the reader knows, such as a password or a missing end.

    Any other error may be a mistake in the reader. The file then counts as `corrupt` too, but the
    worker logs the class of the error.
    """

    def __init__(self, reason: Reason) -> None:
        super().__init__(reason)
        self.reason = reason


class Section(NamedTuple):
    """A part of a document, in the order of the document."""

    # None only in plain text files.
    place: tuple[Kind, str] | None
    # With its heading, so that no text is lost.
    text: str


@dataclass(frozen=True)
class Content:
    """The text of a file as it was found; `child.py` cleans it and checks its length."""

    sections: Sequence[Section]
    # Pages, sheets or sections; None if there is nothing to count.
    unit_count: int | None = None
    # Pages, counted from 1 and in ascending order, whose text is only in a picture.
    image_pages: Sequence[int] = ()


def quote(text: str) -> tuple[Kind, str]:
    """Return the place of a text that is under no heading: its own beginning."""
    # That many words are enough, and the text may have millions.
    return "quote", " ".join(text.split(maxsplit=QUOTE_CHARS))[:QUOTE_CHARS]


def sections_by_heading(lines: Iterable[tuple[str, str]]) -> Content:
    """Start a section at each line that has a title. The document may begin without one."""
    parts: list[tuple[str, list[str]]] = [("", [])]
    for title, line in lines:
        if title.strip():
            parts.append((title, []))
        parts[-1][1].append(line)

    sections = []
    for title, part in parts:
        text = "\n".join(part)
        sections.append(Section(("section", title) if title else quote(text), text))
    return Content(sections, unit_count=len(parts) - 1 or None)
