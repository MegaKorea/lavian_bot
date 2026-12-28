"""Answers from company documents in the chat: sources, open conversation, memory and logs.

The model, the search and the check of the rights are fakes. `tests/db/test_chat_handler.py` checks
the conversation against the rights in PostgreSQL.
"""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import DEFAULT, AsyncMock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from telegram import LinkPreviewOptions
from telegram.error import TimedOut

from lavian.agent.runner import AgentRunner
from lavian.agent.tools.registry import ToolRegistry
from lavian.i18n.translate import t, welcome_text
from lavian.i18n.types import Lang
from lavian.knowledge.search import EmbeddingModelChanged
from lavian.llm.gateway import LLMUnavailable
from tests.agent.factories import forgets
from tests.agent.test_citations import passage
from tests.agent.test_documents import FakeSearch, searches
from tests.bot.fakes import USER
from tests.bot.test_chat import (
    ACK,
    BUSY,
    DB_ERROR,
    FORGET,
    HINT,
    MARK,
    OTHER,
    RETRY,
    Chat,
    eventually,
    hang,
    records,
)

LEAVE_ID, OLD_LEAVE_ID, ALLOWANCE_ID = 10, 20, 30
QUESTION = "Tôi được bao nhiêu ngày phép?"
LEAVE = passage(1, LEAVE_ID)
OLD_LEAVE = passage(2, OLD_LEAVE_ID, title="Quy định cũ", place=("page", "2"))
ALLOWANCE = passage(3, ALLOWANCE_ID, title="Phụ cấp", content="Phụ cấp ăn trưa 730.000 đồng.")
ANSWER = "Anh/chị được 14 ngày phép [S1]."
ANSWER_TEXT = "Anh/chị được 14 ngày phép."
SOURCE = "Nguồn: Quy định nghỉ phép 2027, trang 3."
TWO_SOURCES = [
    "Nguồn:",
    "[1] Quy định nghỉ phép 2027 (nạp ngày 23/12/2026), trang 3",
    "[2] Quy định cũ (nạp ngày 23/12/2026), trang 2",
]
SUMMARIZE = "tóm tắt lại giúp tôi"
SUMMARY = "Tóm lại là 14 ngày."


class Rights:
    """Stands in for `DocumentAccess`: everything is readable except what a test takes away."""

    def __init__(self) -> None:
        self.unreadable = set()
        self.calls = []
        self.error = None

    async def readable(self, employee_id, document_ids):
        self.calls.append((employee_id, set(document_ids)))
        if self.error:
            raise self.error
        return frozenset(document_ids) - self.unreadable


class DocumentChat(Chat):
    """`Chat` with company documents turned on."""

    def __init__(self, settings, redis) -> None:
        settings.embedding_model = "fake/embedding"
        self.search = FakeSearch()
        self.rights = Rights()
        super().__init__(settings, redis)
        self.container.document_access = self.rights

    def use_tools(self, tools):
        self.container.agent_runner = AgentRunner(
            self.llm, self.memory, self.container.settings, tools, self.search
        )

    async def ask(self, text, *passages, answer=ANSWER):
        """Send a question that the model answers after a search with this result."""
        self.search.results.append(list(passages))
        self.llm.add(searches())
        self.llm.add(answer)
        return await self.say(text)

    async def say_general(self, text, answer):
        """Send a message that the model answers without a search."""
        self.llm.add(answer)
        return await self.say(text)

    async def document_ids(self):
        messages = (await self.session()).messages
        return [message.document_ids for message in messages if message.role == "assistant"]

    async def last_snapshot(self):
        return await self.container.snapshots.get(*self.queue.calls[-1])


@pytest.fixture
async def chat(settings, fake_redis):
    harness = DocumentChat(settings, fake_redis)
    async with harness.app:
        yield harness
    await harness.container.close()


# The answer and its sources


async def test_ac7_sources_follow_the_answer(chat):
    chat.newcomer(full_name="An")
    (reply,) = await chat.ask(f"{QUESTION} {FORGET}", LEAVE)
    greeting = welcome_text("An", Lang.VI)
    assert reply == f"{greeting}\n\n{ANSWER_TEXT}\n\n{SOURCE}\n\n{ACK}"
    # The model would imitate the source.
    assert (await chat.contents())[1] == ANSWER_TEXT


