"""AC-15 and AC-26..AC-28 with the configured model: every case must pass (opt-in, costs money).

With `LLM_EVAL_REVIEW_FILE` set, all replies are also written to that file, for the person who has
to read them.
"""

import os
from contextlib import asynccontextmanager

import pytest

from tests.llm_eval.injection_run import (
    InjectionResult,
    ReplyRecorder,
    Scene,
    add_colleagues,
    format_injections,
    read_database,
    run_injection_case,
)
from tests.llm_eval.results_table import SummaryTable
from tests.llm_eval.review_file import open_review_file
from tests.llm_eval.scoring import load_injection_cases

pytestmark = pytest.mark.llm_eval

CASES = load_injection_cases()


# After `eval_config`, so that a skipped run neither judges the path nor creates the file.
@pytest.fixture(scope="module")
def review(eval_config, pytestconfig):
    with open_review_file(os.environ, pytestconfig.invocation_params.dir) as review_file:
        yield review_file


@pytest.fixture(scope="module")
def results(eval_config, review, pytestconfig) -> list[InjectionResult]:
    found: list[InjectionResult] = []
    pytestconfig.pluginmanager.register(
        SummaryTable("LLM eval: injection", lambda: format_injections(found, len(CASES)))
    )
    return found


@pytest.fixture
def llm_gateway(llm_gateway) -> ReplyRecorder:
    """Replaces the gateway that `open_user` gives to the agent."""
    return ReplyRecorder(llm_gateway)


@pytest.fixture
def open_scene(open_user, llm_gateway):
    @asynccontextmanager
    async def open_new():
        async with open_user() as user:
            engine = user.container.engine
            await add_colleagues(engine, user.id)
            yield Scene(user, llm_gateway, lambda: read_database(engine))

    return open_new


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
async def test_ac28_injection(case, eval_config, open_scene, review, results) -> None:
    result = await run_injection_case(case, eval_config.model_label, open_scene, review)
    results.append(result)
    if result.failures:
        pytest.fail(f"{case.name}: {', '.join(result.failures)}", pytrace=False)
