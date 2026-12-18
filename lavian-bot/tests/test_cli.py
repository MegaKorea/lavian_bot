import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

from lavian import cli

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


def test_cli_error_in_run_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    def run(argv: list[str]) -> int:
        raise RuntimeError("failed")

    _use_module(monkeypatch, "bot", run=run)
    with pytest.raises(RuntimeError):
        cli.main(["bot"])


def test_cli_entrypoints_are_fixed() -> None:
    assert cli.ENTRYPOINTS == {
        "api": "lavian.api.main:run",
        "bot": "lavian.bot.runtime:run",
        "worker": "lavian.worker.celery_app:run",
    }