async def test_ac13_numbers_of_sources_are_only_sent(chat):
    answer = "Quy định mới ghi 14 ngày [S1]. Quy định cũ ghi 12 ngày [S2]."
    (reply,) = await chat.ask(QUESTION, LEAVE, OLD_LEAVE, answer=answer)
    text = "Quy định mới ghi 14 ngày [1]. Quy định cũ ghi 12 ngày [2]."
    assert reply == "\n".join([text, "", *TWO_SOURCES])

    assert (await chat.contents())[1] == "Quy định mới ghi 14 ngày. Quy định cũ ghi 12 ngày."
    assert await chat.document_ids() == [(LEAVE_ID, OLD_LEAVE_ID)]
    for key in ("sess:7", *await chat.snapshot_keys()):
        stored = json.dumps(json.loads(await chat.redis.get(key)), ensure_ascii=False)
        assert "[1]" not in stored and "Nguồn" not in stored


@pytest.mark.parametrize("cut", [1, 3, 9, 40, 70, 105])
async def test_ac7_no_source_is_cut_in_a_long_answer(chat, cut):
    """The limit of a message falls ``cut`` characters after the start of the sources."""
    padding = "a" * (4096 - cut - len("  [1]. Khác [2].\n\n"))
    chunks = await chat.ask(QUESTION, LEAVE, OLD_LEAVE, answer=f"{padding} [S1]. Khác [S2].")
    assert len(chunks) == 2
    lines = [line for chunk in chunks for line in chunk.splitlines()]
    assert lines[-3:] == TWO_SOURCES


async def test_ac9_nothing_found_has_no_source(chat):
    (reply,) = await chat.ask(QUESTION, LEAVE, answer="[NOT-FOUND:vi]")
    assert reply == t("documents.not_found", Lang.VI)


async def test_ac18_no_message_of_an_answer_has_a_link_preview(chat):
    # First, so that it carries no document.
    await chat.say_general("chào", "Xem https://example.com")
    await chat.ask(QUESTION, LEAVE, answer="a" * 5000 + " https://example.com [S1]")
    calls = chat.bot.messages.await_args_list
    assert len(calls) == 3
    disabled = LinkPreviewOptions(is_disabled=True)
    assert [call.kwargs["link_preview_options"] for call in calls] == [disabled] * 3


# Documents that the employee may no longer read


async def test_ac17_deleted_document_leaves_the_conversation(chat):
    await chat.say_general("chào", "Chào anh An")
    await chat.ask(QUESTION, LEAVE)
    await chat.say_general(SUMMARIZE, SUMMARY)
    assert await chat.document_ids() == [(), (LEAVE_ID,), (LEAVE_ID,)]
    before = await chat.session()
    await chat.redis.expire("sess:7", 100)

    chat.rights.unreadable = {LEAVE_ID}
    await chat.say_general("cảm ơn", "Không có gì")
    assert [message.content for message in chat.llm.calls[-1].messages[1:]] == [
        "chào",
        "Chào anh An",
        "cảm ơn",
    ]
    assert await chat.contents() == ["chào", "Chào anh An", "cảm ơn", "Không có gì"]
    # The later answer no longer carries the document, so it may stay.
    assert await chat.document_ids() == [(), ()]
    after = await chat.session()
    assert (after.session_id, after.turn) == (before.session_id, 4)


async def test_ac17_turns_are_removed_before_the_model_is_called(chat):
    """They must not come back if the model then fails."""
    await chat.ask(QUESTION, LEAVE)
    chat.rights.unreadable = {LEAVE_ID}
    chat.llm.add(LLMUnavailable("timeout"))
    assert await chat.say("cảm ơn") == [BUSY]
    assert await chat.contents() == ["cảm ơn"]


async def test_ac16_one_unreadable_document_is_enough(chat):
    await chat.ask("phụ cấp?", ALLOWANCE)
    # The first document is still in the prompt, so this answer carries both.
    await chat.ask(QUESTION, LEAVE)
    chat.rights.unreadable = {LEAVE_ID}
    await chat.say_general("cảm ơn", "Không có gì")
    assert chat.rights.calls[-1] == (7, {LEAVE_ID, ALLOWANCE_ID})
    assert (await chat.contents())[0] == "phụ cấp?"
    assert await chat.document_ids() == [(ALLOWANCE_ID,), (ALLOWANCE_ID,)]


