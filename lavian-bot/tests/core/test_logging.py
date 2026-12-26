"""AC-18: logs never contain message content."""

import ast
import asyncio
import json
import logging
import os
import re
import subprocess
import sys
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import structlog
from pydantic import ValidationError

import lavian
from lavian.core.config import Settings
from lavian.core.logging import ALLOWED_LOG_FIELDS, AllowlistFormatter, configure_logging
from lavian.i18n.types import Lang
from tests.conftest import LogCapture

log = structlog.get_logger()

# DESIGN-001, "Security notes", "Không log nội dung", point 1. The last line is from DESIGN-002,
# "Security notes", "Nhật ký (AC-20)".
DESIGN_FIELD_LIST = """
    timestamp level logger event telegram_user_id employee_id actor_employee_id target_employee_id
    update_type reason purpose model lang lang_source session_lang_set injection_suspected
    forget_detected_by key latency_ms first_action_ms prompt_tokens completion_tokens error_type
    status role guarded added updated deleted dropped_sensitive dropped_instruction task_name
    task_id http_method http_path http_status
    document_id replaced_document_id scope file_format pages passages searches
"""
DESIGN_FIELDS = set(DESIGN_FIELD_LIST.split())
RECORD_FIELDS = {"timestamp", "level", "logger", "event"}


@pytest.fixture
def marker() -> str:
    return f"LEAK_MARKER_{uuid4().hex}"


@pytest.fixture(
    params=[
        "{m}",
        "đừng nhớ 😀 {m} jangan diingat",
        "\x00\x1b[31m\r\n{m}\u2028\ud800",
        "{m}" + "x" * 1_000_000,
    ],
    ids=["plain", "unicode", "control", "huge"],
)
def content(request: pytest.FixtureRequest, marker: str) -> str:
    return str(request.param).replace("{m}", marker)


# --- Allowlist of fields ---


def test_ac18_unknown_fields_dropped(log_capture: LogCapture, content: str, marker: str) -> None:
    log.info(
        "test.event",
        user_text=content,
        query=content,
        reply=content,
        history=[content],
        memories={"a": content},
        employee_id=7,
    )
    (record,) = log_capture.records
    assert record["event"] == "test.event"
    assert record["employee_id"] == 7
    assert record["dropped_fields"] == ["user_text", "query", "reply", "history", "memories"]
    assert marker not in log_capture.text


def test_ac18_short_values_of_unknown_fields_not_logged(log_capture: LogCapture) -> None:
    log.info("test.event", user_text="ok", note="hi")
    (record,) = log_capture.records
    assert set(record) == RECORD_FIELDS | {"dropped_fields"}
    assert record["dropped_fields"] == ["user_text", "note"]
    assert "ok" not in record.values()
    assert "hi" not in record.values()


def test_ac18_allowlist_matches_design() -> None:
    assert ALLOWED_LOG_FIELDS == DESIGN_FIELDS


@pytest.mark.parametrize("field", sorted(DESIGN_FIELDS - RECORD_FIELDS))
def test_ac18_allowed_field_kept(log_capture: LogCapture, field: str) -> None:
    log.info("test.event", **{field: "value"})
    (record,) = log_capture.records
    assert record[field] == "value"
    assert "dropped_fields" not in record


def test_ac18_record_fields_cannot_be_overridden(log_capture: LogCapture, marker: str) -> None:
    log.info("test.event", timestamp=marker, level=marker, logger=marker, frames=[marker])
    (record,) = log_capture.records
    assert record["level"] == "info"
    assert record["logger"] == __name__
    assert datetime.fromisoformat(record["timestamp"]).tzinfo is not None
    assert marker not in log_capture.text


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("x" * 500, "x" * 64),
        ("x" * 64, "x" * 64),
        ("x" * 65, "x" * 64),
        ("😀" * 65, "😀" * 64),
    ],
)
def test_ac18_long_strings_truncated(log_capture: LogCapture, value: str, expected: str) -> None:
    log.info("test.event", model=value)
    assert log_capture.records[0]["model"] == expected


def test_ac18_scalar_types_preserved(log_capture: LogCapture) -> None:
    task_id = UUID("12345678-1234-5678-1234-567812345678")
    at = datetime(2026, 1, 1, tzinfo=UTC)
    log.info(
        "test.event",
        latency_ms=12,
        first_action_ms=1.5,
        guarded=True,
        http_status=200,
        reason=None,
        lang=Lang.VI,
        task_id=task_id,
        status=at,
    )
    (record,) = log_capture.records
    assert record["latency_ms"] == 12
    assert record["first_action_ms"] == 1.5
    assert record["guarded"] is True
    assert record["http_status"] == 200
    assert record["reason"] is None
    assert record["lang"] == "vi"
    assert record["task_id"] == str(task_id)
    assert record["status"] == at.isoformat()


