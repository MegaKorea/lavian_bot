"""The polling process with PTB's real startup and shutdown; only HTTP requests are replaced."""

import asyncio
import json
import sys
import traceback
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from urllib.parse import parse_qs

import httpx
import pytest
import respx

from lavian import cli
from lavian.bot import runtime
from lavian.bot.container import build_container
from lavian.identity.service import IdentityService
from tests.conftest import FAKE_ENV

TOKEN = FAKE_ENV["TELEGRAM_BOT_TOKEN"]
ME = {"id": 123, "is_bot": True, "first_name": "Test", "username": "lavian_bot"}


class Telegram:
    """Answers the requests of the bot and stops the process once it is polling."""

    def __init__(self):
        self.requests = []
        self.failing = None
        self.error = httpx.Response(500, json={"ok": False, "description": "broken"})

    def __call__(self, request):
        method = request.url.path.rpartition("/")[2]
        body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.requests.append((method, body))
        if method == self.failing:
            return self.error
        if method == "getUpdates" and self.methods.count(method) == 1:
            asyncio.get_running_loop().call_later(0.05, sys.exit)
        result = {"getMe": ME, "getUpdates": []}.get(method, True)
        return httpx.Response(200, json={"ok": True, "result": result})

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
    container = build_container(settings, redis=MagicMock(aclose=AsyncMock()))
    container.engine = AsyncMock()
    container.identity = AsyncMock(spec=IdentityService)
    monkeypatch.setattr(runtime, "build_container", lambda _: container)
    return container


def assert_closed(container):
    container.redis.aclose.assert_awaited_once()
    container.engine.dispose.assert_awaited_once()


def failures(log_capture):
    return [r["error_type"] for r in log_capture.records if r["event"] == "bot.failed"]


def test_missing_polling_flag_exits_2(monkeypatch, capsys):
    build = MagicMock()
    monkeypatch.setattr(runtime, "build_container", build)
    assert runtime.run([]) == 2
    assert "lavian api" in capsys.readouterr().err
    build.assert_not_called()


def test_unknown_argument_exits_2(capsys):
    with pytest.raises(SystemExit) as caught:
        runtime.run(["--polling", "--webhook"])
    assert caught.value.code == 2


def test_polling_deletes_webhook_first_and_limits_update_types(telegram, services, log_capture):
    services.identity.bootstrap_admins.side_effect = lambda _: telegram.requests.append(
        ("bootstrap", {})
    )
    assert runtime.run(["--polling"]) == 0
    assert telegram.methods[:4] == ["getMe", "bootstrap", "deleteWebhook", "getUpdates"]
    services.identity.bootstrap_admins.assert_awaited_once_with([11])
    bodies = dict(reversed(telegram.requests))
    assert json.loads(bodies["getUpdates"]["allowed_updates"]) == ["message", "callback_query"]
    # Messages sent while the bot was down are still answered.
    assert bodies["deleteWebhook"].get("drop_pending_updates") in (None, "false")
    assert_closed(services)
    assert failures(log_capture) == []


@pytest.mark.parametrize("command", [["bot"], ["bot", "--polling"]], ids=["usage", "polling"])
def test_cli_runs_the_polling_process(telegram, services, command):
    assert cli.main(command) == (0 if "--polling" in command else 2)
    assert bool(telegram.requests) == ("--polling" in command)


def test_rejected_token_is_never_shown(telegram, services, log_capture, capsys):
    telegram.failing = "getMe"
    telegram.error = httpx.Response(401, json={"ok": False, "description": "Unauthorized"})
    assert runtime.run(["--polling"]) == 1
    assert failures(log_capture) == ["InvalidToken"]
    output = capsys.readouterr()
    for text in (log_capture.text, output.out, output.err):
        assert TOKEN not in text
    assert_closed(services)


@pytest.mark.parametrize("method", ["getMe", "deleteWebhook"])
def test_telegram_failure_closes_the_container(telegram, services, log_capture, capsys, method):
    telegram.failing = method
    assert runtime.run(["--polling"]) == 1
    assert "getUpdates" not in telegram.methods
    assert len(failures(log_capture)) == 1
    output = capsys.readouterr()
    assert TOKEN not in log_capture.text + output.out + output.err
    assert_closed(services)


def test_failed_admin_bootstrap_closes_the_container(telegram, services, log_capture):
    services.identity.bootstrap_admins.side_effect = RuntimeError("SecretMarker")
    assert runtime.run(["--polling"]) == 1
    assert telegram.methods == ["getMe"]
    assert failures(log_capture) == ["RuntimeError"]
    assert "SecretMarker" not in log_capture.text
    assert_closed(services)


def test_failed_build_closes_the_container(services, monkeypatch, log_capture):
    def build(container):
        raise ValueError("broken handler")

    monkeypatch.setattr(runtime, "build_application", build)
    assert runtime.run(["--polling"]) == 1
    assert failures(log_capture) == ["ValueError"]
    assert_closed(services)


def test_failed_shutdown_closes_the_container(services, monkeypatch, log_capture):
    """PTB does not call `post_shutdown` when stopping fails."""

    def run_polling(**options):
        raise RuntimeError("cannot stop")

    application = SimpleNamespace(run_polling=run_polling)
    monkeypatch.setattr(runtime, "build_application", lambda _: application)
    assert runtime.run(["--polling"]) == 1
    assert failures(log_capture) == ["RuntimeError"]
    assert_closed(services)


def test_failed_cleanup_is_reported(telegram, services, log_capture):
    services.redis.aclose.side_effect = ConnectionError("SecretMarker")
    assert runtime.run(["--polling"]) == 1
    assert failures(log_capture) == ["ConnectionError"]
    assert "SecretMarker" not in log_capture.text
    assert_closed(services)


@pytest.mark.parametrize("command", [runtime.run, lambda argv: cli.main(["bot", *argv])])
def test_ctrl_c_during_cleanup_does_not_show_the_token(
    telegram, services, log_capture, capsys, command
):
    telegram.failing = "getMe"
    telegram.error = httpx.Response(401, json={"ok": False, "description": "Unauthorized"})
    services.redis.aclose.side_effect = KeyboardInterrupt
    try:
        assert command(["--polling"]) == 130
    except KeyboardInterrupt:
        traceback.print_exc()  # what the interpreter would do
        pytest.fail("the interrupt escaped")
    finally:
        output = capsys.readouterr()
        assert TOKEN not in output.out + output.err + log_capture.text
