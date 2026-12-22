"""The application through which the bot reaches the broker (AC-10, AC-18)."""

import asyncio
import socket
import time
from contextlib import closing
from uuid import UUID

import pytest
from kombu.exceptions import OperationalError
from pydantic import SecretStr

from lavian.bot.handlers.chat import ENQUEUE_TIMEOUT_SECONDS
from lavian.worker.celery_app import app as worker_app
from lavian.worker.publisher import create_publisher
from lavian.worker.queue import CeleryExtractionQueue


@pytest.mark.parametrize("listening", [False, True], ids=["closed_port", "never_answers"])
async def test_ac10_dead_broker_fails_soon_without_blocking_the_loop(settings, listening):
    with closing(socket.socket()) as server:
        server.bind(("127.0.0.1", 0))
        if listening:
            server.listen()
        settings.celery_broker_url = SecretStr(f"redis://127.0.0.1:{server.getsockname()[1]}/1")
        queue = CeleryExtractionQueue(create_publisher(settings))
        started = time.monotonic()
        enqueued = asyncio.create_task(queue.enqueue(1, UUID(int=7), 3))
        longest_gap, last = 0.0, started
        while not enqueued.done():
            await asyncio.sleep(0.01)
            longest_gap, last = max(longest_gap, time.monotonic() - last), time.monotonic()
        # Celery's own error, so the thread has ended as well.
        with pytest.raises(OperationalError):
            await enqueued
    assert time.monotonic() - started < ENQUEUE_TIMEOUT_SECONDS
    assert longest_gap < 1


def test_publisher_and_worker_use_the_same_queue(settings):
    publisher = create_publisher(settings)
    for name in ("broker_url", "task_default_queue", "task_serializer"):
        assert publisher.conf[name] == worker_app.conf[name]


def test_invalid_broker_url_is_reported_without_its_password(settings):
    settings.celery_broker_url = SecretStr("redis://:SecretMarker/x@localhost:6379/1")
    with pytest.raises(ValueError, match="CELERY_BROKER_URL") as error:
        create_publisher(settings)
    assert "SecretMarker" not in str(error.value)
