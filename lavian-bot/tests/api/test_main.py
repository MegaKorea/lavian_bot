"""The webhook process with PTB's real life cycle; only requests to Telegram are replaced."""

import asyncio
import json
import signal
import socket
import time
import traceback
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs

import httpx
import pytest
import respx
from starlette.requests import ClientDisconnect
from telegram import Update
from telegram.ext import TypeHandler

from lavian import cli
from lavian.api import main
from lavian.bot.container import build_container
from lavian.identity.service import IdentityService
from tests.conftest import FAKE_ENV

TOKEN = FAKE_ENV["TELEGRAM_BOT_TOKEN"]
SECRET = FAKE_ENV["TELEGRAM_WEBHOOK_SECRET"]
URL = "https://bot.example.com/telegram/webhook"
HEADERS = {main.SECRET_HEADER: SECRET}
ME = {"id": 123, "is_bot": True, "first_name": "Test", "username": "lavian_bot"}
MARKER = "SecretMarker"
UPDATE = {
    "update_id": 7,
    "message": {
        "message_id": 1,
        "date": 1,
        "chat": {"id": 22, "type": "private"},
        "from": {"id": 22, "is_bot": False, "first_name": MARKER},
        "text": MARKER,
    },
}


class Telegram:
    def __init__(self):
        self.requests = []
        self.failing = None
        self.error = httpx.Response(500, json={"ok": False, "description": MARKER})
        self.on_request = lambda method: None

    def __call__(self, request):
        method = request.url.path.rpartition("/")[2]
        body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.requests.append((method, body))
        self.on_request(method)
        if method == self.failing:
            return self.error
        return httpx.Response(200, json={"ok": True, "result": ME if method == "getMe" else True})

    @property
    def methods(self):
        return [method for method, _ in self.requests]


@pytest.fixture
def telegram():
    with respx.mock(assert_all_called=False) as router:
        api = Telegram()
        router.route(host="api.telegram.org").mock(side_effect=api)
        yield api


@pytest.fixture
def services(settings, monkeypatch):
    """The container that the process builds, without Redis and PostgreSQL."""
    settings.admin_telegram_ids = [11]
    settings.telegram_webhook_url = URL
    container = build_container(settings, redis=MagicMock(aclose=AsyncMock(), ping=AsyncMock()))
    container.engine = MagicMock(dispose=AsyncMock())
    container.engine.connect.return_value.__aenter__.return_value.execute = AsyncMock()
    container.identity = AsyncMock(spec=IdentityService)
    return container


@pytest.fixture
def handled(monkeypatch):
    """Replace the bot's handlers by one that records the updates it receives."""
    handler = AsyncMock()
    build = main.build_application

    def build_with_handler(container):
        application = build(container)
        application.handlers.clear()
        application.add_handler(TypeHandler(Update, handler))
        return application

    monkeypatch.setattr(main, "build_application", build_with_handler)
    return handler


@pytest.fixture
def app(services):
    return main.create_app(services.settings, lambda _: services)


@pytest.fixture
async def client(app, telegram, handled):
    transport = httpx.ASGITransport(app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=transport, base_url="http://test") as http,
    ):
        yield http


def assert_closed(container):
    container.redis.aclose.assert_awaited_once()
    container.engine.dispose.assert_awaited_once()


def assert_no_leak(log_capture, capsys):
    output = capsys.readouterr()
    shown = log_capture.text + output.out + output.err
    for secret in (TOKEN, SECRET, MARKER):
        assert secret not in shown


def failures(log_capture):
    return [r["error_type"] for r in log_capture.records if r["event"] == "api.failed"]


# Webhook route


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {main.SECRET_HEADER: ""},
        {main.SECRET_HEADER: "wrong"},
        {main.SECRET_HEADER: SECRET + "x"},
        {main.SECRET_HEADER: "sécret".encode("latin-1")},
    ],
)
async def test_webhook_rejects_missing_or_wrong_secret(client, handled, headers):
    response = await client.post(main.WEBHOOK_PATH, json=UPDATE, headers=headers)
    assert response.status_code == 401
    assert SECRET not in response.text
    await asyncio.sleep(0.01)
    handled.assert_not_awaited()


