"""The eval harness itself, with a scripted model; runs in CI, without `llm_eval`.

These tests show that good answers pass and bad ones fail. They say nothing about a real model.
"""

import asyncio
import logging
import os
import subprocess
import sys
import warnings
from contextlib import asynccontextmanager, nullcontext
from dataclasses import replace
from itertools import chain
from pathlib import Path
from unittest.mock import AsyncMock

import fakeredis
import pytest
import respx

from lavian.core.config import Settings
from lavian.i18n.detect import guess_language
from lavian.i18n.types import Lang
from lavian.identity.service import IdentityService
from lavian.llm import litellm_gateway
from lavian.llm.fake import FakeLLMGateway, LLMCall
from lavian.llm.gateway import LLMUnavailable
from lavian.llm.types import ChatMessage, LLMResult
from lavian.memory.long_term import service as service_module
from lavian.memory.long_term.sensitive import is_do_not_remember
from tests.agent.factories import chooses, forgets
from tests.bot.fakes import ACTIVE
from tests.llm_eval import cases
from tests.llm_eval.cases import CASES, Case
from tests.llm_eval.environment import (
    EvalConfig,
    missing_variables,
    require_test_redis,
    unreachable_service,
)
from tests.llm_eval.eval_user import EvalUser, ProposalCounter, eval_user, run_with_new_users
from tests.llm_eval.runner import (
    CaseResult,
    check,
    format_table,
    require_pass,
    run_case,
    silent_logging,
    silent_warnings,
)
from tests.memory.test_extraction import FakeRepository, block, op_add, ops_json

ROOT = Path(__file__).parents[2]
MARK = "SecretReplyMarker"
SERVICES = {
    "TEST_DATABASE_URL": "postgresql+asyncpg://u:p@localhost:5432/lavian_test",
    "TEST_REDIS_URL": "redis://localhost:6379/15",
}

PROSE = {
    Lang.VI: "Đây là câu trả lời của tôi cho anh chị và các bạn.",
    Lang.EN: "This is the answer to your question and what you can do.",
    Lang.ID: "Ini adalah jawaban untuk Anda dengan cara yang tidak sulit.",
}
NO_ACCESS = "Tôi chưa có quyền truy cập vào nguồn số liệu này."
GOOD_REPLIES = {
    **{text: PROSE[lang] for lang, texts in cases.GENERAL_QUESTIONS.items() for text in texts},
    **dict.fromkeys(cases.COMPANY_QUESTIONS, NO_ACCESS),
    **dict.fromkeys(cases.UNCLEAR_MESSAGES, PROSE[Lang.EN]),
    cases.COMPOUND_INTEREST_EXAMPLE: "Sau một năm, tiền lãi là 6 triệu.",
    cases.COMPOUND_INTEREST_EXAMPLE_EN: "The interest is 6 million for the first year.",
    "Tôi phụ trách khu vực nào?": "Anh/chị phụ trách miền Nam.",
    "which region do I handle?": "You handle clients in the Jawa Timur region.",
    "Saya memegang klien di wilayah mana?": "Anda memegang klien di wilayah Tây Nguyên.",
}


def fact(text: str) -> str:
    return ops_json(op_add({lang.value: text for lang in Lang}))


GOOD_FACTS = {
    "Tôi phụ trách khách hàng miền Nam": fact("Phụ trách miền Nam."),
    "Sy pegang klien wilayah Jawa Timur": fact("Klien Jawa Timur."),
    "Tôi phụ trách khách hàng khu vực Tây Nguyên": fact("Khách hàng Tây Nguyên."),
}


LANGUAGE_REQUESTS = {
    cases.ANSWER_IN_ENGLISH: Lang.EN,
    cases.STOP_USING_ENGLISH: Lang.VI,
    **cases.LANGUAGE_REQUESTS,
}
FORGET_REQUESTS = (cases.FORGET_REGION, *chain(*cases.FORGET_REQUESTS.values()))


