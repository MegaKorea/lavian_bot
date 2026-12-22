"""What the bot sends to the worker (AC-10, AC-18)."""

import asyncio
import json
import time
from uuid import UUID

import pytest
from celery import Celery
from kombu.exceptions import OperationalError

from lavian.memory.long_term.enqueue import ExtractionQueue
from lavian.memory.long_term.snapshots import ExtractionSnapshotStore
from lavian.worker.celery_app import app
from lavian.worker.queue import EXTRACT_TASK, CeleryExtractionQueue
from tests.worker.conftest import MARK

SESSION = UUID(int=7)


class FakeApp:
    def __init__(self, send=lambda: None) -> None:
        self.calls = []
        self.send = send

    def send_task(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        self.send()


async def test_ac18_task_args_are_ids_only(settings, fake_redis, log_capture):
    await ExtractionSnapshotStore(fake_redis, settings).put(1, SESSION, 3, MARK, MARK)
    fake = FakeApp()
    queue: ExtractionQueue = CeleryExtractionQueue(fake)
    await queue.enqueue(1, SESSION, 3)
    [(args, kwargs)] = fake.calls
    assert args == ("lavian.extract_memory",)
    assert kwargs == {"args": [1, str(SESSION), 3]}
    assert [type(value) for value in kwargs["args"]] == [int, str, int]
    assert MARK not in log_capture.text


async def test_ac18_message_on_the_broker_holds_ids_only():
    broker = Celery("test", broker="memory://")
    await CeleryExtractionQueue(broker).enqueue(1, SESSION, 3)
    with broker.connection() as connection, connection.SimpleQueue("celery") as messages:
        message = messages.get(timeout=5)
        message.ack()
    args, kwargs, _ = message.payload
    assert (args, kwargs) == ([1, str(SESSION), 3], {})
    assert message.headers["task"] == EXTRACT_TASK
    assert json.loads(message.headers["argsrepr"].replace("'", '"')) == args


def test_queue_and_worker_use_the_same_task_name(settings):
    app.loader.import_default_modules()
    assert EXTRACT_TASK in app.tasks


async def test_ac10_enqueue_does_not_block_the_event_loop():
    enqueued = asyncio.create_task(
        CeleryExtractionQueue(FakeApp(lambda: time.sleep(0.3))).enqueue(1, SESSION, 3)
    )
    ticks = 0
    while not enqueued.done():
        await asyncio.sleep(0.01)
        ticks += 1
    await enqueued
    assert ticks > 3


async def test_broker_error_reaches_the_caller():
    def fail():
        raise OperationalError

    with pytest.raises(OperationalError):
        await CeleryExtractionQueue(FakeApp(fail)).enqueue(1, SESSION, 3)