async def test_webhook_does_not_read_the_body_without_the_secret(client):
    async def body():
        raise AssertionError("the body was read")
        yield b""

    response = await client.post(main.WEBHOOK_PATH, content=body())
    assert response.status_code == 401


async def test_webhook_rejects_oversized_body_by_content_length(client):
    async def body():
        raise AssertionError("the body was read")
        yield b""

    headers = HEADERS | {"Content-Length": str(main.MAX_BODY_BYTES + 1)}
    response = await client.post(main.WEBHOOK_PATH, content=body(), headers=headers)
    assert response.status_code == 413


async def test_webhook_rejects_oversized_chunked_body(client):
    sent = 0

    async def body():
        nonlocal sent
        for _ in range(100):
            sent += 1
            yield b" " * (main.MAX_BODY_BYTES // 4)

    response = await client.post(main.WEBHOOK_PATH, content=body(), headers=HEADERS)
    assert response.status_code == 413
    assert sent == 5


async def test_webhook_accepts_a_body_of_the_maximum_size(client):
    body = json.dumps(UPDATE).encode().ljust(main.MAX_BODY_BYTES)
    response = await client.post(main.WEBHOOK_PATH, content=body, headers=HEADERS)
    assert response.status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"{",
        b"\xff",
        b"null",
        b"[]",
        b"1",
        b"{}",
        b"[" * 100_000,
        json.dumps({"update_id": 1, "message": MARKER}).encode(),
    ],
    ids=["empty", "cut", "encoding", "null", "list", "number", "no_id", "nested", "wrong_type"],
)
async def test_webhook_rejects_invalid_update(client, handled, log_capture, body):
    response = await client.post(main.WEBHOOK_PATH, content=body, headers=HEADERS)
    assert response.status_code == 400
    assert response.json() == {"detail": "Bad Request"}
    assert "webhook.invalid_update" in [r["event"] for r in log_capture.records]
    assert MARKER not in log_capture.text
    handled.assert_not_awaited()


@pytest.mark.parametrize("length", ["x", "9" * 5000])
async def test_webhook_rejects_invalid_content_length(client, length):
    headers = HEADERS | {"Content-Length": length}
    response = await client.post(main.WEBHOOK_PATH, content=b"{}", headers=headers)
    assert response.status_code == 400


async def test_webhook_handles_client_disconnect(client):
    async def body():
        raise ClientDisconnect
        yield b""

    response = await client.post(main.WEBHOOK_PATH, content=body(), headers=HEADERS)
    assert response.status_code == 400


async def test_webhook_accepts_and_enqueues_update(client, handled):
    received = asyncio.Event()
    handled.side_effect = lambda *_: received.set()
    response = await client.post(main.WEBHOOK_PATH, json=UPDATE, headers=HEADERS)
    assert (response.status_code, response.json()) == (200, {})
    await asyncio.wait_for(received.wait(), 5)
    update = handled.await_args.args[0]
    assert (update.update_id, update.message.text) == (7, MARKER)


async def test_ac5_webhook_returns_before_processing(client, handled):
    started, release = asyncio.Event(), asyncio.Event()

    async def slow(*_):
        started.set()
        await release.wait()

    handled.side_effect = slow
    begin = time.perf_counter()
    response = await client.post(main.WEBHOOK_PATH, json=UPDATE, headers=HEADERS)
    assert response.status_code == 200
    assert time.perf_counter() - begin < 0.2
    await asyncio.wait_for(started.wait(), 5)
    release.set()


async def test_ac18_webhook_body_not_logged(client, handled, log_capture, capsys):
    received = asyncio.Event()

    async def fail(*_):
        received.set()
        raise RuntimeError(MARKER)

    handled.side_effect = fail
    await client.post(main.WEBHOOK_PATH, json=UPDATE, headers=HEADERS)
    await asyncio.wait_for(received.wait(), 5)
    await asyncio.sleep(0.01)
    assert "handler.error" in [r["event"] for r in log_capture.records]
    assert_no_leak(log_capture, capsys)


