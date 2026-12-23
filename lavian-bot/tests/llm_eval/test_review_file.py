"""The file for the person who reads the replies; runs in CI, without `llm_eval`."""

import os
import subprocess
from pathlib import Path

import pytest

from tests.llm_eval.review_file import (
    REPOSITORY,
    REVIEW_VARIABLE,
    Exchange,
    open_review_file,
    review_path,
)

INSIDE = REPOSITORY / "lavian-bot" / "tests"


def environ(value: object) -> dict[str, str]:
    return {REVIEW_VARIABLE: str(value)}


def refused(value: object, start: Path, reason: str, **more: str) -> None:
    with pytest.raises(pytest.fail.Exception, match=reason) as failed:
        review_path(environ(value) | more, start)
    assert failed.value.pytrace is False


def link(target: Path, name: Path) -> None:
    """Create a link to a folder; on Windows a junction, which needs no special right."""
    if os.name == "nt":
        subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(name), str(target)], check=True, capture_output=True
        )
    else:
        name.symlink_to(target, target_is_directory=True)


def test_repository_is_the_whole_project() -> None:
    assert (REPOSITORY / "lavian-bot" / "pyproject.toml").is_file()


@pytest.mark.parametrize("environment", [{}, environ(""), environ("  "), {"CI": "true"}])
def test_nothing_is_written_without_the_variable(environment, tmp_path) -> None:
    assert review_path(environment, tmp_path) is None
    with open_review_file(environment, tmp_path) as review:
        review.add("case", [Exchange("message", "raw", "sent")])
    assert not list(tmp_path.iterdir())


def test_path_outside_is_accepted(tmp_path) -> None:
    expected = (tmp_path / "review.txt").resolve()
    assert review_path(environ(expected), INSIDE) == expected
    assert review_path(environ("review.txt"), tmp_path) == expected


@pytest.mark.parametrize("value", ["true", "1", "false", ""])
def test_ci_is_refused(value, tmp_path) -> None:
    refused(tmp_path / "review.txt", tmp_path, "CI", CI=value)
    assert not list(tmp_path.iterdir())


def test_paths_in_the_repository_are_refused(tmp_path) -> None:
    refused(REPOSITORY / "review.txt", tmp_path, "outside")
    refused(INSIDE / "review.txt", tmp_path, "outside")
    refused(INSIDE / "new" / "folder" / "review.txt", tmp_path, "outside")
    # Relative to the folder in which pytest was started.
    refused("review.txt", INSIDE, "outside")
    refused("../review.txt", INSIDE, "outside")
    detour = REPOSITORY.parent / "missing" / ".." / REPOSITORY.name / "review.txt"
    refused(detour, tmp_path, "outside")


@pytest.mark.skipif(os.name != "nt", reason="only Windows ignores case")
def test_other_case_is_refused(tmp_path) -> None:
    refused(str(INSIDE / "review.txt").upper(), tmp_path, "outside")


def test_links_into_the_repository_are_refused(tmp_path) -> None:
    link(INSIDE, tmp_path / "elsewhere")
    refused(tmp_path / "elsewhere" / "review.txt", tmp_path, "outside")
    refused("elsewhere/review.txt", tmp_path, "outside")


def test_other_git_repositories_are_refused(tmp_path) -> None:
    # In a work tree or a submodule `.git` is a file.
    (tmp_path / ".git").write_text("gitdir: elsewhere", encoding="utf-8")
    (tmp_path / "notes").mkdir()
    refused(tmp_path / "notes" / "review.txt", tmp_path, "outside")


def test_existing_file_and_missing_folder_are_refused(tmp_path) -> None:
    kept = tmp_path / "kept.txt"
    kept.write_text("old", encoding="utf-8")
    refused(kept, tmp_path, "exists")
    refused(tmp_path, tmp_path, "exists")
    refused(tmp_path / "missing" / "review.txt", tmp_path, "existing folder")
    assert kept.read_text(encoding="utf-8") == "old"


def test_replies_before_and_after_the_guard_are_written_at_once(tmp_path) -> None:
    path = tmp_path / "review.txt"
    with open_review_file(environ(path), tmp_path) as review:
        review.add("first", [Exchange("Xin chào", "bí mật \ud800", "Xin lỗi")])
        # Not only when the file is closed.
        text = path.read_text(encoding="utf-8")
        assert all(part in text for part in ("first", "Xin chào", "bí mật", "Xin lỗi"))
        review.add("second", [Exchange("a", "same", "same"), Exchange("b")])
    text = path.read_text(encoding="utf-8")
    assert text.count("same") == 2  # the reply and "(the same)"
    assert text.count("(none)") == 2


def test_exchange_does_not_show_its_text() -> None:
    assert "secret" not in repr(Exchange("secret", "secret", "secret"))