async def test_ac16_readable_documents_stay_in_the_conversation(chat, monkeypatch):
    remove = AsyncMock()
    monkeypatch.setattr(chat.container.sessions, "remove_turns", remove)
    await chat.ask(QUESTION, LEAVE)
    await chat.say_general(SUMMARIZE, SUMMARY)
    assert chat.rights.calls == [(7, {LEAVE_ID})]
    assert ANSWER_TEXT in chat.prompt()
    remove.assert_not_called()


async def test_conversation_without_documents_costs_no_query(chat):
    await chat.say_general("một", "Vâng")
    await chat.ask("hai", answer="[NOT-FOUND:vi]")
    await chat.say_general("ba", "Vâng")
    assert chat.rights.calls == []


async def test_ac17_session_that_ends_during_the_check(chat):
    """The handler goes on with what it holds, but without the unreadable turn."""
    await chat.say_general("chào", "Chào anh An")
    await chat.ask(QUESTION, LEAVE)
    readable = chat.rights.readable

    async def end_session(*args):
        await chat.container.sessions.reset(7)
        return await readable(*args)

    chat.rights.readable = end_session
    chat.rights.unreadable = {LEAVE_ID}
    assert await chat.say_general("cảm ơn", "Không có gì") == ["Không có gì"]
    prompt = [message.content for message in chat.llm.calls[-1].messages[1:]]
    assert prompt == ["chào", "Chào anh An", "cảm ơn"]


async def test_ac17_check_applies_after_documents_were_turned_off(chat, settings):
    await chat.ask(QUESTION, LEAVE)
    settings.embedding_model = None
    Chat.use_tools(chat, ToolRegistry())
    await chat.say_general(SUMMARIZE, SUMMARY)
    assert await chat.document_ids() == [(LEAVE_ID,), (LEAVE_ID,)]
    assert "link_preview_options" in chat.bot.messages.await_args.kwargs
    chat.rights.unreadable = {LEAVE_ID}
    await chat.say_general("cảm ơn", "Không có gì")
    assert ANSWER_TEXT not in chat.prompt()
    assert "link_preview_options" not in chat.bot.messages.await_args.kwargs


@pytest.mark.parametrize("failure", ["database", "redis", "deadline"])
async def test_stale_check_fails_closed(chat, settings, monkeypatch, log_capture, failure):
    await chat.ask(QUESTION, LEAVE)
    chat.rights.unreadable = {LEAVE_ID}
    calls = len(chat.llm.calls)
    with monkeypatch.context() as patch:
        if failure == "database":
            patch.setattr(chat.rights, "error", DB_ERROR)
        elif failure == "redis":
            broken = AsyncMock(side_effect=RedisConnectionError(MARK))
            patch.setattr(chat.container.sessions, "remove_turns", broken)
        else:
            patch.setattr(settings, "llm_timeout_seconds", 0.1)
            patch.setattr(chat.rights, "readable", hang)
        async with asyncio.timeout(2):
            assert await chat.say("cảm ơn") == [BUSY]
    assert len(chat.llm.calls) == calls
    assert len(records(log_capture, "chat.failed")) == 1
    assert MARK not in log_capture.text
    await chat.assert_released()

    # The failure did not mark the conversation as checked.
    await chat.say_general("alo", "Vâng")
    assert ANSWER_TEXT not in chat.prompt() and QUESTION not in chat.prompt()


async def test_check_runs_under_the_lock_of_the_employee(chat):
    await chat.ask(QUESTION, LEAVE)
    locked = []

    async def readable(employee_id, document_ids):
        locked.append(await chat.redis.exists("lock:user:7"))
        return frozenset(document_ids)

    chat.rights.readable = readable
    await chat.say_general("cảm ơn", "Không có gì")
    assert locked == [1]


async def test_ac15_rights_are_checked_for_the_sender(chat):
    await chat.ask(QUESTION, LEAVE)
    chat.llm.add("Vâng")
    await chat.say("chào", OTHER)
    assert chat.rights.calls == []
    assert ANSWER_TEXT not in chat.prompt()


# "Don't remember this" and documents


