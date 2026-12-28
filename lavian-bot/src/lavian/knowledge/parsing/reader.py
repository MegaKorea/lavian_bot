"""Reads an uploaded file in a child process, which a bad file may harm instead of the worker."""

import asyncio
import os
import signal
import sys
from asyncio.subprocess import DEVNULL, PIPE, Process
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Final

import structlog
from pydantic import AfterValidator, StringConstraints, TypeAdapter, ValidationError

import lavian
from lavian.core.config import Settings
from lavian.knowledge.parsing.child import MAX_CHARS, MAX_PLACE_CHARS
from lavian.knowledge.parsing.types import Reason
from lavian.knowledge.types import DocumentFormat, Place, RejectReason

# Isolated mode (-I) ignores PYTHONPATH, so the child is told where this package is. It would find
# an installed one anyway, and then the order of the path must stay as it is.
_CHILD_PROGRAM: Final = """\
import sys
package_root = sys.argv.pop(1)
if package_root not in sys.path:
    sys.path.insert(0, package_root)
from lavian.knowledge.parsing.child import main
main()
"""
_PACKAGE_ROOT: Final = str(Path(lavian.__file__).parents[1])

# Of the variables of this process, the child gets only this one. Python needs it on Windows.
_CHILD_VARIABLES: Final = ("SYSTEMROOT",)

# The longest text allowed takes at most 12 MB; the rest is for the places.
MAX_ANSWER_BYTES: Final = 32 * 1024 * 1024
_CHUNK_BYTES: Final = 64 * 1024
# The largest number that the database stores.
_MAX_UNITS: Final = 2**31 - 1

# How long a killed process may take to go. Only one that it has started itself can need more.
_END_SECONDS: Final = 5

# Exit codes for which the file is not to blame.
_NOT_THE_FILE: Final = frozenset(
    {
        1,  # an error that nothing caught; the child lets only a missing library through
        -signal.SIGINT,
        -signal.SIGTERM,
        0xC000013A,  # Ctrl+C on Windows
    }
)

log = structlog.get_logger()


class Rejected(Exception):  # noqa: N818
    """The file cannot be used. Says only why, because an error may be logged."""

    def __init__(self, reason: RejectReason) -> None:
        super().__init__(reason.value)
        self.reason = reason


@dataclass(frozen=True)
class ParsedDocument:
    """The text of a file and where each part of it is, in the order of the document."""

    # Only the text of a plain text file has no place.
    sections: tuple[tuple[Place | None, str], ...] = field(repr=False)
    # Pages, sheets or sections; None if there is nothing to count.
    unit_count: int | None
    # Pages, counted from 1, whose text is only in a picture and could not be read.
    image_pages: tuple[int, ...]


@dataclass(frozen=True)
class _ReaderError:
    """An error that the child did not expect."""

    # Only what looks like the name of a class, because it is logged and the file may control
    # the child.
    error_type: Annotated[str, StringConstraints(pattern="^[A-Za-z0-9_]{1,64}$")]


def _checked(document: ParsedDocument) -> ParsedDocument:
    """Refuse what the child never answers, unless the file controls it."""
    texts = [text for _, text in document.sections]
    places = [place.value for place, _ in document.sections if place]
    unit_count = 0 if document.unit_count is None else document.unit_count
    image_pages = document.image_pages
    if (
        not all(text.strip() for text in texts)
        or not 0 < sum(map(len, texts)) <= MAX_CHARS
        or not all(0 < len(place) <= MAX_PLACE_CHARS for place in places)
        or any("\0" in value for value in (*texts, *places))
        or (document.unit_count is not None and not 0 < unit_count <= _MAX_UNITS)
        or list(image_pages) != sorted(set(image_pages))
        or not all(0 < page <= unit_count for page in image_pages)
    ):
        raise ValueError
    return document


type _Answer = Annotated[ParsedDocument, AfterValidator(_checked)] | Reason | _ReaderError
_ANSWER: Final[TypeAdapter[_Answer]] = TypeAdapter(_Answer)


async def read_document(
    data: bytes, file_format: DocumentFormat, settings: Settings
) -> ParsedDocument:
    """Return the text of the file, or raise `Rejected`.

    The child process is gone when this ends, however it ends.
    """
    try:
        process = await _start_child(file_format, settings)
    except OSError as error:
        log.error("documents.parse_error", file_format=file_format, error_type=type(error).__name__)
        raise Rejected(RejectReason.SYSTEM) from error

    try:
        async with asyncio.timeout(settings.document_parse_timeout_seconds):
            answer = await _exchange(process, data)
    except TimeoutError:
        log.warning("documents.parse_timeout", file_format=file_format)
        raise Rejected(RejectReason.CORRUPT) from None
    finally:
        await _end(process)

    if status := process.returncode:
        log.error("documents.parse_crash", file_format=file_format, status=status)
        raise Rejected(RejectReason.SYSTEM if status in _NOT_THE_FILE else RejectReason.CORRUPT)

    result = _decode(answer)
    if isinstance(result, _ReaderError):
        log.error("documents.parse_error", file_format=file_format, error_type=result.error_type)
        raise Rejected(RejectReason.CORRUPT)
    if isinstance(result, str):
        raise Rejected(RejectReason(result))
    return result


async def _start_child(file_format: DocumentFormat, settings: Settings) -> Process:
    return await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-c",
        _CHILD_PROGRAM,
        _PACKAGE_ROOT,
        file_format.value,
        str(settings.document_parse_memory_mb),
        str(settings.document_parse_timeout_seconds),
        stdin=PIPE,
        stdout=PIPE,
        stderr=DEVNULL,
        env={name: os.environ[name] for name in _CHILD_VARIABLES if name in os.environ},
        # Makes it the leader of a group, so that what it starts can be killed with it.
        start_new_session=True,
    )


async def _exchange(process: Process, data: bytes) -> bytearray:
    """Send the file and return what the child writes until it ends."""
    assert process.stdin is not None
    assert process.stdout is not None
    # A child that crashes stops reading. Its exit code then says more than this error.
    with suppress(BrokenPipeError, ConnectionResetError):
        process.stdin.write(data)
        await process.stdin.drain()
    process.stdin.close()

    answer = bytearray()
    while chunk := await process.stdout.read(_CHUNK_BYTES):
        answer += chunk
        if len(answer) > MAX_ANSWER_BYTES:
            raise Rejected(RejectReason.TOO_LONG)
    await process.wait()
    return answer


async def _end(process: Process) -> None:
    """Kill the child, with all that it has started, and wait until it is gone."""
    assert process.stdin is not None
    assert process.stdout is not None
    with suppress(ProcessLookupError):  # it has already ended
        if sys.platform != "win32":
            os.killpg(process.pid, signal.SIGKILL)
        elif process.returncode is None:
            process.kill()
    try:
        # Windows has no such group, so a process may be left that keeps the output open.
        with suppress(TimeoutError):
            async with asyncio.timeout(_END_SECONDS):
                # `wait` would never return while there is output that nobody reads.
                while await process.stdout.read(_CHUNK_BYTES):
                    pass
                await process.wait()
    finally:
        # Closing alone would keep what is left of the file until somebody has read it.
        if process.stdin.transport.get_write_buffer_size():
            process.stdin.transport.abort()
        # There is no public way to close the output.
        process._transport.close()  # type: ignore[attr-defined]


def _decode(answer: bytearray) -> _Answer:
    try:
        return _ANSWER.validate_json(answer)
    except ValidationError as error:
        # Only its class: it quotes the document.
        return _ReaderError(type(error).__name__)
