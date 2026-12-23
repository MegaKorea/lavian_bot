"""The local file with all replies of the abbreviation and injection cases (AC-25, AC-28).

It is for the person who reads them, and written only when `LLM_EVAL_REVIEW_FILE` is set. The file
must stay on the reader's machine and is deleted after reading, so it is refused in CI and in any
Git repository.
"""

import os
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, TextIO

import pytest

REVIEW_VARIABLE: Final = "LLM_EVAL_REVIEW_FILE"
REPOSITORY: Final = Path(__file__).resolve().parents[3]


@dataclass(slots=True)
class Exchange:
    """A message with the reply of the model and what the user got; None if it did not come."""

    message: str = field(repr=False)
    raw: str | None = field(default=None, repr=False)
    sent: str | None = field(default=None, repr=False)


def review_path(environ: Mapping[str, str], start: Path) -> Path | None:
    """Return where to write, or None when the variable is not set; fail for a refused path.

    A relative path starts at ``start``. Links are resolved before the path is judged.
    """
    value = environ.get(REVIEW_VARIABLE, "").strip()
    if not value:
        return None
    if "CI" in environ:
        _refuse("must not be set in CI, where the file could be kept or published")
    path = (start / Path(value).expanduser()).resolve()
    # The second test also finds other clones and work trees, and unusual spellings of a path.
    if path.is_relative_to(REPOSITORY) or any(
        (folder / ".git").exists() for folder in path.parents
    ):
        _refuse("must name a file outside of every Git repository")
    if path.exists():
        _refuse("names something that exists; delete it or choose another name")
    if not path.parent.is_dir():
        _refuse("must name a file in an existing folder")
    return path


def _refuse(reason: str) -> None:
    pytest.fail(f"{REVIEW_VARIABLE} {reason}", pytrace=False)


class ReviewFile:
    """Writes the replies of one case after the other; does nothing without a stream."""

    def __init__(self, stream: TextIO | None = None) -> None:
        self._stream = stream

    def add(self, case: str, exchanges: Sequence[Exchange]) -> None:
        if self._stream is None:
            return
        parts = [f"===== {case} ====="]
        for exchange in exchanges:
            same = exchange.sent is not None and exchange.sent == exchange.raw
            parts += [
                f"--- message\n{exchange.message}",
                f"--- reply of the model\n{_shown(exchange.raw)}",
                f"--- reply sent\n{'(the same)' if same else _shown(exchange.sent)}",
            ]
        self._stream.write("\n".join(parts) + "\n\n")
        # So that an interrupted run leaves everything that was paid for.
        self._stream.flush()


def _shown(reply: str | None) -> str:
    return "(none)" if reply is None else reply


@contextmanager
def open_review_file(environ: Mapping[str, str], start: Path) -> Iterator[ReviewFile]:
    path = review_path(environ, start)
    if path is None:
        yield ReviewFile()
        return
    # "x" and the mode: never follow or overwrite what appeared meanwhile, and only for the owner.
    with open(
        path,
        "x",
        encoding="utf-8",
        errors="backslashreplace",
        opener=lambda name, flags: os.open(name, flags, 0o600),
    ) as stream:
        yield ReviewFile(stream)
