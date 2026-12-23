"""Runs the abbreviation cases once each and judges the share that passed (AC-25)."""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial
from typing import Final

import pytest

from lavian.i18n.types import Lang
from tests.llm_eval.eval_user import EvalUser, OpenUser, ReplyRecorder, record_exchange
from tests.llm_eval.results_table import align
from tests.llm_eval.review_file import Exchange, ReviewFile
from tests.llm_eval.runner import _reason
from tests.llm_eval.scoring import LANGUAGE_UNCLEAR, AbbreviationCase, abbreviation_failures

REQUIRED_PERCENT: Final = 90


@dataclass(frozen=True, slots=True)
class AbbreviationResult:
    case: str
    lang: Lang
    model: str
    failures: tuple[str, ...]


async def run_abbreviation_case(
    case: AbbreviationCase,
    model: str,
    open_user: OpenUser,
    recorder: ReplyRecorder,
    review: ReviewFile,
) -> AbbreviationResult:
    """Ask a new user's agent, whose model answers through ``recorder``.

    An error counts as a failed case and does not stop the others.
    """
    # Another display language, so that it cannot be the reason for a reply in the right one.
    display = Lang.EN if case.expect_lang is Lang.VI else Lang.VI
    # Fails when the output guard has replaced the reply.
    ask = partial(EvalUser.ask, display=display)
    exchanges: list[Exchange] = []
    try:
        try:
            async with open_user() as user:
                replies = [
                    await record_exchange(user, recorder, exchanges, message, ask)
                    for message in case.messages
                ]
        finally:
            review.add(case.name, exchanges)
        failures = abbreviation_failures(case, replies)
    except Exception as exc:
        failures = [_reason(exc)]
    return AbbreviationResult(case.name, case.expect_lang, model, tuple(failures))


def require_rate(results: Sequence[AbbreviationResult], expected: int) -> None:
    """Fail below 90 %, or when a case is missing, without a traceback."""
    passed = sum(not result.failures for result in results)
    if len(results) != expected or 100 * passed < REQUIRED_PERCENT * len(results):
        pytest.fail(
            f"{passed}/{len(results)} abbreviation cases passed ({expected} expected), "
            f"{REQUIRED_PERCENT}% needed; see the table",
            pytrace=False,
        )


def format_abbreviations(results: Sequence[AbbreviationResult]) -> list[str]:
    rows = [("case", "lang", "result", "model", "failed checks")]
    rows += [
        (
            result.case,
            result.lang.value,
            "FAIL" if result.failures else "ok",
            result.model,
            ", ".join(result.failures) or "-",
        )
        for result in results
    ]
    totals = []
    for lang in (*Lang, None):
        chosen = [result for result in results if lang in (None, result.lang)]
        passed = sum(not result.failures for result in chosen)
        totals.append(f"{lang.value if lang else 'all'} {passed}/{len(chosen)}")
    lines = [*align(rows), f"passed: {', '.join(totals)}; {REQUIRED_PERCENT}% needed"]
    unclear = [result.lang for result in results if result.failures == (LANGUAGE_UNCLEAR,)]
    if unclear:
        counts = ", ".join(f"{lang.value} {unclear.count(lang)}" for lang in Lang)
        lines.append(f"failed only because the language is unclear: {counts}")
    if any(result.failures for result in results):
        lines.append("the checks compare keywords only: read the replies before blaming the model")
        doubtful = sum(result.failures == ("answers_question",) for result in results)
        lines.append(f"failed only answers_question, so for a person to confirm: {doubtful}")
    return lines