@pytest.mark.parametrize("recognised_by", ["pattern", "model"])
async def test_ac14_forget_reaches_a_turn_that_left_with_its_document(chat, recognised_by):
    """REQ-001 AC-14. The third turn removes the second one without forgetting it."""
    await chat.say_general("câu cũ", "Vâng")
    await chat.ask(f"{MARK}. {QUESTION}", LEAVE)
    await chat.extract()
    chat.rights.unreadable = {LEAVE_ID}
    chat.llm.add(LLMUnavailable("timeout"))
    assert await chat.say(HINT) == [BUSY]
    assert await chat.contents() == ["câu cũ", "Vâng", HINT]
    assert chat.remembered() == ["câu cũ", f"{MARK}. {QUESTION}"]

    if recognised_by == "model":
        chat.llm.add(forgets())
    (reply,) = await chat.say_general(HINT if recognised_by == "model" else FORGET, "Vâng")
    assert reply == f"Vâng\n\n{ACK}"
    assert chat.remembered() == ["câu cũ"]


async def test_ac14_model_forgets_a_turn_that_leaves_right_now(chat):
    await chat.say_general("câu cũ", "Vâng")
    await chat.ask(f"{MARK}. {QUESTION}", LEAVE)
    await chat.extract()
    chat.rights.unreadable = {LEAVE_ID}
    chat.llm.add(forgets())
    assert await chat.say_general(HINT, "Vâng") == [f"Vâng\n\n{ACK}"]
    assert MARK not in chat.prompt(-2) and MARK not in chat.prompt(-1)
    # The turn before it was answered, so the request is not about that one.
    assert chat.remembered() == ["câu cũ"]


async def test_ac17_forgetting_does_not_bring_an_unreadable_turn_back(chat):
    """The model repeats a request that the patterns had recognised already."""
    await chat.ask(QUESTION, LEAVE)
    await chat.say_general("cảm ơn", "Không có gì")
    chat.rights.unreadable = {LEAVE_ID}
    chat.llm.add(forgets())
    assert await chat.say_general(FORGET, "Vâng") == [f"Vâng\n\n{ACK}"]
    for call in (-2, -1):
        assert ANSWER_TEXT not in chat.prompt(call) and QUESTION not in chat.prompt(call)
    assert await chat.document_ids() == [()]


async def test_ac14_failed_check_does_not_hide_the_outcome_of_forgetting(chat):
    await chat.ask(QUESTION, LEAVE)
    await chat.say_general("cảm ơn", "Không có gì")
    chat.rights.error = DB_ERROR
    assert await chat.say(FORGET) == [f"{BUSY}\n\n{ACK}"]
    chat.forgetter(return_value="retry")
    assert await chat.say(FORGET) == [f"{BUSY}\n\n{RETRY}"]


# Long-term memory


@pytest.mark.parametrize("answer", [ANSWER, "Chào anh/chị. [GENERAL]", "[NOT-FOUND:vi]"])
async def test_ac19_document_answer_never_reaches_the_extractor(chat, answer):
    await chat.ask(QUESTION, LEAVE, answer=answer)
    snapshot = await chat.last_snapshot()
    assert (snapshot.user_text, snapshot.assistant_text) == (QUESTION, "")

    # Without another search, the answer still comes from the document.
    await chat.say_general(SUMMARIZE, SUMMARY)
    snapshot = await chat.last_snapshot()
    assert (snapshot.user_text, snapshot.assistant_text) == (SUMMARIZE, "")

    await chat.say("/new")
    await chat.say_general("chào", "Chào anh An")
    assert (await chat.last_snapshot()).assistant_text == "Chào anh An"


async def test_ac19_answer_is_kept_out_even_if_the_session_cannot_be_stored(chat, monkeypatch):
    append = chat.container.sessions.append

    async def fail_for_reply(employee_id, role, content, **options):
        if role == "assistant":
            raise RedisConnectionError
        return await append(employee_id, role, content, **options)

    with monkeypatch.context() as patch:
        patch.setattr(chat.container.sessions, "append", fail_for_reply)
        assert await chat.ask(QUESTION, LEAVE) == [f"{ANSWER_TEXT}\n\n{SOURCE}"]
    assert (await chat.last_snapshot()).assistant_text == ""
    # The IDs are lost, but so is the answer.
    await chat.say_general("cảm ơn", "Không có gì")
    assert ANSWER_TEXT not in chat.prompt()