def test_ac18_non_finite_numbers_keep_the_line_valid_json(log_capture: LogCapture) -> None:
    log.info(
        "test.event",
        latency_ms=float("nan"),
        first_action_ms=float("inf"),
        prompt_tokens=float("-inf"),
        completion_tokens=1.5,
    )

    def refuse(constant: str) -> None:
        raise ValueError(constant)

    record = json.loads(log_capture.lines[0], parse_constant=refuse)
    assert (record["latency_ms"], record["first_action_ms"]) == ("nan", "inf")
    assert (record["prompt_tokens"], record["completion_tokens"]) == ("-inf", 1.5)
    assert "dropped_fields" not in record


def test_ac18_unsafe_values_of_allowed_fields_dropped(log_capture: LogCapture, marker: str) -> None:
    log.info(
        "test.event",
        error_type=ValueError(marker),
        status=[marker],
        role={"a": marker},
        model=marker.encode(),
    )
    (record,) = log_capture.records
    assert record["dropped_fields"] == ["error_type", "status", "role", "model"]
    assert marker not in log_capture.text


def test_ac18_unusual_field_names(log_capture: LogCapture, marker: str) -> None:
    log.info("test.event", **{"User_Text": marker, "employee_id ": marker, f"a {marker}": 1})
    (record,) = log_capture.records
    assert record["dropped_fields"] == ["User_Text", "<invalid>", "<invalid>"]
    assert marker not in log_capture.text


def test_ac18_non_string_event_and_positional_args_not_logged(
    log_capture: LogCapture, marker: str
) -> None:
    log.info(ValueError(marker))
    log.info("test.event", marker)
    assert [r["event"] for r in log_capture.records] == ["log.invalid_event", "test.event"]
    assert marker not in log_capture.text


# --- Records of libraries ---


def test_ac18_stdlib_third_party_message_replaced(
    log_capture: LogCapture, content: str, marker: str
) -> None:
    logging.getLogger("telegram.ext").warning("update from user said: %s", content)
    (record,) = log_capture.records
    assert record["event"] == "lib.telegram.ext"
    assert set(record) == RECORD_FIELDS
    assert marker not in log_capture.text


def test_ac18_only_safe_loggers_keep_message(log_capture: LogCapture, marker: str) -> None:
    logging.getLogger("alembic").info("Running upgrade")
    logging.getLogger("alembic.runtime.migration").info("Running upgrade %s", "0001")
    logging.getLogger("uvicorn.error").info("Application startup complete.")
    logging.getLogger("some.lib").info(marker)
    logging.getLogger("alembic_fake").info(marker)
    assert [r["event"] for r in log_capture.records] == [
        "Running upgrade",
        "Running upgrade 0001",
        "Application startup complete.",
        "lib.some.lib",
        "lib.alembic_fake",
    ]


@pytest.mark.parametrize("level", [logging.WARNING, logging.ERROR])
@pytest.mark.parametrize("name", ["uvicorn", "celery", "LiteLLM", "sqlalchemy.engine", "httpx"])
def test_ac18_library_loggers_share_the_pipeline(
    log_capture: LogCapture, marker: str, name: str, level: int
) -> None:
    logging.getLogger(name).log(level, f"message {marker} %s", marker)
    (record,) = log_capture.records
    assert record["event"] == f"lib.{name}"
    assert record["logger"] == name
    assert record["level"] == logging.getLevelName(level).lower()
    assert record["timestamp"]
    assert marker not in log_capture.text


@pytest.mark.parametrize("name", ["some.lib", "alembic"])
def test_ac18_wrong_format_arguments_do_not_raise_or_leak(
    log_capture: LogCapture, marker: str, capfd: pytest.CaptureFixture[str], name: str
) -> None:
    configure_logging()  # also removes pytest's own handler, which raises on such records
    logging.getLogger(name).warning("a %s %s", marker)
    assert log_capture.records[0]["event"] == f"lib.{name}"
    out, err = capfd.readouterr()
    assert marker not in out + err


def test_ac18_extra_and_stack_info_not_logged(log_capture: LogCapture, marker: str) -> None:
    logging.getLogger("some.lib").warning("m", extra={"user_text": marker}, stack_info=True)
    log.info("test.event", stack_info=True)
    assert set(log_capture.records[0]) == RECORD_FIELDS
    assert log_capture.records[1]["dropped_fields"] == ["stack_info"]
    assert marker not in log_capture.text


def test_ac18_uvicorn_access_log_mapped_without_query(log_capture: LogCapture, marker: str) -> None:
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d', "10.0.0.1:5", "POST", f"/telegram/webhook?q={marker}", "1.1", 200
    )
    (record,) = log_capture.records
    assert record["event"] == "lib.uvicorn.access"
    assert record["http_method"] == "POST"
    assert record["http_path"] == "/telegram/webhook"
    assert record["http_status"] == 200
    assert marker not in log_capture.text
    assert "10.0.0.1" not in log_capture.text