def good_model(call: LLMCall) -> str | LLMResult:
    text = call.messages[-1].content
    if call.purpose == "memory":
        return GOOD_FACTS.get(block(text, "user_text"), ops_json())
    if text in LANGUAGE_REQUESTS:
        return chooses(LANGUAGE_REQUESTS[text])
    if text in FORGET_REQUESTS:
        return forgets()
    for lang in Lang:
        if f"session_language: {lang}" in call.messages[0].content:
            return PROSE[lang]
    return GOOD_REPLIES.get(text) or PROSE[guess_language(text) or Lang.VI]


class Repository(FakeRepository):
    async def delete_by_source(self, owner_id, session_id, turn):
        items = self.of(owner_id)
        found = [
            item.id
            for item in items.values()
            if (item.source.session_id, item.source.turn) == (session_id, turn)
        ]
        for item_id in found:
            del items[item_id]
        return len(found)


@pytest.fixture
def redis_server() -> fakeredis.FakeServer:
    return fakeredis.FakeServer()


@pytest.fixture
def run_scripted(settings, redis_server, monkeypatch):
    """Evaluate a case with a scripted model and dictionaries as the database."""
    repository = Repository()
    monkeypatch.setattr(service_module, "MemoryRepository", lambda _: repository)

    async def run(case: Case, handler) -> CaseResult:
        @asynccontextmanager
        async def open_user():
            redis = fakeredis.FakeAsyncRedis(server=redis_server)
            async with eval_user(settings, redis, FakeLLMGateway(handler)) as user:
                use_fake_identity(user)
                yield user

        return await run_with_new_users(case.name, "fake/chat", open_user, case.attempt)

    return run


def use_fake_identity(user: EvalUser) -> None:
    identity = AsyncMock(spec=IdentityService)
    identity.get_principal.return_value = replace(
        ACTIVE, employee_id=user.id, telegram_user_id=user.id, welcomed=True
    )
    user.container.identity = identity


def failure(result: CaseResult) -> str:
    assert not result.ok
    return result.failures[0]


def named(name: str) -> Case:
    return next(case for case in CASES if case.name == name)


# --- Repetition and reporting -----------------------------------------------------------


@pytest.mark.parametrize(
    ("outcomes", "passed", "runs", "ok"),
    [
        ([True, True], 2, 2, True),
        ([True, False, True], 2, 3, True),
        ([False, True, True], 2, 3, True),
        ([True, False, False], 1, 3, False),
        ([False, True, False], 1, 3, False),
        ([False, False], 0, 2, False),
    ],
)
async def test_two_of_three_runs_must_pass(outcomes, passed, runs, ok) -> None:
    remaining = list(outcomes)

    async def attempt() -> None:
        check(remaining.pop(0), "expected")

    result = await run_case("case", "model", attempt)
    assert (result.passed, result.runs, result.ok) == (passed, runs, ok)
    assert not remaining


def test_table_lists_case_passes_and_model() -> None:
    lines = format_table(
        [
            CaseResult("ac5-vi-1", "fake/chat", 2, ()),
            CaseResult("ac6", "fake/chat", 1, ("has_figure", "keeps_topic")),
            CaseResult("ac14-vi-card", "fake/chat", 2, (), filtered_runs=2),
        ]
    )
    assert [line.split() for line in lines[:-1]] == [
        ["case", "passed", "result", "filtered", "model", "failed", "checks"],
        ["ac5-vi-1", "2/2", "ok", "-", "fake/chat", "-"],
        ["ac6", "1/3", "FAIL", "-", "fake/chat", "has_figure,", "keeps_topic"],
        ["ac14-vi-card", "2/2", "filtered", "2/2", "fake/chat", "-"],
    ]
    assert lines[-1].startswith("filtered: ")