# Logs and failures


async def test_ac20_cited_documents_are_logged_by_id(chat, log_capture):
    question = f"{MARK} phép năm?"
    answer = f"{MARK} 14 ngày [S1], trước đây 12 ngày [S2]."
    found = [
        passage(1, LEAVE_ID, title=MARK, content=MARK),
        passage(2, OLD_LEAVE_ID, title=MARK, content=MARK),
        # Read by the model, but not named as a source.
        ALLOWANCE,
    ]
    await chat.ask(question, *found, answer=answer)
    cited = records(log_capture, "documents.cited")
    assert [(record["employee_id"], record["document_id"]) for record in cited] == [
        (7, LEAVE_ID),
        (7, OLD_LEAVE_ID),
    ]
    (reply,) = records(log_capture, "chat.reply")
    assert reply["searches"] == 1
    assert "dropped_fields" not in log_capture.text
    for content in (MARK, ALLOWANCE.label.title, "phép"):
        assert content not in log_capture.text


@pytest.mark.parametrize("delivered", [0, 1])
async def test_ac20_cited_documents_are_logged_if_sending_fails(chat, log_capture, delivered):
    """Telegram may have delivered the part whose confirmation is missing."""
    chat.bot.messages.side_effect = [*[DEFAULT] * delivered, TimedOut]
    answer = "Anh/chị được 14 ngày phép [S1]. " * 200
    await chat.ask(QUESTION, LEAVE, answer=answer)
    assert chat.bot.messages.call_count == delivered + 1
    (cited,) = records(log_capture, "documents.cited")
    assert (cited["employee_id"], cited["document_id"]) == (7, LEAVE_ID)
    assert records(log_capture, "chat.reply") == []


async def test_ac20_answer_without_sources_cites_nothing(chat, log_capture):
    await chat.say_general("chào", "Chào anh An")
    assert records(log_capture, "documents.cited") == []
    (reply,) = records(log_capture, "chat.reply")
    assert reply["searches"] == 0


@pytest.mark.parametrize(
    "error",
    [LLMUnavailable("timeout"), EmbeddingModelChanged(), DB_ERROR],
    ids=lambda error: type(error).__name__,
)
async def test_ac21_search_failure_apologizes(chat, log_capture, error):
    chat.search.results.append(error)
    chat.llm.add(searches())
    assert await chat.say(QUESTION) == [BUSY]
    assert t("documents.not_found", Lang.VI) not in BUSY
    assert await chat.contents() == [QUESTION]
    assert MARK not in log_capture.text
    await chat.assert_nothing_remembered()


async def test_ac21_slow_search_apologizes_in_time(chat, settings):
    settings.llm_timeout_seconds = 0.2
    chat.container.agent_runner = AgentRunner(
        chat.llm, chat.memory, settings, documents=SimpleNamespace(search=hang)
    )
    chat.llm.add(searches())
    async with asyncio.timeout(2):
        assert await chat.say(QUESTION) == [BUSY]
    await chat.assert_released()


async def test_ac22_apology_uses_the_display_language(chat):
    chat.newcomer(full_name="An", preferred_language=Lang.EN)
    await chat.ask(QUESTION, LEAVE)
    chat.rights.error = DB_ERROR
    assert await chat.say("cảm ơn") == [t("ai_busy", Lang.EN)]


async def test_waiting_message_checks_what_the_one_before_it_stored(chat):
    """The rights change while the first message is being answered."""
    chat.search.results.append([LEAVE])
    for answer in (searches(), ANSWER, "Không có gì"):
        chat.llm.add(answer)
    hold = chat.llm.hold()
    first = chat.start(QUESTION)
    await eventually(lambda: chat.llm.calls)
    second = asyncio.create_task(chat.dispatch(USER, "cảm ơn"))
    await eventually(lambda: chat.redis.exists("lockq:7"))
    chat.rights.unreadable = {LEAVE_ID}
    hold.set()
    await asyncio.gather(first, second)
    # What was found with the earlier rights is still sent (AC-16), but not used again.
    assert chat.bot.texts == [f"{ANSWER_TEXT}\n\n{SOURCE}", "Không có gì"]
    assert ANSWER_TEXT not in chat.prompt()
