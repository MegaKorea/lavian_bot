from datetime import UTC, datetime, timedelta

import pytest

from lavian.core import clock
from lavian.core.config import Settings
from tests.conftest import FrozenClock


def test_now_is_aware_and_monotonic(settings: Settings) -> None:
    before = datetime.now(UTC)
    first = clock.now()
    second = clock.now()
    assert first.utcoffset() == timedelta(hours=7)
    assert before <= first <= second <= datetime.now(UTC)


def test_frozen_clock(frozen_clock: FrozenClock) -> None:
    assert clock.now() == clock.now() == datetime.fromisoformat("2026-01-01T00:00:00+07:00")
    frozen_clock.advance(timedelta(minutes=5))
    assert clock.now().minute == 5
    frozen_clock.set(datetime(2026, 3, 1, 12, tzinfo=UTC))
    assert clock.now().isoformat() == "2026-03-01T19:00:00+07:00"


def test_day_changes_at_local_midnight(frozen_clock: FrozenClock) -> None:
    frozen_clock.set(datetime(2026, 1, 1, 16, 59, 59, tzinfo=UTC))
    assert clock.now().isoformat() == "2026-01-01T23:59:59+07:00"
    frozen_clock.advance(timedelta(seconds=1))
    assert clock.now().isoformat() == "2026-01-02T00:00:00+07:00"


@pytest.mark.usefixtures("fake_env")
def test_now_follows_timezone_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIMEZONE", "Asia/Tokyo")
    assert clock.now().utcoffset() == timedelta(hours=9)
