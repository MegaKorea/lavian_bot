"""What the bot sends to the worker (AC-10, AC-18)."""

import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from types import SimpleNamespace
from uuid import UUID

import pytest
from celery import Celery
from kombu.exceptions import OperationalError

from lavian.knowledge.queue import IngestionQueue
from lavian.memory.long_term.enqueue import ExtractionQueue
from lavian.memory.long_term.snapshots import ExtractionSnapshotStore
from lavian.worker.celery_app import app
from lavian.worker.queue import (
    EXTRACT_TASK,
    INGEST_TASK,
    PUBLISHER_THREADS,
    CeleryExtractionQueue,
    CeleryIngestionQueue,
    CeleryPublisher,
)
from tests.worker.conftest import MARK, eventually

SESSION = UUID(int=7)


class FakeApp:
    def __init__(self, send=lambda: None) -> None:
        self.calls = []
        self.send = send
        self.pool = SimpleNamespace(limit=10, resize=lambda limit, reset: None)

    def send_task(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        self.send()


async def test_ac18_task_args_are_ids_only(settings, fake_redis, log_capture):
    await ExtractionSnapshotStore(fake_redis, settings).put(1, SESSION, 3, MARK, MARK)
    fake = FakeApp()
    queue: ExtractionQueue = CeleryExtractionQueue(CeleryPublisher(fake))
    await queue.enqueue(1, SESSION, 3)
    [(args, kwargs)] = fake.calls
    assert args == ("lavian.extract_memory",)
    assert kwargs == {"args": [1, str(SESSION), 3]}
    assert [type(value) for value in kwargs["args"]] == [int, str, int]
    assert MARK not in log_capture.text


async def test_ac20_document_task_has_the_id_only_and_its_own_queue():
    fake = FakeApp()
    queue: IngestionQueue = CeleryIngestionQueue(CeleryPublisher(fake))
    await queue.enqueue(12)
    assert fake.calls == [(("lavian.ingest_document",), {"args": [12], "queue": "documents"})]


async def test_ac18_message_on_the_broker_holds_ids_only():
    broker = Celery("test", broker="memory://")
    await CeleryExtractionQueue(CeleryPublisher(broker)).enqueue(1, SESSION, 3)
    with broker.connection() as connection, connection.SimpleQueue("celery") as messages:
        message = messages.get(timeout=5)
        message.ack()
    args, kwargs, _ = message.payload
    assert (args, kwargs) == ([1, str(SESSION), 3], {})
    assert message.headers["task"] == EXTRACT_TASK
    assert json.loads(message.headers["argsrepr"].replace("'", '"')) == args


def test_queue_and_worker_use_the_same_task_name(settings):
    app.loader.import_default_modules()
    assert {EXTRACT_TASK, INGEST_TASK} <= app.tasks.keys()


async def test_ac10_enqueue_does_not_block_the_event_loop():
    queue = CeleryExtractionQueue(CeleryPublisher(FakeApp(lambda: time.sleep(0.3))))
    enqueued = asyncio.create_task(queue.enqueue(1, SESSION, 3))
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
        await CeleryExtractionQueue(CeleryPublisher(FakeApp(fail))).enqueue(1, SESSION, 3)


class HangingBroker(FakeApp):
    """Every publish hangs until `release` is set."""

    def __init__(self) -> None:
        self.release = threading.Event()
        super().__init__(lambda: self.release.wait(10))

    @property
    def turns(self):
        return sorted(kwargs["args"][2] for _, kwargs in self.calls)


@pytest.fixture
async def hanging():
    """A queue whose threads are all taken: the broker, the queue and the publishes."""
    broker = HangingBroker()
    queue = CeleryExtractionQueue(CeleryPublisher(broker))
    first = [
        asyncio.create_task(queue.enqueue(1, SESSION, turn))
        for turn in range(1, PUBLISHER_THREADS + 1)
    ]
    await eventually(lambda: len(broker.calls) == PUBLISHER_THREADS)
    yield broker, queue, first
    broker.release.set()
    await asyncio.gather(*first, return_exceptions=True)


async def test_ac10_hanging_broker_leaves_asyncio_its_threads(hanging):
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(1))
    async with asyncio.timeout(1):
        assert await asyncio.to_thread(lambda: "free") == "free"


async def test_queues_share_the_threads_of_their_publisher(hanging):
    broker, queue, first = hanging
    document = asyncio.create_task(CeleryIngestionQueue(queue._publisher).enqueue(12))
    await asyncio.sleep(0.05)
    assert len(broker.calls) == PUBLISHER_THREADS
    broker.release.set()
    await asyncio.gather(*first, document)
    assert broker.calls[-1] == ((INGEST_TASK,), {"args": [12], "queue": "documents"})


async def test_ac10_publish_cancelled_while_waiting_is_never_sent(hanging):
    broker, queue, first = hanging
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.05):
            await queue.enqueue(1, SESSION, 98)
    later = asyncio.create_task(queue.enqueue(1, SESSION, 99))
    await asyncio.sleep(0)
    broker.release.set()
    await asyncio.gather(*first, later)
    assert broker.turns == [*range(1, PUBLISHER_THREADS + 1), 99]


async def test_ac10_close_waits_for_nothing_and_drops_what_waits(hanging):
    broker, queue, first = hanging
    waiting = asyncio.create_task(queue.enqueue(1, SESSION, 98))
    await asyncio.sleep(0.01)
    started = time.monotonic()
    queue.close()
    queue.close()
    assert time.monotonic() - started < 0.5
    with pytest.raises(RuntimeError):
        await queue.enqueue(1, SESSION, 99)
    broker.release.set()
    await asyncio.gather(*first)
    with suppress(asyncio.CancelledError):
        await waiting
    assert broker.turns == [*range(1, PUBLISHER_THREADS + 1)]
