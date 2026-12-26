"""Structured JSON logging that never writes message content (AC-18).

Every record, whether it comes from structlog or from a library using stdlib logging, is
rendered by `AllowlistFormatter`:

* only fields in `ALLOWED_LOG_FIELDS` are kept, the others are reported by name;
* free-text messages of libraries are replaced by ``lib.<logger>``;
* exceptions are reduced to their type and stack frames, without their message.

Call `configure_logging` once at process start, before anything is logged.
"""

import contextlib
import json
import logging
import math
import sys
import traceback
from datetime import UTC, date, datetime
from enum import Enum
from pathlib import PurePath
from typing import Any, Final, TextIO
from uuid import UUID

import structlog
from structlog.typing import EventDict, WrappedLogger

# The only fields that may be logged. Before adding one, make sure it can never hold
# message content, names or secrets.
ALLOWED_LOG_FIELDS: Final = frozenset(
    {
        "timestamp",
        "level",
        "logger",
        "event",
        "telegram_user_id",
        "employee_id",
        "actor_employee_id",
        "target_employee_id",
        "update_type",
        "reason",
        "purpose",
        "model",
        "lang",
        "lang_source",
        "session_lang_set",
        "injection_suspected",
        "forget_detected_by",
        "key",
        "latency_ms",
        "first_action_ms",
        "prompt_tokens",
        "completion_tokens",
        "error_type",
        "status",
        "role",
        "guarded",
        "added",
        "updated",
        "deleted",
        "dropped_sensitive",
        "dropped_instruction",
        "task_name",
        "task_id",
        "http_method",
        "http_path",
        "http_status",
        # Documents: IDs, kinds and counts, never a name or a query (REQ-002 AC-20).
        "document_id",
        "replaced_document_id",
        "scope",
        "file_format",
        "pages",
        "passages",
        "searches",
    }
)

# Libraries whose messages are known not to contain user content. Child loggers are
# included: Alembic logs through `alembic.runtime.migration`, not `alembic`.
SAFE_MESSAGE_LOGGERS: Final = frozenset({"uvicorn.error", "alembic"})

# At INFO these log request URLs (Telegram URLs contain the bot token) or payloads.
NOISY_LOGGERS: Final = ("httpx", "httpcore", "LiteLLM", "telegram")

# Libraries that attach their own plain-text handlers, possibly after configure_logging().
SELF_HANDLING_LOGGERS: Final = (
    "LiteLLM",
    "LiteLLM Router",
    "LiteLLM Proxy",
    "uvicorn",
    "uvicorn.error",
    "uvicorn.access",
)

MAX_VALUE_CHARS: Final = 64
MAX_FRAMES: Final = 20

# Set by the formatter itself and consumed by later processors, never by callers' choice.
_PIPELINE_KEYS: Final = frozenset({"_record", "_from_structlog", "exc_info"})
_UNSAFE: Final = object()


def _safe_value(value: object) -> object:
    """Return a JSON-safe form of an allowed field's value, or ``_UNSAFE``.

    Containers and arbitrary objects are refused: their text form may hold content.
    """
    if isinstance(value, Enum):
        value = value.value
    if isinstance(value, float) and not math.isfinite(value):
        # JSON has no such numbers: `NaN` would make the whole line unreadable.
        return str(value)
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return value[:MAX_VALUE_CHARS]
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return _UNSAFE


def _safe_name(name: object) -> str:
    """Return a dropped field's name, unless the name itself looks like free text."""
    if isinstance(name, str) and len(name) <= MAX_VALUE_CHARS and name.isidentifier():
        return name
    return "<invalid>"


def _is_safe_message_logger(name: str) -> bool:
    return any(name == safe or name.startswith(f"{safe}.") for safe in SAFE_MESSAGE_LOGGERS)


