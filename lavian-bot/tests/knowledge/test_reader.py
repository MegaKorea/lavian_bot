"""Reading a file in a child process: its limits, its secrets, and that it never stays behind.

Most tests replace the program of the child, or the function that reads TXT files in it. None waits
for a fixed time: the child tells when it runs, and the clock of the event loop is moved.
"""

import asyncio
import json
import sys
import textwrap
import unicodedata
from asyncio.subprocess import Process
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from pathlib import Path

import pytest

import lavian
from lavian.core.config import Settings
from lavian.knowledge.parsing import reader
from lavian.knowledge.parsing.reader import ParsedDocument, Rejected, read_document
from lavian.knowledge.types import DocumentFormat, Place, PlaceKind, RejectReason
from tests.conftest import LogCapture
from tests.knowledge.files import office_file, ole_file

MARKER = "LEAK MARKER 7f3a"
# Longer than what a pipe holds, so that a child that does not read it blocks its parent.
LONG_FILE = b"a" * 1_000_000

linux_only = pytest.mark.skipif(sys.platform != "linux", reason="only Linux has these limits")


def child_that_reads_with(code: str) -> str:
    """Return the real program, with the `read` function in this code as the reader for TXT."""
    real_program = reader._CHILD_PROGRAM.removesuffix("main()\n")
    return (
        f"{real_program}\n"
        "from lavian.knowledge.parsing import child\n"
        "from lavian.knowledge.parsing.types import Content, Section, Unreadable\n"
        f"{textwrap.dedent(code)}\n"
        "child.READERS['txt'] = '__main__:read'\n"
        "main()\n"
    )


