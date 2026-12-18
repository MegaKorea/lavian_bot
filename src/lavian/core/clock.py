"""Single source of the current time, replaceable in tests."""

from collections.abc import Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from lavian.core.config import get_settings


def _system_now() -> datetime:
    return datetime.now(UTC)


_source: Callable[[], datetime] = _system_now


def now() -> datetime:
    """Return the current time as an aware datetime in the configured ``TIMEZONE``."""
    return _source().astimezone(ZoneInfo(get_settings().timezone))


def set_source(source: Callable[[], datetime] | None) -> None:
    """Replace the time source (tests only); ``None`` restores the system clock.

    The source must return aware datetimes.
    """
    global _source
    _source = source or _system_now