def replace_library_message(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    """Replace the free-text message of stdlib records by ``lib.<logger>``."""
    if event_dict["_from_structlog"]:
        return event_dict
    record: logging.LogRecord = event_dict["_record"]
    message = event_dict["event"]
    args = event_dict.pop("positional_args", None)
    event_dict.pop("stack_info", None)
    event_dict["event"] = f"lib.{record.name}"
    if _is_safe_message_logger(record.name):
        # A library may pass arguments that do not match its own format string.
        with contextlib.suppress(Exception):
            event_dict["event"] = message % args if args else message
    elif record.name == "uvicorn.access" and isinstance(args, tuple) and len(args) == 5:
        _client, method, full_path, _version, status = args
        event_dict["http_method"] = method
        event_dict["http_path"] = str(full_path).partition("?")[0]
        event_dict["http_status"] = status
    return event_dict


def add_record_fields(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    """Add ``timestamp``, ``level`` and ``logger`` from the log record."""
    record: logging.LogRecord = event_dict["_record"]
    event_dict["timestamp"] = datetime.fromtimestamp(record.created, UTC).isoformat()
    event_dict["level"] = record.levelname.lower()
    event_dict["logger"] = record.name
    return event_dict


def keep_allowed_fields(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    """Keep allowed fields with safe values; list the names of the others."""
    kept: dict[str, Any] = {}
    dropped: list[str] = []
    for name, value in event_dict.items():
        if name in _PIPELINE_KEYS:
            kept[name] = value
            continue
        safe = _safe_value(value) if name in ALLOWED_LOG_FIELDS else _UNSAFE
        if safe is _UNSAFE:
            dropped.append(_safe_name(name))
        else:
            kept[name] = safe
    kept.setdefault("event", "log.invalid_event")
    if dropped:
        kept["dropped_fields"] = dropped
    return kept


def describe_exception(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    """Replace ``exc_info`` by ``error_type`` and ``frames``; never the exception message."""
    exc_info = event_dict.pop("exc_info", None)
    if not exc_info:
        return event_dict
    if isinstance(exc_info, tuple) and len(exc_info) == 3:
        exc_info = exc_info[1]
    exc = exc_info if isinstance(exc_info, BaseException) else sys.exc_info()[1]
    if exc is None:
        return event_dict
    event_dict["error_type"] = type(exc).__name__
    event_dict["frames"] = [
        f"{_short_path(frame.f_code.co_filename)}:{line}:{frame.f_code.co_name}"
        for frame, line in traceback.walk_tb(exc.__traceback__)
    ][-MAX_FRAMES:]
    return event_dict


def _short_path(filename: str) -> str:
    """Keep enough of the path to find the file, without the machine's directories."""
    return "/".join(PurePath(filename).parts[-3:])


class AllowlistFormatter(structlog.stdlib.ProcessorFormatter):
    """Render any log record as one JSON line holding only allowed fields."""

    def __init__(self) -> None:
        super().__init__(
            processors=[
                replace_library_message,
                add_record_fields,
                keep_allowed_fields,
                describe_exception,
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.JSONRenderer(),
            ],
            pass_foreign_args=True,
            # Formatting the message could raise, and the result is discarded anyway.
            use_get_message=False,
        )


class _JsonStreamHandler(logging.StreamHandler[TextIO]):
    """Stream handler that does not print the record when logging itself fails.

    The default implementation writes a traceback and the raw message to stderr.
    """

    def handleError(self, record: logging.LogRecord) -> None:  # noqa: N802 (stdlib name)
        line = json.dumps({"event": "logging.failed", "level": "error", "logger": record.name})
        with contextlib.suppress(Exception):
            self.stream.write(line + self.terminator)
            self.flush()


class _RouteToRoot(logging.Filter):
    """Send records straight to the root handlers, skipping the logger's own handlers.

    A filter on the logger runs before its handlers, so this also covers handlers that the
    library attaches later (LiteLLM does so when imported).
    """

    def filter(self, record: logging.LogRecord) -> bool:
        logging.getLogger().callHandlers(record)
        return False


_route_to_root: Final = _RouteToRoot()


def configure_logging(level: str = "INFO") -> None:
    """Send all logs of this process to stdout as filtered JSON lines. Idempotent."""
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )

    root = logging.getLogger()
    root.setLevel(level)
    # Handlers with another formatter would write unfiltered messages.
    for existing in root.handlers[:]:
        if isinstance(existing, _JsonStreamHandler) or not isinstance(
            existing.formatter, AllowlistFormatter
        ):
            root.removeHandler(existing)
    handler = _JsonStreamHandler(sys.stdout)
    handler.setFormatter(AllowlistFormatter())
    handler.setLevel(level)
    root.addHandler(handler)

    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    for name in SELF_HANDLING_LOGGERS:
        logging.getLogger(name).addFilter(_route_to_root)
    # Warnings would otherwise be printed as plain text; pydantic's can quote values.
    logging.captureWarnings(True)