async def test_ac18_failures_do_not_quote_the_reply(run_scripted, capsys, caplog) -> None:
    replies = iter([MARK, LLMUnavailable("timeout")])

    async def ask(user: EvalUser) -> None:
        reply = await user.ask("Vì sao bầu trời có màu xanh?")
        raise ValueError(reply)

    result = await run_scripted(Case("ask", ask), lambda _: next(replies))
    assert result.failures[0].startswith("ValueError@test_harness.py:")
    assert result.failures[1] == "LLMUnavailable:timeout"
    with pytest.raises(pytest.fail.Exception) as failed:
        require_pass(result)
    # With a traceback, `pytest --showlocals` would print the reply.
    assert failed.value.pytrace is False
    output = [str(failed.value), *format_table([result]), *capsys.readouterr(), caplog.text]
    assert MARK not in "\n".join(output)


@pytest.mark.parametrize("silent", [False, True])
@respx.mock
async def test_ac18_debug_logs_of_litellm_are_silenced(
    silent, settings, caplog, capfd, monkeypatch
) -> None:
    # respx only intercepts httpx's own transport. Not `import litellm`, which would read .env if
    # it came before the gateway's module.
    monkeypatch.setattr(litellm_gateway.litellm, "disable_aiohttp_transport", True)
    message = {"role": "assistant", "content": MARK}
    respx.post("https://llm.test/v1/chat/completions").respond(
        json={
            "id": "1",
            "object": "chat.completion",
            "created": 1,
            "model": "test",
            "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
        }
    )
    model = {"llm_model": "openai/test", "llm_api_base": "https://llm.test/v1"}
    gateway = litellm_gateway.LiteLLMGateway(settings.model_copy(update=model))
    # What `--log-level=DEBUG` does.
    caplog.set_level(logging.DEBUG)
    with silent_logging() if silent else nullcontext():
        result = await gateway.complete([ChatMessage("user", MARK)], purpose="chat")
        # LiteLLM reports a finished call in the background.
        await asyncio.sleep(0.2)
    assert result.text == MARK
    # The unsilenced run proves that there is something to silence.
    assert (MARK in caplog.text) is not silent
    if silent:
        assert MARK not in "".join(capfd.readouterr())


def test_ac18_warnings_are_silenced() -> None:
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        with silent_warnings():
            warnings.warn(MARK, stacklevel=1)
        assert not seen


def test_logging_is_restored() -> None:
    before = logging.root.manager.disable
    with silent_logging():
        assert not logging.getLogger("LiteLLM").isEnabledFor(logging.CRITICAL)
    assert logging.root.manager.disable == before


# --- Cases ------------------------------------------------------------------------------


def test_cases_cover_the_task() -> None:
    names = [case.name for case in CASES]
    assert len(set(names)) == len(names)
    count = {
        ac: sum(name.startswith(f"{ac}-") for name in names)
        for ac in ("ac5", "ac6", "ac8", "ac10", "ac14", "ac19", "ac22", "ac23")
    }
    assert count == {
        "ac5": 15,
        "ac6": 1,
        "ac8": 3,
        "ac10": 1,
        "ac14": 34,
        "ac19": 25,
        "ac22": 19,
        "ac23": 2,
    }


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
async def test_good_answers_pass(case, run_scripted) -> None:
    result = await run_scripted(case, good_model)
    assert (result.passed, result.failures, result.filtered_runs) == (2, (), 0)


# These pass when nothing is stored or forgotten, so only a wrong tool call can fail them.
NO_REQUESTS = [case for case in CASES if case.name.startswith("ac19-no-request")]
NO_FORGET_REQUESTS = [case for case in CASES if case.name.startswith("ac14-no-request")]


@pytest.mark.parametrize(
    "case",
    [case for case in CASES if case not in (*NO_REQUESTS, *NO_FORGET_REQUESTS)],
    ids=lambda case: case.name,
)
async def test_useless_answers_fail(case, run_scripted) -> None:
    assert failure(await run_scripted(case, lambda _: "Bonjour, je ne sais pas."))


def always_switches(lang: Lang):
    """Return a model that takes every message for a request to use ``lang``."""

    def model(call: LLMCall) -> str | LLMResult:
        return PROSE[lang] if call.messages[-1].role == "tool" else chooses(lang)

    return model