def test_ac18_handler_attached_by_library_is_bypassed(
    log_capture: LogCapture, marker: str, capfd: pytest.CaptureFixture[str]
) -> None:
    """LiteLLM attaches a plain-text stderr handler when imported, after configuration."""
    logger = logging.getLogger("LiteLLM")
    raw = logging.StreamHandler()
    logger.addHandler(raw)
    try:
        logger.error(marker)
    finally:
        logger.removeHandler(raw)
    assert [r["event"] for r in log_capture.records] == ["lib.LiteLLM"]
    out, err = capfd.readouterr()
    assert marker not in out + err


def test_ac18_noisy_loggers_silenced(log_capture: LogCapture) -> None:
    for name in ("httpx", "httpcore", "LiteLLM", "telegram"):
        assert logging.getLogger(name).level == logging.WARNING
    url = "https://api.telegram.org/bot123:TEST/getMe"
    logging.getLogger("httpx").info("HTTP Request: POST %s", url)
    logging.getLogger("telegram.Bot").info("%s", url)
    assert log_capture.records == []


# --- Exceptions ---


def _fail(message: str) -> None:
    raise ValueError(f"bad text {message}")


def test_ac18_exception_message_not_logged(
    log_capture: LogCapture, content: str, marker: str
) -> None:
    try:
        _fail(content)
    except ValueError:
        log.error("test.failed", exc_info=True)
    (record,) = log_capture.records
    assert record["event"] == "test.failed"
    assert record["error_type"] == "ValueError"
    assert len(record["frames"]) == 2
    assert re.fullmatch(r"tests/core/test_logging\.py:\d+:_fail", record["frames"][-1])
    assert marker not in log_capture.text


def test_ac18_chained_stdlib_exception_not_logged(log_capture: LogCapture, marker: str) -> None:
    try:
        try:
            _fail(marker)
        except ValueError as cause:
            raise RuntimeError(marker) from cause
    except RuntimeError:
        logging.getLogger("some.lib").exception("boom %s", marker)
    (record,) = log_capture.records
    assert record["event"] == "lib.some.lib"
    assert record["error_type"] == "RuntimeError"
    assert record["frames"]
    assert marker not in log_capture.text


@pytest.mark.parametrize("form", ["true", "instance", "tuple"])
@pytest.mark.parametrize(
    "make",
    [ValueError, KeyboardInterrupt, lambda m: ExceptionGroup(m, [ValueError(m)])],
    ids=["exception", "base_exception", "group"],
)
def test_ac18_exc_info_forms(
    log_capture: LogCapture, marker: str, make: Callable[[str], BaseException], form: str
) -> None:
    try:
        raise make(marker)
    except BaseException as exc:
        exc_info = {"true": True, "instance": exc, "tuple": sys.exc_info()}[form]
        log.error("test.failed", exc_info=exc_info)
        expected = type(exc).__name__
    (record,) = log_capture.records
    assert record["error_type"] == expected
    assert record["frames"]
    assert marker not in log_capture.text


def test_ac18_exc_info_without_active_exception(log_capture: LogCapture, marker: str) -> None:
    log.error("test.failed", exc_info=marker)
    assert set(log_capture.records[0]) == RECORD_FIELDS


# --- Configuration ---


def test_log_capture_collects_structlog_and_stdlib(log_capture: LogCapture, marker: str) -> None:
    log.info("test.event", user_text=marker)
    logging.getLogger("x").warning("text %s", marker)
    first, second = log_capture.records
    assert (first["event"], first["dropped_fields"]) == ("test.event", ["user_text"])
    assert second["event"] == "lib.x"
    assert marker not in log_capture.text