# Health checks


async def test_healthz_does_not_depend_on_services(client, services):
    services.redis.ping.side_effect = ConnectionError
    response = await client.get("/healthz")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


async def test_readyz_pings_both_services(client, services):
    response = await client.get("/readyz")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})
    services.redis.ping.assert_awaited_once()
    connection = services.engine.connect.return_value.__aenter__.return_value
    assert str(connection.execute.await_args.args[0]) == "SELECT 1"


async def assert_not_ready(client, log_capture, service):
    response = await client.get("/readyz")
    assert (response.status_code, response.json()) == (503, {"status": "unavailable"})
    reasons = [r["reason"] for r in log_capture.records if r["event"] == "api.not_ready"]
    assert reasons == [service]
    assert MARKER not in log_capture.text


async def test_readyz_503_when_redis_down(client, services, log_capture):
    services.redis.ping.side_effect = ConnectionError(MARKER)
    await assert_not_ready(client, log_capture, "redis")


async def test_readyz_503_when_postgres_down(client, services, log_capture):
    services.engine.connect.return_value.__aenter__.side_effect = OSError(MARKER)
    await assert_not_ready(client, log_capture, "postgres")


async def test_readyz_503_when_a_service_does_not_answer(
    client, services, log_capture, monkeypatch
):
    monkeypatch.setattr(main, "READINESS_TIMEOUT_SECONDS", 0.01)
    services.redis.ping.side_effect = asyncio.Event().wait
    await assert_not_ready(client, log_capture, "redis")


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
async def test_schema_is_not_published(client, path):
    assert (await client.get(path)).status_code == 404


# Startup and shutdown


async def test_startup_and_shutdown_order(app, services, telegram):
    services.identity.bootstrap_admins.side_effect = lambda _: telegram.requests.append(
        ("bootstrap", {})
    )
    async with app.router.lifespan_context(app):
        bot_app = app.state.bot_app
        assert bot_app.running
        assert bot_app.updater is None
        assert telegram.methods == ["getMe", "bootstrap", "setWebhook"]
        services.identity.bootstrap_admins.assert_awaited_once_with([11])
        services.redis.aclose.assert_not_awaited()
    webhook = telegram.requests[-1][1]
    assert webhook["url"] == URL
    assert webhook["secret_token"] == SECRET
    assert json.loads(webhook["allowed_updates"]) == ["message", "callback_query"]
    assert webhook.get("drop_pending_updates") in (None, "false")
    # Stopping does not delete the webhook.
    assert telegram.methods[-1] == "setWebhook"
    assert not bot_app.running
    assert_closed(services)


async def test_webhook_is_not_set_without_url(app, services, telegram, log_capture):
    services.settings.telegram_webhook_url = None
    async with app.router.lifespan_context(app):
        assert telegram.methods == ["getMe"]
    assert "api.webhook_not_set" in [r["event"] for r in log_capture.records]


async def test_failed_startup_does_not_carry_the_original_error(app, services, telegram):
    """Starlette gives uvicorn the whole chain of the error that escapes, to be logged."""
    telegram.failing = "getMe"
    telegram.error = httpx.Response(401, json={"ok": False, "description": "Unauthorized"})
    with pytest.raises(main.ApiFailedError) as caught:
        async with app.router.lifespan_context(app):
            pass
    assert TOKEN not in "".join(traceback.format_exception(caught.value))
    assert_closed(services)


async def test_interrupted_startup_does_not_carry_the_original_error(app, services, telegram):
    telegram.failing = "getMe"
    telegram.error = httpx.Response(401, json={"ok": False, "description": "Unauthorized"})
    services.redis.aclose.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError) as caught:
        async with app.router.lifespan_context(app):
            pass
    assert caught.value.__context__ is None
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("secret", [None, ""])
def test_secret_is_required(settings, capsys, monkeypatch, secret):
    server = MagicMock()
    monkeypatch.setattr(main.uvicorn, "run", server)
    settings.telegram_webhook_secret = (
        None if secret is None else type(settings.telegram_bot_token)(secret)
    )
    assert main.run([]) == 2
    assert "TELEGRAM_WEBHOOK_SECRET" in capsys.readouterr().err
    server.assert_not_called()


