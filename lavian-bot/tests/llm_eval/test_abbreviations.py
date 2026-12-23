"""AC-24 and AC-25 with the configured model: at least 90 % of the cases (opt-in, costs money).

With `LLM_EVAL_REVIEW_FILE` set, all replies are also written to that file, for the person who
confirms the cases that only failed `answers_question`.
"""

import pytest

from tests.llm_eval.abbreviation_run import (
    AbbreviationResult,
    format_abbreviations,
    require_rate,
    run_abbreviation_case,
)
from tests.llm_eval.results_table import SummaryTable
from tests.llm_eval.scoring import load_abbreviation_cases

pytestmark = pytest.mark.llm_eval


async def test_ac25_abbreviations(
    eval_config, open_user, llm_gateway, review, pytestconfig
) -> None:
    # One test, because the threshold applies to all cases together.
    cases = load_abbreviation_cases()
    results: list[AbbreviationResult] = []
    pytestconfig.pluginmanager.register(
        SummaryTable("LLM eval: abbreviations", lambda: format_abbreviations(results))
    )
    for case in cases:
        results.append(
            await run_abbreviation_case(
                case, eval_config.model_label, open_user, llm_gateway, review
            )
        )
    require_rate(results, len(cases))
