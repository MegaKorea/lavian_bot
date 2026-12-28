"""Reads DOCX files.

Reads only the text and the styles, and walks through their XML itself. python-docx would load every
part, and refuse a document with a link to a picture that is gone, which Word opens. Its objects
leave out what is in content controls and in tracked insertions, repeat merged cells, and take
quadratic time for a table.
"""

import io
import posixpath
import re
import unicodedata
import zipfile
from collections.abc import Iterable, Iterator
from typing import Any, Final

from docx.oxml import parse_xml
from docx.oxml.ns import qn

from lavian.knowledge.parsing.types import (
    DAMAGED_ARCHIVE,
    Content,
    Unreadable,
    sections_by_heading,
)

# An element of lxml, which has no types.
type _Element = Any
# Each style, by its ID, followed by those that it is based on.
type _Styles = dict[str, list[_Element]]


def _path(*tags: str) -> str:
    return "/".join(map(qn, tags))


_PARAGRAPH: Final = qn("w:p")
_TABLE: Final = qn("w:tbl")
_ROW: Final = qn("w:tr")
_CELL: Final = qn("w:tc")
_RUN: Final = qn("w:r")
_TEXT: Final = qn("w:t")
_SPACES: Final = {
    qn("w:tab"): "\t",
    qn("w:br"): "\n",
    qn("w:cr"): "\n",
    qn("w:noBreakHyphen"): "-",
}
_SKIPPED: Final = {
    # Its tab stops have the same tag as a tab.
    qn("w:pPr"),
    # The old place of a text that was moved. It is also at the new one.
    qn("w:moveFrom"),
    # A copy of a text box for old versions of Word.
    "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback",
}

_VALUE: Final = qn("w:val")
_NAME: Final = qn("w:name")
_BASED_ON: Final = qn("w:basedOn")
_OUTLINE_LEVEL: Final = _path("w:pPr", "w:outlineLvl")
_BODY_LEVEL: Final = "9"
_BOLD: Final = _path("w:rPr", "w:b")
_VERTICAL_MERGE: Final = _path("w:tcPr", "w:vMerge")

_PARAGRAPH_STYLE: Final = _path("w:pPr", "w:pStyle")
_RUN_STYLE: Final = _path("w:rPr", "w:rStyle")

# More than Word allows. Also ends a circle of styles that are based on each other.
_MAX_STYLE_DEPTH: Final = 20

_MAX_TITLE_CHARS: Final = 120
_NUMBERED: Final = re.compile(
    r"(?:điều|chương|mục|phần|article|section|pasal|bab)\s+(?:\d+(?:\.\d+)*[a-zđ]?|[ivxlc]+)\b",
    re.IGNORECASE,
)