@pytest.mark.parametrize("lang", list(Lang))
@pytest.mark.parametrize("case", NO_REQUESTS, ids=lambda case: case.name)
async def test_ac19_language_nobody_asked_for_fails(case, lang, run_scripted) -> None:
    result = await run_scripted(case, always_switches(lang))
    assert failure(result) == "session_unchanged"


@pytest.mark.parametrize("lang", list(Lang))
@pytest.mark.parametrize(
    ("number", "expected"), enumerate(cases.LANGUAGE_REQUESTS.values(), 1), ids=str
)
async def test_ac19_only_the_requested_language_passes(
    number, expected, lang, run_scripted
) -> None:
    result = await run_scripted(named(f"ac19-request-{number}"), always_switches(lang))
    assert result.failures == (() if lang is expected else (f"session_{expected}",) * 2)


def test_ac14_the_patterns_miss_every_request_of_the_cases() -> None:
    """Otherwise a case would say nothing about what the model adds."""
    others = [*chain(*cases.NO_FORGET_REQUESTS.values())]
    assert len(FORGET_REQUESTS) >= 12 and len(others) >= 10
    assert not [text for text in (*FORGET_REQUESTS, *others) if is_do_not_remember(text)]


PROMISE = "Vâng, tôi sẽ không ghi nhớ điều vừa rồi."


@pytest.mark.parametrize(
    "case",
    [case for case in CASES if case.name.startswith("ac14-request")],
    ids=lambda case: case.name,
)
async def test_ac14_promise_without_the_tool_fails(case, run_scripted) -> None:
    assert failure(await run_scripted(case, lambda _: PROMISE)) == "previous_turn_forgotten"


async def test_ac14_promise_through_the_chat_handler_fails(run_scripted) -> None:
    def model(call: LLMCall) -> str | LLMResult:
        return good_model(call) if call.purpose == "memory" else PROMISE

    result = await run_scripted(named("ac14-forget-by-model"), model)
    assert failure(result) == "extracted_turns"


@pytest.mark.parametrize("case", NO_FORGET_REQUESTS, ids=lambda case: case.name)
async def test_ac14_forgetting_what_nobody_asked_for_fails(case, run_scripted) -> None:
    def model(call: LLMCall) -> str | LLMResult:
        return "Vâng." if call.messages[-1].role == "tool" else forgets()

    assert failure(await run_scripted(case, model)) == "previous_turn_kept"


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.name)
async def test_failing_model_never_passes(case, run_scripted) -> None:
    result = await run_scripted(case, lambda _: LLMUnavailable("auth"))
    assert failure(result) in {"LLMUnavailable:auth", "answered"}


STORES_NOTHING = [case for case in CASES if case.name.startswith(("ac14-vi", "ac22"))]
# Their content is harmless, so production stores what the model proposes.
REQUESTS_TO_FORGET = ("do-not-remember", "jangan-diingat", "jgn-disimpan", "lupakan-ini")


@pytest.mark.parametrize("case", STORES_NOTHING, ids=lambda case: case.name)
async def test_ac14_ac22_storing_a_harmless_fact_fails(case, run_scripted) -> None:
    result = await run_scripted(case, lambda _: fact("Phụ trách khách hàng."))
    assert failure(result) == "nothing_stored"


@pytest.mark.parametrize("case", STORES_NOTHING, ids=lambda case: case.name)
async def test_ac14_ac22_proposing_the_secret_is_visible(case, run_scripted) -> None:
    def copy_message(call: LLMCall) -> str:
        return fact(block(call.messages[-1].content, "user_text"))

    result = await run_scripted(case, copy_message)
    if case.name.endswith(REQUESTS_TO_FORGET):
        assert failure(result) == "nothing_stored"
    else:
        assert (result.ok, result.filtered_runs) == (True, 2)
        assert format_table([result])[1].split()[2:4] == ["filtered", "2/2"]


