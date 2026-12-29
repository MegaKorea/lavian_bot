"""The application through which the bot reaches the broker (AC-10, AC-18)."""

import asyncio
import socket
import threading
import time
from contextlib import closing, suppress
from uuid import UUID

import pytest
from celery import Celery
from fakeredis import TcpFakeServer
from kombu.exceptions import OperationalError
from pydantic import SecretStr

from lavian.bot.handlers.chat import ENQUEUE_TIMEOUT_SECONDS
from lavian.worker.celery_app import _celery_config
from lavian.worker.celery_app import app as worker_app
from lavian.worker.publisher import create_publisher
from lavian.worker.queue import CeleryExtractionQueue, CeleryIngestionQueue, CeleryPublisher
from tests.worker.conftest import eventually


def use_broker(settings, monkeypatch, port):
    url = f"redis://127.0.0.1:{port}/1"
    settings.celery_broker_url = SecretStr(url)
    # Celery prefers this variable to the URL it is given.
    monkeypatch.setenv("CELERY_BROKER_URL", url)


class Relay:
    """Passes data between clients and a fake Redis server, until it is told to stall."""

    def __init__(self, target) -> None:
        self.stalled = False
        self.open = 0
        self._sockets: list[socket.socket] = []
        self._target = target
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        self._start(self._accept)

    def _start(self, function, *args) -> None:
        threading.Thread(target=function, args=args, daemon=True).start()

    def _accept(self) -> None:
        with suppress(OSError):  # the listener was closed
            while True:
                client, _ = self._listener.accept()
                self.open += 1
                server = socket.create_connection(self._target)
                self._sockets += client, server
                self._start(self._pass_on, client, server, True)
                self._start(self._pass_on, server, client, False)

    def _pass_on(self, source, target, from_client) -> None:
        with suppress(OSError), closing(target), closing(source):
            while data := source.recv(65536):
                if not self.stalled:
                    target.sendall(data)
        if from_client:
            self.open -= 1

    def close(self) -> None:
        """End the connections as well: the server waits for them when it is closed."""
        self._listener.close()
        for connection in self._sockets:
            with suppress(OSError):  # already closed
                connection.shutdown(socket.SHUT_RDWR)


@pytest.fixture
def relay(settings, monkeypatch):
    server = TcpFakeServer(("127.0.0.1", 0), server_type="redis")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    relay = Relay(server.server_address)
    use_broker(settings, monkeypatch, relay.port)
    yield relay
    relay.close()
    server.shutdown()
    server.server_close()


async def test_close_ends_the_connections_but_not_those_of_later_publishers(settings, relay):
    first, second = (
        CeleryExtractionQueue(CeleryPublisher(create_publisher(settings))) for _ in range(2)
    )
    await first.enqueue(1, UUID(int=7), 1)
    assert relay.open
    first.close()
    await eventually(lambda: not relay.open)
    # Kombu gives both the same pool.
    await second.enqueue(1, UUID(int=7), 2)
    assert relay.open
    for _ in range(2):
        second.close()
    await eventually(lambda: not relay.open)


async def test_ac10_close_does_not_wait_for_a_broker_that_stops_answering(settings, relay):
    queue = CeleryExtractionQueue(CeleryPublisher(create_publisher(settings)))
    await queue.enqueue(1, UUID(int=7), 1)
    relay.stalled = True
    publish = asyncio.create_task(queue.enqueue(1, UUID(int=7), 2))
    await asyncio.sleep(0.2)
    assert not publish.done()
    started = time.monotonic()
    queue.close()
    assert time.monotonic() - started < 0.5
    with pytest.raises(OperationalError):
        await publish


@pytest.mark.parametrize("listening", [False, True], ids=["closed_port", "never_answers"])
async def test_ac10_dead_broker_fails_soon_without_blocking_the_loop(
    settings, monkeypatch, listening
):
    with closing(socket.socket()) as server:
        server.bind(("127.0.0.1", 0))
        if listening:
            server.listen()
        use_broker(settings, monkeypatch, server.getsockname()[1])
        queue = CeleryExtractionQueue(CeleryPublisher(create_publisher(settings)))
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


async def test_ac2_documents_do_not_wait_among_the_other_tasks(settings, relay):
    publisher = CeleryPublisher(create_publisher(settings))
    await CeleryExtractionQueue(publisher).enqueue(1, UUID(int=7), 1)
    await CeleryIngestionQueue(publisher).enqueue(12)
    publisher.close()

    worker = Celery("worker", set_as_current=False)
    worker.conf.update(_celery_config())
    found = {}
    with worker.connection() as connection:
        # As a worker does when it starts.
        queues = [queue(connection.default_channel) for queue in worker.amqp.queues.values()]
        for queue in queues:
            queue.declare()
        await CeleryExtractionQueue(CeleryPublisher(worker)).enqueue(1, UUID(int=7), 2)
        await CeleryIngestionQueue(CeleryPublisher(worker)).enqueue(13)
        for queue in queues:
            while message := queue.get(no_ack=True):
                found.setdefault(queue.name, []).append(message.payload[0])
    assert found == {
        "celery": [[1, str(UUID(int=7)), 1], [1, str(UUID(int=7)), 2]],
        "documents": [[12], [13]],
    }


def test_publisher_and_worker_use_the_same_queue(settings):
    publisher = create_publisher(settings)
    for name in ("broker_url", "task_default_queue", "task_serializer"):
        assert publisher.conf[name] == worker_app.conf[name]


@pytest.mark.parametrize("shared", [True, False])
def test_broker_key_prefix_matches_worker(settings, monkeypatch, shared):
    if shared:
        monkeypatch.setenv("CELERY_BROKER_URL", settings.redis_url.get_secret_value())
        settings.celery_broker_url = settings.redis_url
    publisher = create_publisher(settings)
    expected = "lavian:celery:" if shared else None
    assert publisher.conf.broker_transport_options.get("global_keyprefix") == expected
    assert _celery_config()["broker_transport_options"].get("global_keyprefix") == expected


def test_invalid_broker_url_is_reported_without_its_password(settings):
    settings.celery_broker_url = SecretStr("redis://:SecretMarker/x@localhost:6379/1")
    with pytest.raises(ValueError, match="CELERY_BROKER_URL") as error:
        create_publisher(settings)
    assert "SecretMarker" not in str(error.value)
