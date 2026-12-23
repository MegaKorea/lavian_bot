"""Behaviour of the configured model: AC-5, 6, 8, 10, 14, 19, 22 and 23 (opt-in, costs money)."""

import pytest

from tests.llm_eval.cases import CASES, Case

pytestmark = pytest.mark.llm_eval


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
async def test_model_behaviour(case: Case, evaluate) -> None:
    await evaluate(case.name, case.attempt)