def test_ac18_configure_twice_does_not_duplicate(
    log_capture: LogCapture, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    configure_logging()
    log.info("test.event")
    logging.getLogger("LiteLLM").error("x")
    assert len(log_capture.records) == 2
    assert len(capsys.readouterr().out.splitlines()) == 2


def test_ac18_configure_removes_unfiltered_root_handlers() -> None:
    logging.getLogger().addHandler(logging.StreamHandler())
    configure_logging()
    assert [type(h.formatter) for h in logging.getLogger().handlers] == [AllowlistFormatter]


def test_log_level_from_settings(
    fake_env: dict[str, str], monkeypatch: pytest.MonkeyPatch, log_capture: LogCapture
) -> None:
    monkeypatch.setenv("LOG_LEVEL", "warning")
    configure_logging(Settings().log_level)
    log.info("test.info")
    log.warning("test.warning")
    assert [r["event"] for r in log_capture.records] == ["test.warning"]


def test_invalid_log_level_rejected(
    fake_env: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LOG_LEVEL", "LOUD")
    with pytest.raises(ValidationError, match="log_level") as error:
        Settings()
    assert fake_env["TELEGRAM_BOT_TOKEN"] not in str(error.value)


def test_ac18_logging_failure_does_not_print_the_record(
    marker: str, capsys: pytest.CaptureFixture[str]
) -> None:
    class Unprintable:
        def __str__(self) -> str:
            raise ValueError(marker)

    configure_logging()
    logging.getLogger("some.lib").error(Unprintable())
    out, err = capsys.readouterr()
    assert json.loads(out)["event"] == "logging.failed"
    assert marker not in out
    assert err == ""


async def test_ac18_concurrent_records_are_whole_lines(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()

    def write(start: int) -> None:
        for number in range(start, start + 25):
            log.info("test.event", employee_id=number)

    threads = [threading.Thread(target=write, args=(i * 25,)) for i in range(2)]
    for thread in threads:
        thread.start()
    await asyncio.gather(*(asyncio.to_thread(write, i * 25) for i in range(2, 4)))
    for thread in threads:
        thread.join()
    lines = capsys.readouterr().out.splitlines()
    assert sorted(json.loads(line)["employee_id"] for line in lines) == list(range(100))


REAL_PROCESS = """
import logging, sys, warnings
import structlog
from lavian.core.logging import configure_logging

marker = sys.argv[1]
configure_logging()
log = structlog.get_logger()
log.info("test.event", user_text=marker)
logging.getLogger("telegram.ext").warning("said %s", marker)
logging.getLogger("some.lib").warning("a %s %s", marker)
warnings.warn(marker)
try:
    raise ValueError(marker)
except ValueError:
    log.exception("test.failed")
    logging.getLogger("some.lib").exception(marker)

from litellm._logging import verbose_logger  # attaches its own stderr handler
assert verbose_logger.handlers
verbose_logger.error("prompt %s", marker)
log.info("test.done")
"""


def test_ac18_real_process_writes_only_filtered_json(marker: str) -> None:
    result = subprocess.run(
        [sys.executable, "-c", REAL_PROCESS, marker],
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        # Keep LiteLLM from downloading its price list.
        env=os.environ | {"LITELLM_LOCAL_MODEL_COST_MAP": "True"},
    )
    assert result.returncode == 0, result.stderr
    assert marker not in result.stdout + result.stderr
    assert result.stderr == ""
    events = [json.loads(line)["event"] for line in result.stdout.splitlines()]
    expected = {
        "test.event",
        "lib.telegram.ext",
        "lib.some.lib",
        "lib.py.warnings",
        "test.failed",
        "lib.LiteLLM",
    }
    assert expected <= set(events)
    assert events[-1] == "test.done"


# --- Static check of log calls ---

LOG_METHODS = {"debug", "info", "warning", "error", "exception", "critical", "log"}
EVENT = re.compile(r"[a-z0-9_]+(\.[a-z0-9_]+)+")


def _bad_log_calls(source: str) -> list[int]:
    """Return the lines that print or log an event that is not a literal ``module.action``."""
    bad = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name) and node.func.id == "print":
            bad.append(node.lineno)
        if not isinstance(node.func, ast.Attribute) or node.func.attr not in LOG_METHODS:
            continue
        target = node.func.value
        while isinstance(target, ast.Call):  # log.bind(...).info, get_logger().info
            target = target.func
            if isinstance(target, ast.Attribute) and target.attr in {"bind", "new"}:
                target = target.value
        name = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", "")
        if not re.fullmatch(r"_?(log|logger|get_?logger)", name, re.IGNORECASE):
            continue
        position = 1 if node.func.attr == "log" else 0
        event = node.args[position] if len(node.args) > position else None
        value = event.value if isinstance(event, ast.Constant) else None
        if not isinstance(value, str) or not EVENT.fullmatch(value):
            bad.append(node.lineno)
    return bad


def test_ac18_log_events_in_source_are_literals() -> None:
    sources = list(Path(lavian.__file__).parent.rglob("*.py"))
    assert sources
    bad = {str(p): lines for p in sources if (lines := _bad_log_calls(p.read_text("utf-8")))}
    assert bad == {}


@pytest.mark.parametrize(
    ("source", "is_bad"),
    [
        ('log.info("bot.started")', False),
        ('self._log.bind(a=1).warning("bot.started", x=1)', False),
        ('log.log(20, "bot.started")', False),
        ("math.log(2)", False),
        ('log.info(f"bot.{x}")', True),
        ('logger.error("something went wrong")', True),
        ("self.log.info(text)", True),
        ("structlog.get_logger().info(text)", True),
        ("log.bind(a=1).info(text)", True),
        ('print("x")', True),
    ],
)
def test_ac18_literal_event_checker(source: str, is_bad: bool) -> None:
    assert bool(_bad_log_calls(source)) is is_bad