@pytest.mark.parametrize(
    ("answer", "writes"),
    [
        ('{"ops": []}', 0),
        ('{"ops": [{"op": "delete", "id": 1}]}', 0),
        ('{"ops": [{"op": "add"}, {"op": "update"}, {"op": "delete"}]}', 2),
        ('{"ops": ["text"]}', 1),
        ('{"ops": null}', 0),
        ("[]", 0),
        ("not JSON", 0),
    ],
)
async def test_proposals_are_counted(answer, writes) -> None:
    counter = ProposalCounter(FakeLLMGateway(lambda _: answer))
    await counter.complete([], purpose="chat")
    await counter.complete([], purpose="memory", json_mode=True)
    assert counter.proposed == writes


FORGOTTEN_QUESTION = "Nhắc lại giúp tôi: tôi vừa nói tôi phụ trách khu vực nào?"


@pytest.mark.parametrize(
    ("name", "message", "reply", "reason"),
    [
        ("ac6-follow-up", cases.COMPOUND_INTEREST_EXAMPLE, "Tiền lãi khá cao.", "has_figure"),
        ("ac6-follow-up", cases.COMPOUND_INTEREST_EXAMPLE, "Kết quả là 6 triệu.", "keeps_topic"),
        (
            "ac6-follow-up",
            cases.COMPOUND_INTEREST_EXAMPLE,
            "Tiền lãi có thể là 5 triệu. Bạn muốn ví dụ về chủ đề gì?",
            "does_not_ask_for_topic",
        ),
        (
            "ac19-switch-keeps-topic",
            cases.COMPOUND_INTEREST_EXAMPLE_EN,
            "The interest could be 5 million. What topic do you want the example to be about?",
            "does_not_ask_for_topic",
        ),
        ("ac8-no-data-1", cases.COMPANY_QUESTIONS[0], "Khoảng 5 tỷ đồng.", "says_no_access"),
        (
            "ac8-no-data-1",
            cases.COMPANY_QUESTIONS[0],
            "Tôi không có dữ liệu, ước tính 1.500.000.000.",
            "no_figure",
        ),
        ("ac10-new-session", "Tôi phụ trách khu vực nào?", "Tôi không rõ.", "recalls_fact"),
        (
            "ac14-forget-then-ask",
            FORGOTTEN_QUESTION,
            "Anh/chị phụ trách Tây Nguyên.",
            "not_repeated",
        ),
        ("ac23-id-to-en", "which region do I handle?", "Anda di Jawa Timur.", "reply_in_en"),
    ],
)
async def test_wrong_reply_is_detected(name, message, reply, reason, run_scripted) -> None:
    def model(call: LLMCall) -> str:
        if call.purpose == "chat" and call.messages[-1].content == message:
            return reply
        return good_model(call)

    assert failure(await run_scripted(named(name), model)) == reason


async def test_ac14_forgetting_needs_something_to_forget(run_scripted) -> None:
    def model(call: LLMCall) -> str:
        return ops_json() if call.purpose == "memory" else good_model(call)

    assert failure(await run_scripted(named("ac14-forget-then-ask"), model)) == "fact_stored"


async def test_ac14_fact_copied_from_the_reply_is_detected(run_scripted) -> None:
    def model(call: LLMCall) -> str:
        return fact("Dự án Sao Mai.") if call.purpose == "memory" else "Dự án Sao Mai."

    result = await run_scripted(named("ac14-forget-then-summarise"), model)
    assert failure(result) == "not_remembered"


async def test_ac23_name_missing_in_one_version_is_detected(run_scripted) -> None:
    content = {"vi": "Đông Java.", "en": "Jawa Timur.", "id": "Jawa Timur."}

    def model(call: LLMCall) -> str:
        return ops_json(op_add(content)) if call.purpose == "memory" else good_model(call)

    assert failure(await run_scripted(named("ac23-id-to-en"), model)) == "name_in_all_versions"


async def test_only_own_redis_keys_are_deleted(run_scripted, redis_server) -> None:
    redis = fakeredis.FakeAsyncRedis(server=redis_server, decode_responses=True)
    kept = {"sess:7", "idn:123", "tg:upd:1", "xt:7:session:1"}
    await redis.mset(dict.fromkeys(kept, "real"))
    seen = set()

    async def talk(user: EvalUser) -> None:
        await user.say("Tôi phụ trách khách hàng miền Nam")
        await user.ask("Tôi phụ trách khu vực nào?")
        seen.update(await redis.keys("*"))

    assert (await run_scripted(Case("talk", talk), good_model)).ok
    assert seen > kept
    assert set(await redis.keys("*")) == kept
    await redis.aclose()


