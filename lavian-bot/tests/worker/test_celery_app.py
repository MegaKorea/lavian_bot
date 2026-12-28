"""Configuration, start and end of the worker process (AC-10, AC-18)."""

import logging
import os
import subprocess
import sys
from datetime import datetime, timedelta
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from celery import signals
from pydantic import SecretStr

from lavian.core.logging import AllowlistFormatter
from lavian.worker import celery_app, tasks
from lavian.worker.celery_app import _celery_config, app, check_redis_url, run
from tests.conftest import FAKE_ENV


@pytest.fixture(autouse=True)
def _no_services_left(monkeypatch):
    monkeypatch.setattr(celery_app, "_services", None)
    yield
    celery_app.dispose_services()


def test_configuration(settings):
    conf = app.conf
    assert conf.broker_url == settings.celery_broker_url.get_secret_value()
    assert conf.timezone == settings.timezone
    assert conf.task_acks_late is True
    assert conf.worker_prefetch_multiplier == 1
    assert conf.task_ignore_result is True
    assert conf.worker_hijack_root_logger is False
    limits = (tasks.extract_memory.soft_time_limit, tasks.extract_memory.time_limit)
    assert (tasks.extract_memory.max_retries, *limits) == (2, 60, 75)
    assert settings.memory_extract_timeout_seconds < limits[0]


def test_purge_is_scheduled_at_three_in_the_configured_time_zone(settings):
    [entry] = _celery_config()["beat_schedule"].values()
    assert entry["task"] == "lavian.purge_blocked_memories"
    schedule = entry["schedule"]
    schedule.app = app
    zone = ZoneInfo("Asia/Ho_Chi_Minh")
    schedule.nowfun = lambda: datetime(2026, 1, 1, 2, 0, tzinfo=zone)
    last_run = datetime(2025, 12, 31, 3, 0, tzinfo=zone)
    assert schedule.remaining_estimate(last_run) == timedelta(hours=1)


def test_ac3_sweep_is_scheduled_only_with_documents(settings):
    settings.embedding_model = "openai/embedding"
    schedule = _celery_config()["beat_schedule"]
    assert schedule.keys() == {"purge-blocked-memories", "sweep-documents"}
    assert schedule["sweep-documents"] == {
        "task": tasks.sweep_documents.name,
        "schedule": timedelta(minutes=5),
    }


@pytest.mark.parametrize(
    ("selected", "consumed"),
    [
        (None, {"celery", "documents"}),
        ("celery", {"celery"}),
        ("documents", {"documents"}),
    ],
)
def test_worker_takes_tasks_from_both_queues_unless_told_otherwise(settings, selected, consumed):
    queues = app.amqp.Queues(_celery_config()["task_queues"])
    if selected:
        queues.select(selected)
    assert queues.consume_from.keys() == consumed


def test_limits_of_a_document_follow_the_setting(tmp_path):
    code = """
from lavian.worker import tasks
for task in (tasks.ingest_document, tasks.extract_memory, tasks.sweep_documents):
    print(task.soft_time_limit, task.time_limit)
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        env=os.environ | FAKE_ENV | {"DOCUMENT_PROCESS_TIMEOUT_SECONDS": "1000"},
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
        cwd=tmp_path,
    )
    assert result.stdout.split("\n")[:3] == ["1060 1120", "60 75", "None None"]


def test_import_needs_no_settings_and_starts_nothing(tmp_path):
    code = """
import asyncio, os, socket, sys
for name in ("DATABASE_URL", "REDIS_URL", "CELERY_BROKER_URL", "TELEGRAM_BOT_TOKEN"):
    os.environ.pop(name, None)
def fail(*args, **kwargs):
    raise AssertionError("connected or created a loop")
asyncio.new_event_loop = socket.socket.connect = fail
import lavian.worker.celery_app as module, lavian.worker.tasks
assert module._services is None
for _ in range(2):  # invalid settings are an error every time, never Celery's defaults
    try:
        module.app.conf.broker_url
    except ValueError:
        pass
    else:
        raise AssertionError("configured without settings")
