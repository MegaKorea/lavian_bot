"""The program of the child process: reads one file from stdin and answers on stdout (ADR-014).

The answer is JSON: the content, the reason why the file cannot be used (a string), or the class of
an error that nobody expected. The file may be made to harm its reader. So this process has limits,
gets no secrets, and must not import what loads them: the settings, the database, LiteLLM.

To add a format, write a function that turns the bytes into `Content` or raises `Unreadable`, and
name it in `READERS`.
"""

import importlib
import json
import sys
import unicodedata
from collections.abc import Callable
from typing import Final

from lavian.knowledge.parsing.detection import check_content
from lavian.knowledge.parsing.types import Content, Kind, Unreadable, quote

# "module:function" for each `DocumentFormat`. Only the module of the given format is loaded.
READERS: Final[dict[str, str]] = {
    "pdf": "lavian.knowledge.parsing.pdf:read_pdf",
    "docx": "lavian.knowledge.parsing.docx:read_docx",
    "xlsx": "lavian.knowledge.parsing.xlsx:read_xlsx",
    "txt": "lavian.knowledge.parsing.text:read_txt",
    "md": "lavian.knowledge.parsing.text:read_md",
}

# About 1,000 pages.
MAX_CHARS: Final = 3_000_000
# The size of the column in the database.
MAX_PLACE_CHARS: Final = 200


def main() -> None:
    """Take the format, the memory in MB and the CPU seconds from the command line."""
    file_format, memory_mb, cpu_seconds = sys.argv[1:]
    _limit_resources(int(memory_mb), int(cpu_seconds))
    sys.stdout.buffer.write(_answer(sys.stdin.buffer.read(), file_format))


def _limit_resources(memory_mb: int, cpu_seconds: int) -> None:
    """Set limits on Linux. Windows has none, and is only used for development."""
    if sys.platform == "linux":
        import resource

        memory = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
        # Ends this process if the worker, which would have done that, is killed.
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        # A crash must not leave the memory, and so the document, in a file.
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _answer(data: bytes, file_format: str) -> bytes:
    answer: object
    try:
        check_content(data, file_format)
        return _encode(_cleaned(_load_reader(file_format)(data)))
    except Unreadable as error:
        answer = error.reason
    except ImportError:
        # A library is missing. The file is not to blame, so this process fails instead.
        raise
    except Exception as error:
        # Never its message, which may quote the file.
        answer = {"error_type": type(error).__name__}
    # Not before the error and what it refers to are gone: it may be a `MemoryError`.
    return _encode(answer)


def _load_reader(file_format: str) -> Callable[[bytes], Content]:
    module_name, _, function_name = READERS[file_format].partition(":")
    reader: Callable[[bytes], Content] = getattr(
        importlib.import_module(module_name), function_name
    )
    return reader


def _cleaned(content: Content) -> dict[str, object]:
    """Return the content for the answer, without the parts that have no text."""
    sections = []
    for place, raw_text in content.sections:
        if text := _clean(raw_text).strip():
            sections.append((_place(*place, text) if place else None, text))
    if not sections:
        raise Unreadable("no_text")
    if sum(len(text) for _, text in sections) > MAX_CHARS:
        raise Unreadable("too_long")
    return {
        "sections": sections,
        "unit_count": content.unit_count,
        "image_pages": content.image_pages,
    }


def _place(kind: Kind, value: str, text: str) -> dict[str, str]:
    value = " ".join(_clean(value).split())[:MAX_PLACE_CHARS]
    if not value:  # a heading that has only invisible characters
        kind, value = quote(text)
    return {"kind": kind, "value": value}


def _clean(text: str) -> str:
    """Normalise to NFC, with one kind of line break and without invisible characters."""
    text = "\n".join(text.splitlines())
    for char in set(text) - {"\n", "\t"}:
        if unicodedata.category(char) in {"Cc", "Cf", "Cs"}:
            text = text.replace(char, "")
    return unicodedata.normalize("NFC", text)


def _encode(answer: object) -> bytes:
    return json.dumps(answer, ensure_ascii=False).encode()