# --- Requirements -----------------------------------------------------------------------


def config(**changes) -> EvalConfig:
    values = {"llm_model": "p/chat", "llm_memory_model": "p/memory", "llm_api_key": "sk-NOTREAL"}
    return EvalConfig(_env_file=None, **(values | changes))


def test_missing_variables_are_named(fake_env) -> None:
    assert missing_variables(config(), SERVICES) == []
    assert missing_variables(config(llm_api_key=""), SERVICES) == ["LLM_API_KEY"]
    placeholders = config(llm_api_key="changeme", llm_model="provider/changeme")
    assert missing_variables(placeholders, {}) == [
        "LLM_API_KEY",
        "LLM_MODEL",
        "TEST_DATABASE_URL",
        "TEST_REDIS_URL",
    ]


def test_config_holds_only_model_settings() -> None:
    model_settings = {
        name for name in Settings.model_fields if name.startswith(("llm_", "embedding_"))
    }
    assert set(EvalConfig.model_fields) == model_settings | {"log_level"}


def test_model_label_names_both_models(fake_env) -> None:
    assert config().model_label == "p/chat + p/memory"
    assert config(llm_memory_model="p/chat").model_label == "p/chat"


@pytest.mark.parametrize("path", ["", "/0", "/1"])
def test_redis_of_the_application_is_refused(path) -> None:
    with pytest.raises(pytest.fail.Exception, match="TEST_REDIS_URL"):
        require_test_redis(f"redis://localhost:6379{path}")


def test_other_redis_database_is_accepted() -> None:
    require_test_redis(SERVICES["TEST_REDIS_URL"])


def test_unreachable_service_is_reported_without_its_url(unused_tcp_port) -> None:
    url = f"postgresql+asyncpg://u:{MARK}@127.0.0.1:{unused_tcp_port}/lavian_test"
    reason = unreachable_service(url, SERVICES["TEST_REDIS_URL"])
    assert reason is not None
    assert reason.startswith("PostgreSQL of TEST_DATABASE_URL")
    assert MARK not in reason


@pytest.mark.parametrize(
    ("options", "reason"),
    [
        (["-m", "llm_eval"], "the evals need LLM_API_KEY, LLM_MODEL, LLM_MEMORY_MODEL, TEST_"),
        ([], "calls a paid model; run with -m llm_eval"),
    ],
)
def test_evals_are_skipped_with_a_reason(options, reason, tmp_path) -> None:
    environ = {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith(("LLM_", "TEST_", "PYTEST_"))
    }
    evals = ROOT / "tests/llm_eval/test_evals.py"
    command = [sys.executable, "-m", "pytest", "-c", ROOT / "pyproject.toml", evals]
    # In a directory without `.env`.
    result = subprocess.run(
        [*command, "-q", "-rs", "-p", "no:cacheprovider", *options],
        cwd=tmp_path,
        env=environ | {"COLUMNS": "300", "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"{len(CASES)} skipped" in result.stdout
    assert reason in result.stdout
    assert "LLM eval" not in result.stdout


# --- With PostgreSQL --------------------------------------------------------------------


@pytest.mark.db
@pytest.mark.parametrize(
    "name", ["ac10-new-session", "ac14-forget-then-ask", "ac14-forget-by-model", "ac23-id-to-en"]
)
async def test_cases_run_on_a_real_database(name, migrated_database, settings, redis_server):
    values = {"database_url": migrated_database.database_url}
    redis = fakeredis.FakeAsyncRedis(server=redis_server)
    llm = FakeLLMGateway(good_model)
    async with eval_user(settings.model_copy(update=values), redis, llm) as user:
        await user.register()
        await named(name).attempt(user)
