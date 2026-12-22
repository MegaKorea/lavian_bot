"""Handler discovery, command registration and the imports of the Telegram adapter."""

import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telegram.ext import TypeHandler

from lavian.bot import app as app_module
from lavian.bot.app import build_application
from lavian.bot.commands import add_command
from lavian.bot.container import build_container
from lavian.bot.gates import Gates
from tests.bot.fakes import USER, RecordingBot


@pytest.fixture
def container(settings, fake_redis):
    return build_container(settings, redis=fake_redis)


@pytest.fixture
def install(monkeypatch):
    """Replace the handler package by the given modules; an exception fails the import."""

    def replace_modules(modules):
        def load(name):
            if isinstance(modules[name], Exception):
                raise modules[name]
            return modules[name]

        names = [SimpleNamespace(name=name) for name in modules]
        monkeypatch.setattr(
            app_module, "pkgutil", SimpleNamespace(iter_modules=lambda *args: names)
        )
        monkeypatch.setattr(app_module, "import_module", load)

    return replace_modules


def test_discovery_order_is_deterministic(container, install):
    calls = []

    def module(name, **attributes):
        def register(app, container):
            calls.append(name)

        return SimpleNamespace(__name__=name, register=register, **attributes)

    install(
        {
            "z": module("z", ORDER=1),
            "b": module("b", ORDER=1),
            "last": module("last", ORDER=2),
            "no_order": module("no_order"),
            "no_register": SimpleNamespace(__name__="no_register"),
        }
    )
    build_application(container, bot=RecordingBot())
    assert calls == ["no_order", "b", "z", "last"]


def failing_register(app, container):
    raise RuntimeError("broken")


@pytest.mark.parametrize(
    "module",
    [RuntimeError("broken"), SimpleNamespace(__name__="bad", register=failing_register)],
    ids=["import", "register"],
)
def test_broken_handler_module_prevents_startup(container, install, module):
    install({"bad": module})
    with pytest.raises(RuntimeError, match="broken"):
        build_application(container, bot=RecordingBot())


def test_gates_run_before_every_handler(container):
    app = build_application(container, bot=RecordingBot())
    first, *others = sorted(app.handlers)
    assert first == -1 and others
    (gate,) = app.handlers[first]
    assert isinstance(gate, TypeHandler) and isinstance(gate.callback, Gates)


@pytest.mark.parametrize("name", ["hello", "not valid"])
def test_refused_command_adds_no_handler(container, install, name):
    install({})
    app = build_application(container, bot=RecordingBot())
    add_command(app, container.registry, "hello", AsyncMock(), "cmd.help.desc")
    with pytest.raises(ValueError):
        add_command(app, container.registry, name, AsyncMock(), "cmd.help.desc")
    assert len(app.handlers[0]) == 1
    assert list(container.registry.commands) == ["hello"]


@pytest.mark.parametrize(
    ("text", "calls"), [("/hello", 1), ("/HELLO", 1), ("/hello@lavian_bot", 1), ("/hello@other", 0)]
)
async def test_added_command_runs_once(adapter, text, calls):
    callback = AsyncMock()
    add_command(adapter.app, adapter.container.registry, "hello", callback, "cmd.help.desc")
    await adapter.dispatch(USER, text)
    assert callback.await_count == calls
    assert not adapter.bot.texts


def test_adapter_does_not_import_celery():
    code = "import sys, lavian.bot.app; sys.exit('celery' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