@pytest.fixture
def child_runs(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Replace the program of the child. Its arguments and its environment stay the same."""
    return lambda program: monkeypatch.setattr(reader, "_CHILD_PROGRAM", program)


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> asyncio.Queue[Process]:
    """The child processes, as soon as the parent has started them."""
    processes: asyncio.Queue[Process] = asyncio.Queue()
    start = asyncio.create_subprocess_exec

    async def start_and_tell(*args: object, **options: object) -> Process:
        process = await start(*args, **options)
        processes.put_nowait(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", start_and_tell)
    return processes


@pytest.fixture
async def skip_time(monkeypatch: pytest.MonkeyPatch) -> Callable[[float], None]:
    """Move the clock that all timeouts of the event loop use."""
    loop = asyncio.get_running_loop()
    real_time = loop.time
    skipped = 0.0

    def skip(seconds: float) -> None:
        nonlocal skipped
        skipped += seconds

    monkeypatch.setattr(loop, "time", lambda: real_time() + skipped)
    return skip


async def soon[T](awaitable: Awaitable[T]) -> T:
    """Fail instead of waiting forever. No test needs more than a small part of this time."""
    return await asyncio.wait_for(awaitable, 60)


class Lifeline:
    """A connection that the child opens and that the system closes when the process is gone.

    The process ID would not tell that: on Windows the parent knows only the launcher of a virtual
    environment, not the interpreter that it starts.
    """

    def __init__(self) -> None:
        self.port = 0
        self._connected = asyncio.Event()

    async def accept(self, stream: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._stream, self._writer = stream, writer
        self._connected.set()

    @property
    def open(self) -> str:
        """Code for the child. `line.recv(1)` then waits until `release`, or the end of the test."""
        return f"import socket; line = socket.create_connection(('127.0.0.1', {self.port}))"

    async def opened(self) -> None:
        await soon(self._connected.wait())

    def release(self) -> None:
        self._writer.write(b"x")

    async def broken(self) -> None:
        with suppress(ConnectionResetError):
            assert await soon(self._stream.read()) == b""

    def close(self) -> None:
        if self._connected.is_set():
            self._writer.close()


@pytest.fixture
async def lifeline() -> AsyncIterator[Lifeline]:
    line = Lifeline()
    server = await asyncio.start_server(line.accept, "127.0.0.1", 0)
    line.port = server.sockets[0].getsockname()[1]
    yield line
    line.close()
    server.close()


async def text_from_child(settings: Settings, data: bytes = b"x") -> str:
    document = await read_document(data, DocumentFormat.TXT, settings)
    [(_, text)] = document.sections
    return text


# --- What is read, and what is refused ---


async def test_ac1_txt_has_no_place(settings: Settings) -> None:
    document = await read_document("Điều 1\r\nMột".encode("utf-16"), DocumentFormat.TXT, settings)
    assert document == ParsedDocument(((None, "Điều 1\nMột"),), unit_count=None, image_pages=())


async def test_ac1_md_keeps_the_names_of_its_sections(settings: Settings) -> None:
    text = "Mở đầu\n# Điều 1\nMột\n# Điều 2\nHai"
    document = await read_document(text.encode(), DocumentFormat.MD, settings)
    assert document.sections == (
        (Place(PlaceKind.QUOTE, "Mở đầu"), "Mở đầu"),
        (Place(PlaceKind.SECTION, "Điều 1"), "# Điều 1\nMột"),
        (Place(PlaceKind.SECTION, "Điều 2"), "# Điều 2\nHai"),
    )
    assert document.unit_count == 2


async def test_ac1_longest_text_with_the_longest_characters(settings: Settings) -> None:
    assert len(await text_from_child(settings, ("🏖" * 3_000_000).encode())) == 3_000_000


@pytest.mark.parametrize(
    ("file_format", "data", "reason"),
    [
        ("txt", b"%PDF-1.7", "wrong_format"),
        ("pdf", "Quy định".encode(), "wrong_format"),
        ("docx", office_file("xlsx"), "wrong_format"),
        ("docx", ole_file("EncryptionInfo", "EncryptedPackage"), "encrypted"),
        ("xlsx", office_file("xlsx")[:-30], "corrupt"),
        ("docx", office_file("docx", {"word/document.xml": bytes(2_000_000)}), "too_large"),
        ("txt", unicodedata.normalize("NFD", "nghỉ phép").encode("cp1258"), "encoding"),
        ("md", b" \r\n\t", "no_text"),
        ("md", b"a" * 3_000_001, "too_long"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
async def test_ac3_rejects(
    settings: Settings, log_capture: LogCapture, file_format: str, data: bytes, reason: str
) -> None:
    with pytest.raises(Rejected) as caught:
        await read_document(data, DocumentFormat(file_format), settings)
    assert caught.value.reason is RejectReason(reason)
    # The fault of a file is not an alarm for the operator.
    assert log_capture.records == []


# --- Failures of the child ---


@pytest.mark.parametrize(
    ("code", "reason", "logged"),
    [
        pytest.param(
            "def read(data): raise KeyError(data.decode())",
            RejectReason.CORRUPT,
            {"event": "documents.parse_error", "error_type": "KeyError"},
            id="unexpected_error",
        ),
        pytest.param(
            "def read(data): raise ModuleNotFoundError(data.decode())",
            RejectReason.SYSTEM,
            {"event": "documents.parse_crash", "status": 1},
            id="missing_library",
        ),
        pytest.param(
            """
            import os, sys
            def read(data):
                sys.stderr.buffer.write(data)
                sys.stderr.flush()
                os._exit(3)
            """,
            RejectReason.CORRUPT,
            {"event": "documents.parse_crash", "status": 3},
            id="crash",
        ),
        pytest.param(
            """
            import os, signal
            def read(data): os.kill(os.getpid(), signal.SIGSEGV)
            """,
            RejectReason.CORRUPT,
            {"event": "documents.parse_crash", "status": -11},
            id="signal",
            marks=linux_only,
        ),
        pytest.param(
            """
            import os, signal
            def read(data): os.kill(os.getpid(), signal.SIGTERM)
            """,
            RejectReason.SYSTEM,
            {"event": "documents.parse_crash", "status": -15},
            id="stopped",
            marks=linux_only,
        ),
        pytest.param(
            """
            import os, signal
            def read(data): os.kill(os.getpid(), signal.SIGINT)
            """,
            RejectReason.SYSTEM,
            {"event": "documents.parse_crash", "status": -2},
            id="interrupted",
            marks=linux_only,
        ),
        pytest.param(
            """
            import os
            def read(data): os._exit(0xC000013A - 2**32)
            """,
            RejectReason.SYSTEM,
            {"event": "documents.parse_crash", "status": 0xC000013A},
            id="interrupted_on_windows",
            marks=pytest.mark.skipif(sys.platform != "win32", reason="an exit code of Windows"),
        ),
        pytest.param(
            "child._encode = lambda answer: b''\ndef read(data): return Content([])",
            RejectReason.CORRUPT,
            {"event": "documents.parse_error", "error_type": "ValidationError"},
            id="no_answer",
        ),
        pytest.param(
            """
            import json
            child._encode = lambda text: json.dumps({"sections": text}).encode()
            child._cleaned = lambda text: text
            def read(data): return data.decode()
            """,
            RejectReason.CORRUPT,
            {"event": "documents.parse_error", "error_type": "ValidationError"},
            id="wrong_answer",
        ),
        pytest.param(
            """
            import json
            child._encode = lambda text: json.dumps({"error_type": text}).encode()
            child._cleaned = lambda text: text
            def read(data): return data.decode()
            """,
            RejectReason.CORRUPT,
            {"event": "documents.parse_error", "error_type": "ValidationError"},
            id="text_as_error_name",
        ),
    ],
)
async def test_failure_is_logged_without_the_content(
    settings: Settings,
    child_runs: Callable[[str], None],
    log_capture: LogCapture,
    capfd: pytest.CaptureFixture[str],
    code: str,
    reason: RejectReason,
    logged: dict[str, object],
) -> None:
    child_runs(child_that_reads_with(code))
    with pytest.raises(Rejected) as caught:
        await text_from_child(settings, MARKER.encode())
    assert caught.value.reason is reason

    [record] = log_capture.records
    assert record["level"] == "error"
    assert record["file_format"] == "txt"
    assert record.items() >= logged.items()

    behind: BaseException | None = caught.value
    shown = [log_capture.text, *capfd.readouterr()]
    while behind:
        shown.append(repr(behind))
        behind = behind.__cause__ or behind.__context__
    assert MARKER not in "".join(shown)


PAGE = {"kind": "page", "value": "1"}


@pytest.mark.parametrize(
    "answer",
    [
        "system",
        "capacity",
        "admin_revoked",
        {"sections": []},
        {"sections": [[None, ""]]},
        {"sections": [[None, " "]]},
        {"sections": [[None, "x" * 11]]},
        {"sections": [[None, "a\0"]]},
        {"sections": [[PAGE | {"value": "a\0"}, "x"]]},
        {"sections": [[PAGE | {"value": ""}, "x"]]},
        {"sections": [[PAGE | {"value": "a" * 201}, "x"]]},
        {"sections": [[PAGE | {"kind": "book"}, "x"]]},
        {"unit_count": 0},
        {"unit_count": -1},
        {"unit_count": 2**31},
        {"unit_count": 2, "image_pages": [0, 1]},
        {"unit_count": 2, "image_pages": [2, 1]},
        {"unit_count": 2, "image_pages": [1, 1]},
        {"image_pages": [2]},
        {"unit_count": None},
    ],
    ids=str,
)
async def test_answer_that_the_child_never_gives_is_refused(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    child_runs: Callable[[str], None],
    log_capture: LogCapture,
    answer: object,
) -> None:
    monkeypatch.setattr(reader, "MAX_CHARS", 10)
    if isinstance(answer, dict):
        answer = {"sections": [[PAGE, "x"]], "unit_count": 1, "image_pages": [1]} | answer
    child_runs(f"import sys; sys.stdin.read(); sys.stdout.write({json.dumps(answer)!r})")
    with pytest.raises(Rejected) as caught:
        await text_from_child(settings)
    assert caught.value.reason is RejectReason.CORRUPT
    assert [record["error_type"] for record in log_capture.records] == ["ValidationError"]


async def test_answer_at_the_limits_is_accepted(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, child_runs: Callable[[str], None]
) -> None:
    monkeypatch.setattr(reader, "MAX_CHARS", 10)
    place = PAGE | {"value": "a" * 200}
    answer = {"sections": [[place, "x" * 10]], "unit_count": 2**31 - 1, "image_pages": [1, 2]}
    child_runs(f"import sys; sys.stdin.read(); sys.stdout.write({json.dumps(answer)!r})")
    assert await text_from_child(settings) == "x" * 10


async def test_child_that_cannot_start_is_not_the_fault_of_the_file(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, log_capture: LogCapture
) -> None:
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
    with pytest.raises(Rejected) as caught:
        await text_from_child(settings)
    assert caught.value.reason is RejectReason.SYSTEM
    assert [record["error_type"] for record in log_capture.records] == ["FileNotFoundError"]


async def test_child_that_does_not_read_a_long_file_is_judged_by_its_exit(
    settings: Settings, child_runs: Callable[[str], None]
) -> None:
    child_runs("import os; os._exit(3)")
    with pytest.raises(Rejected) as caught:
        await soon(text_from_child(settings, LONG_FILE))
    assert caught.value.reason is RejectReason.CORRUPT


def test_ac20_result_does_not_show_the_content() -> None:
    document = ParsedDocument(((Place(PlaceKind.SECTION, MARKER), MARKER),), 1, ())
    assert MARKER not in repr(document)


# --- No process stays behind ---

HANGING = {
    "before_reading": "{open}; line.recv(1)",
    "after_reading": "import sys; sys.stdin.buffer.read(); {open}; line.recv(1)",
    "with_unread_output": "import sys; {open}; sys.stdout.buffer.write(bytes(1_000_000))",
    "without_output": "import os, sys; sys.stdin.buffer.read(); os.close(1); {open}; line.recv(1)",
}


async def test_process_is_gone_after_reading(
    settings: Settings,
    child_runs: Callable[[str], None],
    started: asyncio.Queue[Process],
    lifeline: Lifeline,
) -> None:
    child_runs(
        child_that_reads_with(
            f"{lifeline.open}\ndef read(data): return Content([Section(None, data.decode())])"
        )
    )
    assert await text_from_child(settings) == "x"
    assert started.get_nowait().returncode == 0
    await lifeline.opened()
    await lifeline.broken()


@pytest.mark.parametrize("program", HANGING.values(), ids=HANGING)
async def test_ac3_hanging_child_is_killed_in_time(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    started: asyncio.Queue[Process],
    skip_time: Callable[[float], None],
    lifeline: Lifeline,
    log_capture: LogCapture,
    program: str,
) -> None:
    settings.document_parse_timeout_seconds = 1_000
    with monkeypatch.context() as patch:
        patch.setattr(reader, "_CHILD_PROGRAM", program.format(open=lifeline.open))
        reading = asyncio.create_task(text_from_child(settings, LONG_FILE))
        process = await soon(started.get())
        await lifeline.opened()

        skip_time(1_000)
        with pytest.raises(Rejected) as caught:
            await soon(reading)
    assert caught.value.reason is RejectReason.CORRUPT
    assert [record["event"] for record in log_capture.records] == ["documents.parse_timeout"]
    assert process.returncode is not None
    await lifeline.broken()

    assert await text_from_child(settings) == "x"


async def test_slow_child_may_use_all_of_its_time(
    settings: Settings,
    child_runs: Callable[[str], None],
    started: asyncio.Queue[Process],
    skip_time: Callable[[float], None],
    lifeline: Lifeline,
) -> None:
    settings.document_parse_timeout_seconds = 1_000
    child_runs(
        child_that_reads_with(
            f"""
            {lifeline.open}
            def read(data):
                line.recv(1)
                return Content([Section(None, data.decode())])
            """
        )
    )
    reading = asyncio.create_task(text_from_child(settings))
    await soon(started.get())
    await lifeline.opened()
    # A slow machine has the rest of the time to get here.
    skip_time(800)
    lifeline.release()
    assert await soon(reading) == "x"


async def test_child_may_end_some_time_after_its_answer(
    settings: Settings, child_runs: Callable[[str], None], lifeline: Lifeline
) -> None:
    """Killing it at the end of its output would make a good file look corrupt."""
    child_runs(
        child_that_reads_with("def read(data): return Content([Section(None, data.decode())])")
        + f"import os; sys.stdout.flush(); os.close(1); {lifeline.open}; line.recv(1)"
    )
    reading = asyncio.create_task(text_from_child(settings))
    await lifeline.opened()
    lifeline.release()
    assert await soon(reading) == "x"


@pytest.mark.parametrize("program", HANGING.values(), ids=HANGING)
async def test_child_is_killed_when_the_caller_is_cancelled(
    settings: Settings,
    child_runs: Callable[[str], None],
    started: asyncio.Queue[Process],
    lifeline: Lifeline,
    program: str,
) -> None:
    child_runs(program.format(open=lifeline.open))
    reading = asyncio.create_task(text_from_child(settings, LONG_FILE))
    process = await soon(started.get())
    await lifeline.opened()

    reading.cancel()
    with pytest.raises(asyncio.CancelledError):
        await soon(reading)
    assert process.returncode is not None
    await lifeline.broken()


@pytest.mark.parametrize("own_group", [False, True], ids=["same-group", "own-group"])
async def test_process_that_the_child_started_does_not_block_the_reading(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    child_runs: Callable[[str], None],
    started: asyncio.Queue[Process],
    skip_time: Callable[[float], None],
    lifeline: Lifeline,
    own_group: bool,
) -> None:
    """It keeps the input and the output open after the child itself has ended."""
    monkeypatch.setattr(reader, "_END_SECONDS", 0.5)
    grandchild = f"{lifeline.open}; line.recv(1)"
    child_runs(
        f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {grandchild!r}],"
        f" stdin=sys.stdin, stdout=sys.stdout, start_new_session={own_group})"
    )
    reading = asyncio.create_task(text_from_child(settings, LONG_FILE))
    process = await soon(started.get())
    await lifeline.opened()

    skip_time(settings.document_parse_timeout_seconds)
    with pytest.raises(Rejected) as caught:
        await soon(reading)
    assert caught.value.reason is RejectReason.CORRUPT
    assert process.stdin is not None
    assert process.stdin.transport.get_write_buffer_size() == 0
    # Only a process in the same group is killed. The other one ends with the lifeline.
    if sys.platform != "win32" and not own_group:
        await lifeline.broken()


async def test_child_that_writes_too_much_is_killed(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    child_runs: Callable[[str], None],
    started: asyncio.Queue[Process],
    lifeline: Lifeline,
) -> None:
    monkeypatch.setattr(reader, "MAX_ANSWER_BYTES", 1_000_000)
    child_runs(
        f"import sys; {lifeline.open}; sys.stdin.buffer.read(); "
        "sys.stdout.buffer.write(bytes(3_000_000)); line.recv(1)"
    )
    with pytest.raises(Rejected) as caught:
        await soon(text_from_child(settings))
    assert caught.value.reason is RejectReason.TOO_LONG
    assert started.get_nowait().returncode is not None
    await lifeline.opened()
    await lifeline.broken()


# --- What the child may use ---


async def test_child_sees_no_settings(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, child_runs: Callable[[str], None]
) -> None:
    for name in Settings.model_fields:
        monkeypatch.setenv(name.upper(), "set for the parent")
    child_runs(
        child_that_reads_with(
            """
            import os
            def read(data): return Content([Section(None, "\\n".join(os.environ))])
            """
        )
    )
    names = set((await text_from_child(settings)).splitlines())
    # Python itself sets the last two.
    assert names <= {"SYSTEMROOT", "LC_CTYPE", "__PYVENV_LAUNCHER__"}


async def test_child_loads_no_code_that_holds_secrets(
    settings: Settings, child_runs: Callable[[str], None]
) -> None:
    child_runs(
        child_that_reads_with(
            """
            import importlib, sys
            for name in child.READERS.values():
                importlib.import_module(name.partition(":")[0])
            def read(data): return Content([Section(None, "\\n".join(sys.modules))])
            """
        )
    )
    modules = set((await text_from_child(settings)).splitlines())
    own = {name for name in modules if name.partition(".")[0] == "lavian"}
    assert "lavian.knowledge.parsing.text" in own
    allowed = "lavian.knowledge.parsing"
    assert {n for n in own if not n.startswith(allowed)} == {"lavian", "lavian.knowledge"}
    assert not modules & {"pydantic_settings", "sqlalchemy", "litellm"}


async def test_child_ignores_modules_in_the_current_directory(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for name in ("json", "lavian"):
        (tmp_path / f"{name}.py").write_text("raise SystemExit(3)", "utf-8")
    monkeypatch.chdir(tmp_path)
    assert await text_from_child(settings) == "x"


async def test_child_runs_the_same_code_as_its_parent(
    settings: Settings, child_runs: Callable[[str], None]
) -> None:
    child_runs(
        child_that_reads_with(
            "import lavian\ndef read(data): return Content([Section(None, lavian.__file__)])"
        )
    )
    assert Path(await text_from_child(settings)) == Path(lavian.__file__)


@linux_only
async def test_ac3_file_that_needs_too_much_memory_is_refused(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, log_capture: LogCapture
) -> None:
    """Without a limit this reader succeeds, because it never uses the 2 GB that it asks for."""
    settings.document_parse_memory_mb = 256
    program = child_that_reads_with(
        """
        def read(data):
            blocks = [bytes(16 * 1024 * 1024) for _ in range(128)]
            return Content([Section(None, data.decode())])
        """
    )
    with monkeypatch.context() as patch:
        patch.setattr(reader, "_CHILD_PROGRAM", program)
        with pytest.raises(Rejected) as caught:
            await text_from_child(settings)
    assert caught.value.reason is RejectReason.CORRUPT
    assert [record["error_type"] for record in log_capture.records] == ["MemoryError"]

    assert await text_from_child(settings) == "x"


@linux_only
async def test_limits_of_the_child(settings: Settings, child_runs: Callable[[str], None]) -> None:
    settings.document_parse_memory_mb = 512
    settings.document_parse_timeout_seconds = 100
    child_runs(
        child_that_reads_with(
            """
            from resource import RLIMIT_AS, RLIMIT_CORE, RLIMIT_CPU, getrlimit
            def read(data):
                limits = [getrlimit(kind) for kind in (RLIMIT_AS, RLIMIT_CPU, RLIMIT_CORE)]
                return Content([Section(None, repr(limits))])
            """
        )
    )
    memory = 512 * 1024 * 1024
    assert await text_from_child(settings) == repr([(memory, memory), (100, 100), (0, 0)])