# Of the bot only what a report needs, neither its handlers nor its services.
assert {name for name in sys.modules if name.startswith("lavian.bot.")} == {
    "lavian.bot.document_keyboards", "lavian.bot.document_texts", "lavian.bot.sender"
}
"""
    subprocess.run([sys.executable, "-c", code], check=True, timeout=120, cwd=tmp_path)


def test_services_are_built_once_per_process(settings):
    with pytest.raises(RuntimeError):
        celery_app.worker_services()
    signals.worker_process_init.send(sender=None)
    services = celery_app.worker_services()
    signals.worker_process_init.send(sender=None)
    assert celery_app.worker_services() is services
    # A stalled reply to a lock request must not use up the life of the lock.
    options = services.redis.connection_pool.connection_kwargs
    assert options["socket_timeout"] == options["socket_connect_timeout"] == 5


def test_dispose_is_idempotent_and_runs_on_worker_shutdown(settings, monkeypatch):
    signals.worker_shutdown.send(sender=None)  # as in the parent process of prefork
    for signal in (signals.worker_process_shutdown, signals.worker_shutdown):
        redis, engine = AsyncMock(), AsyncMock()
        services = celery_app.build_services(settings, redis=redis, engine=engine)
        monkeypatch.setattr(celery_app, "_services", services)
        for _ in range(2):
            responses = signal.send(sender=None)
            assert [error for _, error in responses if error is not None] == []
        redis.aclose.assert_awaited_once()
        engine.dispose.assert_awaited_once()
        assert services.loop.is_closed()


def test_loop_is_closed_when_a_connection_cannot_be(settings, monkeypatch):
    redis, engine = AsyncMock(), AsyncMock()
    redis.aclose.side_effect = OSError
    services = celery_app.build_services(settings, redis=redis, engine=engine)
    monkeypatch.setattr(celery_app, "_services", services)
    with pytest.raises(OSError):
        celery_app.dispose_services()
    engine.dispose.assert_awaited_once()
    assert services.loop.is_closed()


def test_ac18_celery_does_not_install_its_own_log_handlers(settings):
    task_logger = logging.getLogger("celery.task")
    before = task_logger.handlers[:]
    responses = signals.setup_logging.send(sender=None)
    # Celery keeps its hands off as soon as somebody listens to this signal.
    assert responses == [(celery_app.setup_logging, None)]
    assert any(isinstance(h.formatter, AllowlistFormatter) for h in logging.getLogger().handlers)
    assert task_logger.handlers == before
    assert task_logger.propagate


BAD_REDIS_URLS = [
    "redis://:brSECRET/x@localhost:1/1",
    "redis://:brSECRET?x@localhost:1/1",
    "redis://:brSECRET#x@localhost:1/1",
    # What precedes the "/" is a valid port, so the rest of the password looks like a path.
    "redis://:12/brSECRET@localhost:1/1",
    "redis://user:12/brSECRET@localhost:1/1",
    "redis://user:12?brSECRET@localhost:1/1",
    "redis://user:12#brSECRET@localhost:1/1",
    "redis://:brSECRET@localhost:brSECRET/1",
    "redis://:brSECRET@localhost:99999/1",
    "redis://:brSECRET@[::1/1",
    "redis://:brSECRET@localhost:1/brSECRET",
    "redis://:brSECRET@localhost:1/1?brSECRET=1",
    # Kombu takes what follows the ";" for another server.
    "redis://:12;brSECRET@localhost:1/1",
    "redis://:brSECRET;x@localhost:1/1",
    "redis://localhost:1/1;redis://:brSECRET@localhost:2/1",
    "rediss://:brSECRET@localhost:1/1?ssl_cert_reqs=bogus",
    "rediss://:brSECRET@localhost:1/1?ssl_cert_reqs=brSECRET",
    "redsi://:brSECRET@localhost:1/1",
    "amqp://user:brSECRET@localhost:1//",
    "brSECRET",
    "redis://",
]


@pytest.mark.parametrize("url", BAD_REDIS_URLS)
def test_ac18_malformed_redis_url_is_not_quoted(url):
    with pytest.raises(ValueError, match="CELERY_BROKER_URL must look like") as error:
        check_redis_url("CELERY_BROKER_URL", SecretStr(url))
    assert "SECRET" not in str(error.value)
    assert error.value.__context__ is None
    assert error.value.__cause__ is None


@pytest.mark.parametrize(
    "url",
    [
        "redis://localhost:6379/1",
        "redis://localhost",
        "redis://:p%2Fw%23%3B@localhost:6379/1",
        "redis://:100%zz@localhost:6379/1",  # not an escape, so clients take it literally
        "rediss://user:p@h:6379/1?ssl_cert_reqs=required",
    ],
)
def test_valid_redis_url_is_kept(url):
    assert check_redis_url("REDIS_URL", SecretStr(url)) == url


@pytest.mark.parametrize(
    "url",
    ["redis://:brSECRET/x@localhost:1/1", "redsi://:brSECRET@localhost:1/1"],
)
@pytest.mark.parametrize(
    "command",
    [
        ["lavian.cli", "worker"],
        ["celery", "-A", "lavian.worker.celery_app", "beat"],
        ["celery", "-A", "lavian.worker.celery_app", "worker", "--pool=solo"],
    ],
    ids=["lavian worker", "celery beat", "celery worker"],
)
def test_ac18_commands_do_not_print_a_malformed_broker_url(tmp_path, command, url):
    result = subprocess.run(
        [sys.executable, "-m", *command],
        env=os.environ | FAKE_ENV | {"CELERY_BROKER_URL": url, "PYTHONUTF8": "1"},
        cwd=tmp_path,
        capture_output=True,
        encoding="utf-8",
        timeout=120,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "CELERY_BROKER_URL must look like" in output
    assert "SECRET" not in output


@pytest.mark.parametrize(
    ("name", "url"),
    [
        ("database_url", "postgresql://user:brSECRET@localhost/db"),
        ("database_url", "brSECRET"),
        ("redis_url", "redis://:brSECRET/x@localhost:1/0"),
        ("celery_broker_url", "redis://:brSECRET/x@localhost:1/1"),
    ],
)
def test_run_refuses_urls_the_services_cannot_use(cli, settings, capsys, name, url):
    setattr(settings, name, SecretStr(url))
    assert run([]) == 2
    captured = capsys.readouterr()
    assert "must look like" in captured.err
    assert "SECRET" not in captured.out + captured.err
    assert cli.calls == []


class FakeCli:
    def __init__(self, code=0) -> None:
        self.calls = []
        self.code = code

    def main(self, *, args, prog_name):
        self.calls.append(args)
        raise SystemExit(self.code)


@pytest.fixture
def cli(settings, monkeypatch):
    fake = FakeCli()
    monkeypatch.setattr(celery_app, "celery_cli", fake)
    return fake


COMMAND = ["--app", "lavian.worker.celery_app", "worker"]


@pytest.mark.parametrize(
    ("argv", "added"),
    [
        ([], ["--pool=solo"]),
        (["-l", "INFO"], ["--pool=solo"]),
        (["--pool=threads"], []),
        (["--pool", "solo"], []),
        (["-P", "solo"], []),
        (["-Psolo"], []),
    ],
)
def test_run_defaults_to_solo_pool_on_windows(cli, monkeypatch, argv, added):
    given = argv[:]
    monkeypatch.setattr(sys, "platform", "win32")
    assert run(argv) == 0
    monkeypatch.setattr(sys, "platform", "linux")
    assert run(argv) == 0
    assert cli.calls == [COMMAND + argv + added, COMMAND + argv]
    assert argv == given


@pytest.mark.parametrize("option", ["-B", "--beat"])
def test_beat_inside_the_worker_is_refused_on_windows(cli, monkeypatch, capsys, option):
    monkeypatch.setattr(sys, "platform", "win32")
    assert run([option]) == 2
    assert "separate process" in capsys.readouterr().err
    assert cli.calls == []
    monkeypatch.setattr(sys, "platform", "linux")
    assert run([option]) == 0
    assert cli.calls == [[*COMMAND, option]]


@pytest.mark.parametrize(("code", "expected"), [(None, 0), (0, 0), (2, 2), ("message", 1)])
def test_run_returns_the_exit_code(cli, code, expected):
    cli.code = code
    assert run([]) == expected


def test_run_refuses_a_timeout_beyond_the_soft_limit(cli, settings, capsys):
    settings.memory_extract_timeout_seconds = 60
    assert run([]) == 2
    assert "MEMORY_EXTRACT_TIMEOUT_SECONDS" in capsys.readouterr().err
    assert cli.calls == []


@pytest.mark.parametrize(
    ("model", "parse", "code"),
    [
        ("openai/embedding", 599, 0),
        ("openai/embedding", 600, 2),
        ("openai/embedding", 700, 2),
        # Without documents nothing reads files, and the worker starts as it always did.
        (None, 700, 0),
    ],
)
def test_run_refuses_a_parse_timeout_beyond_that_of_the_whole_process(
    cli, settings, capsys, model, parse, code
):
    settings.embedding_model = model
    settings.document_parse_timeout_seconds = parse
    assert run([]) == code
    assert ("DOCUMENT_PARSE_TIMEOUT_SECONDS" in capsys.readouterr().err) == bool(code)
    assert bool(cli.calls) == (code == 0)