def read_docx(data: bytes) -> Content:
    """Start a section at each heading or, in a document without any, at what looks like one."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            main_part = _related_part(archive, "", "officeDocument")
            if not main_part:
                raise Unreadable("corrupt")
            body = _read_part(archive, main_part).find(qn("w:body"))
            styles_part = _related_part(archive, main_part, "styles")
            styles = _read_styles(_read_part(archive, styles_part)) if styles_part else {}
    except DAMAGED_ARCHIVE:
        raise Unreadable("corrupt") from None
    if body is None:
        raise Unreadable("corrupt")

    # Lines with their paragraph; the rows of a table have none.
    lines: list[tuple[_Element | None, str]] = []
    for block in _nearest(body, _PARAGRAPH, _TABLE):
        if block.tag == _TABLE:
            lines += [(None, row) for row in _rows(block)]
        else:
            lines.append((block, _text(block)))

    for find_title in (_marked_title, _apparent_title):
        content = sections_by_heading(
            ("" if paragraph is None else find_title(paragraph, text, styles), text)
            for paragraph, text in lines
        )
        if content.unit_count:
            break
    return content


# --- Parts of the archive ---


def _related_part(archive: zipfile.ZipFile, source: str, kind: str) -> str:
    """Return the name of the part of this kind that belongs to the source; empty if none does.

    The source is a part, or empty for the archive itself. The names of the parts are only a habit.
    """
    folder, name = posixpath.split(source)
    parts = set(archive.namelist())
    index = posixpath.join(folder, "_rels", f"{name}.rels")
    if index not in parts:
        return ""
    for link in _read_part(archive, index).iterchildren("{*}Relationship"):
        # From the folder of the source, unless it starts with "/".
        target = posixpath.join("/", folder, link.get("Target", ""))
        part = posixpath.normpath(target).lstrip("/")
        if link.get("Type", "").endswith(f"/{kind}") and part in parts:
            return part
    return ""


def _read_part(archive: zipfile.ZipFile, name: str) -> _Element:
    # This parser neither expands nor fetches entities.
    return parse_xml(archive.read(name))


# --- Text ---


def _nearest(parent: _Element, *tags: str) -> Iterator[_Element]:
    """Yield the elements with these tags, also those in content controls, but not nested ones."""
    for child in parent:
        if child.tag in tags:
            yield child
        elif child.tag not in _SKIPPED:
            yield from _nearest(child, *tags)


def _text(paragraph: _Element) -> str:
    return unicodedata.normalize("NFC", "".join(_pieces(paragraph)))


def _pieces(parent: _Element) -> Iterator[str]:
    for child in parent:
        if child.tag == _TEXT:
            yield child.text or ""
        elif child.tag in _SPACES:
            yield _SPACES[child.tag]
        elif child.tag == _PARAGRAPH:  # in a text box
            yield from ("\n", *_pieces(child), "\n")
        elif child.tag not in _SKIPPED:
            yield from _pieces(child)


def _rows(table: _Element) -> Iterator[str]:
    """Write each row on a line. An empty cell stays, to keep the others in their columns."""
    for row in _nearest(table, _ROW):
        cells = [_cell_text(cell) for cell in _nearest(row, _CELL)]
        if any(cells):
            yield " | ".join(cells)


def _cell_text(cell: _Element) -> str:
    merge = cell.find(_VERTICAL_MERGE)
    if merge is not None and merge.get(_VALUE) != "restart":
        return ""  # belongs to the cell above
    lines: list[str] = []
    for block in _nearest(cell, _PARAGRAPH, _TABLE):
        lines += _rows(block) if block.tag == _TABLE else [_text(block)]
    return " ".join(" ".join(lines).split())


# --- Headings ---


def _read_styles(root: _Element) -> _Styles:
    by_id = {style.get(qn("w:styleId")): style for style in root.iterchildren(qn("w:style"))}
    styles: _Styles = {}
    for style_id, style in by_id.items():
        chain = styles[style_id] = [style]
        while len(chain) < _MAX_STYLE_DEPTH:
            base = by_id.get(_value(chain[-1], _BASED_ON))
            if base is None:
                break
            chain.append(base)
    return styles


def _styles_of(element: _Element, path: str, styles: _Styles) -> list[_Element]:
    style_id = _value(element, path)
    return [] if style_id is None else styles.get(style_id, [])


def _value(element: _Element, path: str) -> str | None:
    found = element.find(path)
    return None if found is None else found.get(_VALUE)


def _marked_title(paragraph: _Element, text: str, styles: _Styles) -> str:
    """Return the text if Word shows the paragraph in the outline of the document."""
    for element in (paragraph, *_styles_of(paragraph, _PARAGRAPH_STYLE, styles)):
        if level := _value(element, _OUTLINE_LEVEL):
            return "" if level == _BODY_LEVEL else text
        if (_value(element, _NAME) or "").lower().startswith("heading "):
            return text
    return ""


def _apparent_title(paragraph: _Element, text: str, styles: _Styles) -> str:
    """Return the line if it is numbered like an article, or if it is short and all bold."""
    line = " ".join(text.split())
    is_short = len(line) <= _MAX_TITLE_CHARS
    if number := _NUMBERED.match(line):
        rest = line[number.end() :].lstrip()
        # "Điều 5 của Luật này" and "Điều 5, Điều 6" only refer to an article.
        if not rest[:1].islower() and not rest.startswith((",", ";")):
            # Without this title, the text would seem to belong to the article before.
            return line if is_short else number[0]
    return line if is_short and _is_bold(paragraph, styles) else ""


def _is_bold(paragraph: _Element, styles: _Styles) -> bool:
    runs = [run for run in paragraph.iter(_RUN) if _text(run).strip()]
    inherited = _styles_of(paragraph, _PARAGRAPH_STYLE, styles)
    return all(_says_bold([run, *_styles_of(run, _RUN_STYLE, styles), *inherited]) for run in runs)


def _says_bold(elements: Iterable[_Element]) -> bool:
    """Return what the first of these elements that mentions it says."""
    for element in elements:
        bold = element.find(_BOLD)
        if bold is not None:
            return bold.get(_VALUE) not in {"0", "false", "off"}
    return False
