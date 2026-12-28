"""Reads PDF files."""

import io
from typing import Final

from pypdf import PageObject, PdfReader
from pypdf.errors import DependencyError, PdfReadError
from pypdf.generic import ArrayObject, DictionaryObject, NullObject

from lavian.knowledge.parsing.types import Content, Section, Unreadable

_END_MARK: Final = b"%%EOF"
# PDF viewers accept other bytes after the mark, but not more than this.
_END_MARK_WITHIN: Final = 1024

# A page with a picture and fewer letters is a scan. The letters come from the page number and from
# the mark of the scanner.
MIN_LETTERS: Final = 50


def read_pdf(data: bytes) -> Content:
    """Make a section of each page."""
    # pypdf reads what is left of a cut file, and says nothing about what is missing.
    if _END_MARK not in data.rstrip(b"\0\t\n\r ")[-_END_MARK_WITHIN:]:
        raise Unreadable("corrupt")
    # Or the version before the last change, if only that change is cut.
    if b" obj" in data[data.rindex(_END_MARK) :]:
        raise Unreadable("corrupt")
    reader = _open(data)
    # Also a file that opens without a password but may not be copied.
    if reader.is_encrypted:
        raise Unreadable("encrypted")

    sections: list[Section] = []
    image_pages: list[int] = []
    has_text = False
    try:
        if _leaves_out_pages(reader):
            raise Unreadable("corrupt")
        for number, page in enumerate(reader.pages, 1):
            text = page.extract_text()
            sections.append(Section(("page", str(number)), text))
            if _is_scan(page, text):
                image_pages.append(number)
            # A font that is lost gives only replacement characters.
            elif any(map(str.isalnum, text)):
                has_text = True
    except PdfReadError:
        raise Unreadable("corrupt") from None
    if not has_text:
        raise Unreadable("no_text")
    return Content(sections, len(sections), image_pages)


def _open(data: bytes) -> PdfReader:
    try:
        return PdfReader(io.BytesIO(data))
    except (DependencyError, NotImplementedError):
        # A cipher that needs another library, and a key instead of a password.
        raise Unreadable("encrypted") from None
    except PdfReadError:
        raise Unreadable("corrupt") from None


def _leaves_out_pages(reader: PdfReader) -> bool:
    """Tell whether pypdf skips a damaged page, which gives those after it the wrong numbers."""
    # First, because it also refuses a tree that is a circle or too large to walk through.
    found = len(reader.pages)
    root = reader.root_object["/Pages"].get_object()
    assert isinstance(root, DictionaryObject)
    count = root.get("/Count", NullObject()).get_object()
    if isinstance(count, int) and count > found:
        return True

    parents = [root]
    while parents:
        kids = parents.pop().get("/Kids", NullObject()).get_object()
        for kid in kids if isinstance(kids, ArrayObject) else ():
            node = kid.get_object()
            if not isinstance(node, DictionaryObject) or not node:
                return True
            kind = str(node["/Type"]) if "/Type" in node else ""
            if kind == "/Pages" or (not kind and "/Kids" in node):
                parents.append(node)
            elif kind not in ("/Page", ""):
                return True
    return False


def _is_scan(page: PageObject, text: str) -> bool:
    # Lists the pictures without decoding them.
    return sum(map(str.isalpha, text)) < MIN_LETTERS and len(page.images) > 0
