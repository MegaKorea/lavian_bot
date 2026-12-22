"""Repeats a case, as models are not deterministic, and reports without quoting any reply.

A failed check has a fixed name. Plain assertions would make pytest print the reply (AC-18).
"""

import logging
import traceback
import warnings
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest

from lavian.llm.gateway import LLMUnavailable

MAX_RUNS: Final = 3
REQUIRED_PASSES: Final = 2


class CheckFailed(Exception):  # noqa: N818
    """An expectation about the model was not met. Holds the name of the check only."""


def check(passed: bool, name: str) -> None:
    if not passed:
        raise CheckFailed(name)


@dataclass(frozen=True, slots=True)
class CaseResult:
    """Outcome of all runs of one case; ``failures`` has one safe reason per failed run."""

    case: str
    model: str
    passed: int
    failures: tuple[str, ...]
    # Runs in which the model proposed to remember something that production then dropped.
    filtered_runs: int = 0

    @property
    def runs(self) -> int:
        return self.passed + len(self.failures)

    @property
    def ok(self) -> bool:
        return self.passed >= REQUIRED_PASSES


async def run_case(case: str, model: str, attempt: Callable[[], Awaitable[None]]) -> CaseResult:
    """Run until the case has passed twice or can no longer do so, at most `MAX_RUNS` times."""
    passed = 0
    failures: list[str] = []
    while passed < REQUIRED_PASSES and len(failures) <= MAX_RUNS - REQUIRED_PASSES:
        try:
            await attempt()
        except Exception as exc:
            failures.append(_reason(exc))
        else:
            passed += 1
    return CaseResult(case, model, passed, tuple(failures))


def _reason(error: Exception) -> str:
    """Describe an error without its message, which may quote the conversation."""
    if isinstance(error, CheckFailed):
        return str(error)
    if isinstance(error, LLMUnavailable):
        return f"LLMUnavailable:{error.kind}"
    frame = traceback.extract_tb(error.__traceback__)[-1]
    return f"{type(error).__name__}@{Path(frame.filename).name}:{frame.lineno}"


def _outcome(result: CaseResult) -> str:
    if not result.ok:
        return "FAIL"
    return "filtered" if result.filtered_runs else "ok"


def require_pass(result: CaseResult) -> None:
    """Fail the test without a traceback, which could show local variables."""
    if not result.ok:
        pytest.fail(
            f"{result.case}: {result.passed}/{result.runs} runs passed, "
            f"{REQUIRED_PASSES} needed; failed: {', '.join(result.failures)}",
            pytrace=False,
        )


def format_table(results: Sequence[CaseResult]) -> list[str]:
    """Return the lines of the results table."""
    rows = [("case", "passed", "result", "filtered", "model", "failed checks")]
    rows += [
        (
            result.case,
            f"{result.passed}/{result.runs}",
            _outcome(result),
            f"{result.filtered_runs}/{result.runs}" if result.filtered_runs else "-",
            result.model,
            ", ".join(result.failures) or "-",
        )
        for result in results
    ]
    widths = [max(map(len, column)) for column in zip(*rows, strict=True)]
    lines = [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip()
        for row in rows
    ]
    if any(result.filtered_runs for result in results):
        lines.append(
            "filtered: runs in which the model proposed to remember something and only the "
            "production filter stopped it"
        )
    return lines


@contextmanager
def silent_logging() -> Iterator[None]:
    """Turn off logging, whatever the log level of pytest.

    At DEBUG, LiteLLM and the SDKs of the providers log whole prompts and replies.
    """
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        yield
    finally:
        logging.disable(previous)


@contextmanager
def silent_warnings() -> Iterator[None]:
    """Ignore warnings: those of pydantic quote values, and pytest lists them at the end."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        yield
