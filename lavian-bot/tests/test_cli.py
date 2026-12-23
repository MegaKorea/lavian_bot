import json
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import BaseModel

from lavian import cli
from tests.conftest import LogCapture

MARK = "SecretMarker"

pytestmark = pytest.mark.usefixtures("fake_env")


def _use_module(monkeypatch: pytest.MonkeyPatch, command: str, **attributes: object) -> None:
    module = ModuleType("fake_entry")
    vars(module).update(attributes)
    monkeypatch.setitem(sys.modules, "fake_entry", module)
    monkeypatch.setitem(cli.ENTRYPOINTS, command, "fake_entry:run")


@pytest.mark.parametrize("arguments", [["--polling", "-B"], [], ["đối số 😀", "--", ""]])
@pytest.mark.parametrize("exit_code", [0, 3])
def test_cli_dispatches_by_import_path(
    monkeypatch: pytest.MonkeyPatch, arguments: list[str], exit_code: int
) -> None:
    calls: list[list[str]] = []

    def run(argv: list[str]) -> int:
        calls.append(argv)
        return exit_code

    _use_module(monkeypatch, "bot", run=run)
    assert cli.main(["bot", *arguments]) == exit_code
    assert calls == [arguments]


def test_cli_reads_process_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_module(monkeypatch, "bot", run=len)
    monkeypatch.setattr(sys, "argv", ["lavian", "bot", "a", "b", "c"])
    assert cli.main() == 3


def test_cli_missing_entrypoint_module_exits_not_implemented(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(cli.ENTRYPOINTS, "worker", "lavian.worker.does_not_exist:run")
    assert cli.main(["worker"]) == 2
    out, err = capsys.readouterr()
    record = json.loads(out)
    assert record["event"] == "cli.not_implemented"
    assert record["reason"] == "lavian.worker.does_not_exist"
    assert err == ""


def test_cli_import_error_inside_module_not_masked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "broken_entry.py").write_text("import khong_ton_tai_xyz\n", "utf-8")
    monkeypatch.syspath_prepend(tmp_path)
    monkeypatch.setitem(cli.ENTRYPOINTS, "api", "broken_entry:run")
    with pytest.raises(ModuleNotFoundError) as caught:
        cli.main(["api"])
    assert caught.value.name == "khong_ton_tai_xyz"


def test_cli_missing_parent_package_not_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the process module itself may be absent; its package must exist."""
    monkeypatch.setitem(cli.ENTRYPOINTS, "api", "lavian.no_such_package.main:run")
    with pytest.raises(ModuleNotFoundError) as caught:
        cli.main(["api"])
    assert caught.value.name == "lavian.no_such_package"


@pytest.mark.parametrize("argv", [[], ["foo"], ["--help"]])
def test_cli_usage(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(argv) == 2
    assert capsys.readouterr().err == "usage: lavian {api,bot,worker} [arguments]\n"


def test_cli_module_without_run(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_module(monkeypatch, "bot")
    with pytest.raises(AttributeError, match="fake_entry"):
        cli.main(["bot"])


class _Payload(BaseModel):
    number: int


def _fail_with_cause(argv: list[str]) -> int:
    try:
        raise ValueError(MARK)
    except ValueError as cause:
        raise RuntimeError(MARK) from cause


def _fail_to_validate(argv: list[str]) -> int:
    """Pydantic quotes the wrong value, unlike the errors of our own settings."""
    _Payload.model_validate({"number": MARK})
    return 0


def _fail_to_import(argv: list[str]) -> int:
    raise ModuleNotFoundError(MARK, name=MARK)


@pytest.mark.parametrize(
    ("run", "error_type"),
    [
        (_fail_with_cause, "RuntimeError"),
        (_fail_to_validate, "ValidationError"),
        (_fail_to_import, "ModuleNotFoundError"),
    ],
)
def test_ac18_error_in_run_is_logged_without_its_message(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    run: Callable[[list[str]], int],
    error_type: str,
) -> None:
    _use_module(monkeypatch, "bot", run=run)
    assert cli.main(["bot"]) == 1
    out, err = capsys.readouterr()
    record = json.loads(out)
    assert (record["event"], record["error_type"]) == ("cli.failed", error_type)
    assert any(run.__name__ in frame for frame in record["frames"])
    assert err == ""
    assert MARK not in out


@pytest.mark.parametrize("error", [KeyboardInterrupt(), SystemExit(3)], ids=repr)
def test_cli_lets_an_interrupt_and_an_exit_pass(
    monkeypatch: pytest.MonkeyPatch, log_capture: LogCapture, error: BaseException
) -> None:
    def run(argv: list[str]) -> int:
        raise error

    _use_module(monkeypatch, "bot", run=run)
    with pytest.raises(type(error)):
        cli.main(["bot"])
    assert log_capture.records == []


@pytest.mark.parametrize("command", [["api"], ["bot", "--polling"], ["worker"]], ids=lambda c: c[0])
def test_ac18_invalid_settings_are_named_without_their_values(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    monkeypatch.delenv("REDIS_URL")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", MARK)
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", f"1,{MARK}")
    assert cli.main(command) == 2
    out, err = capsys.readouterr()
    first, *problems = err.splitlines()
    assert first == f"lavian {command[0]}: invalid configuration"
    assert sorted(line.split(":")[0].strip() for line in problems) == [
        "ADMIN_TELEGRAM_IDS",
        "RATE_LIMIT_PER_MINUTE",
        "REDIS_URL",
    ]
    assert "Field required" in err
    assert out == ""
    assert MARK not in err


@pytest.mark.parametrize("command", cli.ENTRYPOINTS)
def test_ac18_invalid_log_level_is_named_without_its_value(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    """The log level is read before the process starts, so apart from the other settings."""
    monkeypatch.setenv("LOG_LEVEL", MARK)
    assert cli.main([command]) == 2
    out, err = capsys.readouterr()
    first, problem = err.splitlines()
    assert first == f"lavian {command}: invalid configuration"
    assert problem.startswith("  LOG_LEVEL: ")
    assert out == ""
    assert MARK not in err


def test_cli_entrypoints_are_fixed() -> None:
    assert cli.ENTRYPOINTS == {
        "api": "lavian.api.main:run",
        "bot": "lavian.bot.runtime:run",
        "worker": "lavian.worker.celery_app:run",
    }
