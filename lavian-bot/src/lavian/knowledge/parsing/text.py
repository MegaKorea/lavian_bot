"""Reads TXT and MD files."""

import codecs
import re
from typing import Final

from lavian.knowledge.parsing.types import Content, Section, Unreadable, quote

# After four spaces it would be code.
_HEADING: Final = re.compile(r" {0,3}#{1,6}[ \t]+(.+)")
_CODE_FENCE: Final = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")


def read_txt(data: bytes) -> Content:
    return Content([Section(None, _decode(data))])


def read_md(data: bytes) -> Content:
    """Start a section at each `#` heading. The document may begin without one."""
    parts: list[tuple[str, list[str]]] = [("", [])]
    fence = ""
    for line in _decode(data).splitlines():
        if marks := _CODE_FENCE.match(line):
            fence = _next_fence(fence, *marks.groups())
        # In a block of code, "#" starts a comment.
        elif not fence and (title := _title(line)):
            parts.append((title, []))
        parts[-1][1].append(line)

    sections = []
    for title, lines in parts:
        text = "\n".join(lines)
        sections.append(Section(("section", title) if title else quote(text), text))
    return Content(sections, unit_count=len(parts) - 1 or None)


def _title(line: str) -> str:
    """Return the title in "## Title" or "## Title ##"; empty for any other line."""
    heading = _HEADING.match(line)
    title = heading[1].strip() if heading else ""
    before, _, last_word = title.rpartition(" ")
    return title if last_word.strip("#") else before.rstrip()


def _next_fence(opened: str, fence: str, rest: str) -> str:
    """Return what fences the code after this line, given what did before; empty for no code."""
    if opened:
        return "" if fence.startswith(opened) and not rest.strip() else opened
    # "```code```" on one line does not start a block.
    return "" if fence.startswith("`") and "`" in rest else fence


def _decode(data: bytes) -> str:
    """Decode UTF-8, or UTF-16 with its mark. A wrong guess would let garbled text in."""
    is_utf16 = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    try:
        text = data.decode("utf-16" if is_utf16 else "utf-8-sig")
    except UnicodeDecodeError:
        raise Unreadable("encoding") from None
    # Never part of a text, but UTF-32, and UTF-16 without its mark, seem to be full of it.
    if "\0" in text:
        raise Unreadable("encoding")
    return text