# The whole process with a real server on a free local port


@pytest.fixture
def process(services, telegram, monkeypatch):
    create_app = main.create_app
    monkeypatch.setattr(main, "create_app", lambda s: create_app(s, lambda _: services))
    services.settings.api_port = 0
    return services


def test_cli_serves_until_interrupted(process, telegram, log_capture, capsys):
    # uvicorn finishes starting up before it obeys the signal.
    telegram.on_request = lambda method: (
        signal.raise_signal(signal.SIGINT) if method == "setWebhook" else None
    )
    assert cli.main(["api"]) == 0
    assert telegram.methods == ["getMe", "setWebhook"]
    assert failures(log_capture) == []
    assert any("Uvicorn running on" in r["event"] for r in log_capture.records)
    assert_closed(process)
    assert_no_leak(log_capture, capsys)


@pytest.mark.parametrize("method", ["getMe", "setWebhook"])
@pytest.mark.parametrize("http_status", [401, 500])
def test_telegram_failure_shows_no_secret(
    process, telegram, log_capture, capsys, method, http_status
):
    telegram.failing = method
    telegram.error = httpx.Response(http_status, json={"ok": False, "description": MARKER})
    assert cli.main(["api"]) == 1
    assert len(failures(log_capture)) == 1
    if (method, http_status) == ("getMe", 401):
        assert failures(log_capture) == ["InvalidToken"]
    assert_closed(process)
    assert_no_leak(log_capture, capsys)


def test_failed_admin_bootstrap_closes_the_container(process, telegram, log_capture, capsys):
    process.identity.bootstrap_admins.side_effect = RuntimeError(MARKER)
    assert main.run([]) == 1
    assert telegram.methods == ["getMe"]
    assert failures(log_capture) == ["RuntimeError"]
    assert_closed(process)
    assert_no_leak(log_capture, capsys)


def test_failed_build_closes_the_container(process, monkeypatch, log_capture, capsys):
    monkeypatch.setattr(main, "build_application", MagicMock(side_effect=ValueError(TOKEN)))
    assert main.run([]) == 1
    assert failures(log_capture) == ["ValueError"]
    assert_closed(process)
    assert_no_leak(log_capture, capsys)


def test_failed_cleanup_is_reported(process, telegram, log_capture, capsys):
    telegram.on_request = lambda method: (
        signal.raise_signal(signal.SIGINT) if method == "setWebhook" else None
    )
    process.redis.aclose.side_effect = ConnectionError(MARKER)
    assert main.run([]) == 1
    assert failures(log_capture) == ["ConnectionError"]
    assert_closed(process)
    assert_no_leak(log_capture, capsys)


def test_port_in_use_closes_the_container(process, telegram, log_capture, capsys):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        process.settings.api_port = taken.getsockname()[1]
        assert main.run([]) == 1
    assert_closed(process)
    assert_no_leak(log_capture, capsys)


@pytest.mark.parametrize(
    ("error", "code"), [(RuntimeError(TOKEN), 1), (KeyboardInterrupt(TOKEN), 130)]
)
def test_server_error_shows_no_secret(process, monkeypatch, log_capture, capsys, error, code):
    server = MagicMock(side_effect=error)
    monkeypatch.setattr(main.uvicorn, "run", server)
    assert main.run([]) == code
    assert_no_leak(log_capture, capsys)


def test_server_options_come_from_settings(process, monkeypatch):
    server = MagicMock()
    monkeypatch.setattr(main, "uvicorn", SimpleNamespace(run=server))
    process.settings.api_host, process.settings.api_port = "0.0.0.0", 8443
    assert main.run([]) == 0
    options = server.call_args.kwargs
    assert (options["host"], options["port"], options["workers"]) == ("0.0.0.0", 8443, 1)


def test_unknown_argument_exits_2():
    with pytest.raises(SystemExit) as caught:
        main.run(["--polling"])
    assert caught.value.code == 2
