"""Fixtures of the evals; TASK-001-23 uses them too.

Everything is skipped unless `-m llm_eval` was given, as each run costs money. The tests of the
harness itself have no marker, use none of these fixtures and run in CI.
"""

import os
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager

import pytest
from pydantic import SecretStr
from redis.asyncio import Redis

from lavian.core.config import Settings
from lavian.db.engine import DatabaseSettings
from lavian.llm.gateway import LLMGateway
from lavian.llm.litellm_gateway import LiteLLMGateway
from tests.db.conftest import migrated_database as migrated_database
from tests.llm_eval.environment import (
    DATABASE_VARIABLE,
    REDIS_VARIABLE,
    EvalConfig,
    missing_variables,
    require_test_redis,
    unreachable_service,
)
from tests.llm_eval.eval_user import (
    Attempt,
    EvalUser,
    OpenUser,
    ReplyRecorder,
    eval_user,
    run_with_new_users,
)
from tests.llm_eval.review_file import ReviewFile, open_review_file
from tests.llm_eval.runner import (
    CaseResult,
    format_table,
    require_pass,
    silent_logging,
    silent_warnings,
)

RESULTS = pytest.StashKey[list[CaseResult]]()

type Evaluate = Callable[[str, Attempt], Awaitable[None]]


@pytest.fixture(scope="session")
def eval_config(request: pytest.FixtureRequest) -> EvalConfig:
    """The model settings, or a skip that tells what is missing."""
    # First, so that an ordinary test run does not read the developer's .env.
    if "llm_eval" not in request.config.getoption("markexpr"):
        pytest.skip("calls a paid model; run with -m llm_eval")
    config = EvalConfig()
    if missing := missing_variables(config, os.environ):
        pytest.skip(f"the evals need {', '.join(missing)}")
    redis_url = os.environ[REDIS_VARIABLE]
    require_test_redis(redis_url)
    if service := unreachable_service(os.environ[DATABASE_VARIABLE], redis_url):
        pytest.skip(f"cannot connect to {service}")
    return config


@pytest.fixture
def eval_settings(
    eval_config: EvalConfig,  # before the database, which must not be created for a skip
    migrated_database: DatabaseSettings,
    settings: Settings,
) -> Settings:
    """Fake settings, except for the model, a temporary database and the test Redis."""
    return settings.model_copy(
        update={
            **eval_config.model_dump(exclude={"log_level"}),
            "database_url": migrated_database.database_url,
            "redis_url": SecretStr(os.environ[REDIS_VARIABLE]),
        }
    )


@pytest.fixture(scope="package")
def no_logging() -> Iterator[None]:
    """For all evals together: LiteLLM may still log in a thread after a test has ended."""
    with silent_logging():
        yield


@pytest.fixture
def llm_gateway(no_logging: None, eval_settings: Settings) -> Iterator[ReplyRecorder]:
    """The real model, with everything silenced that could print a prompt or a reply."""
    with silent_warnings():
        yield ReplyRecorder(LiteLLMGateway(eval_settings))


# For the whole session, as the suites share the file and it must not exist when it is opened.
# After `eval_config`, so that a skipped run neither judges the path nor creates the file.
@pytest.fixture(scope="session")
def review(eval_config: EvalConfig, pytestconfig: pytest.Config) -> Iterator[ReviewFile]:
    """The file for the person who reads the replies; writes nothing without the variable."""
    with open_review_file(os.environ, pytestconfig.invocation_params.dir) as review_file:
        yield review_file


@pytest.fixture
def open_user(eval_settings: Settings, llm_gateway: LLMGateway) -> OpenUser:
    """Opens a new registered employee without messages, memories or used quota."""

    @asynccontextmanager
    async def open_new() -> AsyncIterator[EvalUser]:
        redis = Redis.from_url(eval_settings.redis_url.get_secret_value())
        async with eval_user(eval_settings, redis, llm_gateway) as user:
            await user.register()
            yield user

    return open_new


@pytest.fixture
def evaluate(eval_config: EvalConfig, open_user: OpenUser, pytestconfig: pytest.Config) -> Evaluate:
    """Runs a case up to three times, adds it to the table and fails below two passes."""

    async def evaluate_case(name: str, attempt: Attempt) -> None:
        result = await run_with_new_users(name, eval_config.model_label, open_user, attempt)
        pytestconfig.stash.setdefault(RESULTS, []).append(result)
        require_pass(result)

    return evaluate_case


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    if results := config.stash.get(RESULTS, []):
        terminalreporter.section("LLM eval")
        for line in format_table(results):
            terminalreporter.write_line(line)
