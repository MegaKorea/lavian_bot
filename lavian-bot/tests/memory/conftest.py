"""Fixtures for data that expires in Redis."""

import time
from collections.abc import Callable

import pytest


@pytest.fixture
def advance_redis(monkeypatch) -> Callable[[float], None]:
    """Move the clock fakeredis expires keys with; `clock.now()` and timeouts are not affected."""
    real_time = time.time
    offset = 0.0

    def advance(seconds: float) -> None:
        nonlocal offset
        offset += seconds

    monkeypatch.setattr(time, "time", lambda: real_time() + offset)
    return advance
