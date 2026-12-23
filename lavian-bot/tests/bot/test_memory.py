"""`/memory` and `/forget` from the gates to the reply, with an in-memory store and Redis."""

import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import fakeredis
import pytest
from telegram import Message, Update
from telegram.constants import MessageLimit
from telegram.error import BadRequest, NetworkError

from lavian.bot.handlers.memory import Deletion, ForgetConfirmation
from lavian.core import clock
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.types import EmployeeStatus
from lavian.memory.long_term.types import LocalizedText, MemoryCategory, MemoryItem, SourceRef
from tests.bot.fakes import USER
from tests.bot.test_chat import BUSY, DB_ERROR, FORGET, OTHER, Chat, eventually
from tests.memory.conftest import advance_redis  # noqa: F401 (fixture)

SESSION = UUID(int=1)
EXPIRED = t("forget.expired", Lang.VI)
DONE = t("forget.done", Lang.VI)
DELETED = t("memory.deleted_session_reset", Lang.VI)
MEMORY_BUSY = t("memory_busy", Lang.VI)
CANCELLED = t("forget.cancelled", Lang.VI)
UNFINISHED = t("forget.unfinished", Lang.VI)
GONE = t("memory.item_gone", Lang.VI)
NOTHING_DELETED = {EXPIRED, CANCELLED, MEMORY_BUSY}


def item(item_id, word=None):
    word = word or f"m{item_id}"
    return MemoryItem(
        id=item_id,
        content=LocalizedText(f"Câu {word}.", f"Sentence {word}.", f"Kalimat {word}."),
        source_language=Lang.VI,
        category=MemoryCategory.WORK,
        source=SourceRef(SESSION, 1, clock.now()),
        updated_at=clock.now(),
    )


class FakeMemory:
    """The items of each owner, newest first."""

    def __init__(self):
        self.items = {}
        self.delete_by_source = AsyncMock(return_value=0)

    async def relevant_for(self, owner_id, query, limit):
        return self.items.get(owner_id, [])[:limit]

    async def delete(self, owner_id, item_id):
        before = self.items.get(owner_id, [])
        self.items[owner_id] = [i for i in before if i.id != item_id]
        return len(self.items[owner_id]) < len(before)

    async def delete_all(self, owner_id):
        return len(self.items.pop(owner_id, []))

    async def list(self, owner_id, *, offset=0, limit=10):
        items = self.items.get(owner_id, [])
        return items[offset : offset + limit], len(items)


class MemoryChat(Chat):
    """Keeps every bot message as the employee sees it now: its text and buttons."""

    def __init__(self, settings, redis):
        super().__init__(settings, redis)
        self.memory = self.container.memory = FakeMemory()
        self.use_tools(None)
        self.shown = {}
        self.bot.messages.side_effect = self.on_send
        self.edits = AsyncMock(side_effect=self.on_edit)
        object.__setattr__(self.bot, "edit_message_text", self.edits)
        object.__setattr__(
            self.bot, "edit_message_reply_markup", AsyncMock(side_effect=self.on_edit_buttons)
        )

    async def on_send(self, chat_id, text, reply_markup=None, **_):
        message_id = next(self.ids)
        self.shown[message_id] = text, reply_markup
        data = {"message_id": message_id, "date": 1, "chat": {"id": chat_id, "type": "private"}}
        return Message.de_json(data, self.bot)

    async def on_edit(self, text, *, chat_id, message_id, reply_markup=None, **_):
        if self.shown[message_id] == (text, reply_markup):
            raise BadRequest("Message is not modified: same content")
        self.shown[message_id] = text, reply_markup

    async def on_edit_buttons(self, *, chat_id, message_id, reply_markup=None):
        self.shown[message_id] = self.shown[message_id][0], reply_markup

    async def open(self, command, user=USER):
        """Send a command and return the id of the bot's reply."""
        await self.dispatch(user, command)
        return max(self.shown)

    def text(self, message_id):
        return self.shown[message_id][0]

    def buttons(self, message_id):
        """The callback data of each button, by its label."""
        keyboard = self.shown[message_id][1]
        rows = keyboard.inline_keyboard if keyboard else ()
        return {button.text: button.callback_data for row in rows for button in row}

    async def press(self, message_id, data, user=USER):
        """Press a button; return the texts of the new messages."""
        before = len(self.bot.texts)
        uid = next(self.ids)
        message = {
            "message_id": message_id,
            "date": 1,
            "chat": {"id": user.id, "type": "private"},
            "from": {"id": 999, "first_name": "Test", "is_bot": True},
        }
        callback = {
            "id": str(uid),
            "chat_instance": "offline",
            "message": message,
            "from": user.to_dict(),
            "data": data,
        }
        await self.app.process_update(
            Update.de_json({"update_id": uid, "callback_query": callback}, self.bot)
        )
        return self.bot.texts[before:]

    async def confirm(self, message_id, label="forget.btn_yes"):
        return await self.press(message_id, self.buttons(message_id)[t(label, Lang.VI)])

    async def open_deletion(self, action):
        """Ask for the buttons that delete one item or all of them; return what presses one."""
        shown = await self.open("/memory" if action == "item" else "/forget")
        data = "mem:del:3" if action == "item" else self.buttons(shown)["Có"]
        return lambda: self.press(shown, data)

    async def answering(self, text, user=USER):
        """Start a message and wait until the model works on it; return its task and event."""
        calls, hold = len(self.llm.calls), self.llm.hold()
        task = self.start(text, user)
        await eventually(lambda: len(self.llm.calls) > calls)
        return task, hold

    async def waiting(self, text):
        """Start a message that waits for the one being answered; return its task."""
        task = self.start(text)
        await eventually(lambda: self.redis.exists("lockq:7"))
        return task

    async def remembered(self):
        """What the worker is going to read, for each request to it."""
        found = [await self.container.snapshots.get(*args) for args in self.queue.calls]
        return [snapshot and snapshot.user_text for snapshot in found]

    def ids_of(self, owner=7):
        return [i.id for i in self.memory.items.get(owner, [])]


@pytest.fixture
async def chat(settings, fake_redis):
    settings.memory_lock_wait_seconds = 1
    settings.rate_limit_per_minute = 100
    harness = MemoryChat(settings, fake_redis)
    harness.memory.items = {7: [item(3), item(2), item(1)], 8: [item(9, "other")]}
    async with harness.app:
        yield harness
    await harness.container.close()


async def test_ac12_memory_lists_items_with_delete_buttons(chat):
    shown = await chat.open("/memory")
    header = t("memory.header", Lang.VI)
    assert chat.text(shown) == f"{header}\n1. Câu m3.\n2. Câu m2.\n3. Câu m1."
    assert chat.bot.messages.await_args.kwargs["parse_mode"] is None
    assert chat.buttons(shown) == {
        "Xoá 1": "mem:del:3",
        "Xoá 2": "mem:del:2",
        "Xoá 3": "mem:del:1",
        "Xoá tất cả": "mem:all",
    }


async def test_ac12_empty_memory_message(chat):
    chat.memory.items = {}
    shown = await chat.open("/memory")
    assert chat.shown[shown] == (t("memory.empty", Lang.VI), None)


async def test_ac12_pagination(chat):
    chat.memory.items[7] = [item(i) for i in range(25, 0, -1)]
    shown = await chat.open("/memory")
    assert chat.text(shown).splitlines()[-1] == "10. Câu m16."
    assert await chat.press(shown, chat.buttons(shown)["Sau ▶"]) == []
    assert chat.text(shown).splitlines()[1] == "11. Câu m15."
    assert chat.buttons(shown)["Xoá 11"] == "mem:del:15"
    await chat.press(shown, chat.buttons(shown)["Sau ▶"])
    assert chat.text(shown).splitlines()[1:] == [f"{26 - i}. Câu m{i}." for i in range(5, 0, -1)]
    assert "Sau ▶" not in chat.buttons(shown)
    # Pages may have disappeared since the buttons were shown.
    chat.memory.items[7] = chat.memory.items[7][:12]
    await chat.press(shown, "mem:page:3")
    assert chat.text(shown).splitlines()[1:] == ["11. Câu m15.", "12. Câu m14."]
    assert chat.bot.answers.await_count == 3


async def test_ac12_longest_page_fits_into_one_message(chat):
    chat.memory.items[7] = [
        replace(item(i), content=LocalizedText("😀" * 300, "x" * 300, "x" * 300))
        for i in range(10, 0, -1)
    ]
    text = chat.text(await chat.open("/memory"))
    assert len(text.encode("utf-16-le")) // 2 <= MessageLimit.MAX_TEXT_LENGTH
    assert text.count("…") == 10


async def test_ac23_memory_shows_display_language_version(chat):
    for lang, expected in ((Lang.ID, "1. Kalimat m3."), (Lang.EN, "1. Sentence m3.")):
        chat.profiles[USER.id] = replace(chat.profiles[USER.id], preferred_language=lang)
        shown = await chat.open("/memory")
        assert chat.text(shown).splitlines()[:2] == [t("memory.header", lang), expected]
    assert chat.llm.calls == []


@pytest.mark.parametrize("lang", list(Lang))
async def test_ac20_memory_buttons_and_forget_confirm_localized(chat, lang):
    chat.profiles[USER.id] = replace(chat.profiles[USER.id], preferred_language=lang)
    shown = await chat.open("/memory")
    assert f"{t('memory.btn_delete', lang)} 1" in chat.buttons(shown)
    assert t("memory.btn_delete_all", lang) in chat.buttons(shown)
    assert await chat.press(shown, "mem:del:3") == [t("memory.deleted_session_reset", lang)]
    assert await chat.press(shown, "mem:del:3") == [t("memory.item_gone", lang)]
    question = await chat.open("/forget")
    assert chat.text(question) == t("forget.confirm", lang)
    yes, no = (t(f"forget.btn_{name}", lang) for name in ("yes", "no"))
    assert list(chat.buttons(question)) == [yes, no]
    data = chat.buttons(question)
    assert await chat.press(question, data[no]) == [t("forget.cancelled", lang)]
    assert await chat.press(question, data[yes]) == [t("forget.expired", lang)]
    question = await chat.open("/forget")
    assert await chat.press(question, chat.buttons(question)[yes]) == [t("forget.done", lang)]


async def test_ac13_delete_one_item_removed_from_list_and_session_reset(chat):
    await chat.say("một")
    assert "Câu m2." in chat.prompt()
    shown = await chat.open("/memory")
    assert await chat.press(shown, "mem:del:2") == [DELETED]
    assert chat.ids_of() == [3, 1]
    assert chat.text(shown).splitlines()[1:] == ["1. Câu m3.", "2. Câu m1."]
    assert await chat.contents() == []
    chat.bot.answers.assert_awaited_once()
    await chat.say("hai")
    assert "Câu m2." not in chat.prompt() and "một" not in chat.prompt()


async def test_ac13_each_deletion_from_one_list_resets_the_session(chat):
    shown = await chat.open("/memory")
    for item_id in (3, 2, 1):
        await chat.say("tin nhắn")
        assert await chat.contents() != []
        assert await chat.press(shown, f"mem:del:{item_id}") == [DELETED]
        assert await chat.contents() == []
    assert chat.shown[shown] == (t("memory.empty", Lang.VI), None)


@pytest.mark.parametrize("action", ["item", "all"])
async def test_ac13_turn_in_flight_does_not_return_to_the_session(chat, action):
    """One message is being answered and one waits for it when the deletion happens."""
    shown = await chat.open("/memory" if action == "item" else "/forget")
    hold = chat.llm.hold()
    answering = chat.start("old-answering")
    await asyncio.sleep(0.1)
    assert len(chat.llm.calls) == 1
    waiting = chat.start("old-waiting")
    await asyncio.sleep(0.05)
    if action == "item":
        assert await chat.press(shown, "mem:del:3") == [DELETED]
    else:
        assert await chat.confirm(shown) == [DONE]
    hold.set()
    await asyncio.gather(answering, waiting)
    assert len(chat.llm.calls) == 2, "both messages are still answered"
    assert await chat.contents() == []
    await chat.say("new")
    assert "old-" not in chat.prompt()
    assert (await chat.contents())[0] == "new"


@pytest.mark.parametrize("action", ["item", "all"])
async def test_ac13_delete_clears_pending_snapshots(chat, action):
    snapshots, session_id = chat.container.snapshots, uuid4()
    await snapshots.put(7, session_id, 1, "user", "assistant")
    await snapshots.put(8, session_id, 1, "user", "assistant")
    if action == "item":
        await chat.press(await chat.open("/memory"), "mem:del:3")
    else:
        await chat.confirm(await chat.open("/forget"))
    assert await snapshots.get(7, session_id, 1) is None
    assert await snapshots.get(8, session_id, 1) is not None


@pytest.mark.parametrize("action", ["item", "all"])
async def test_ac13_turn_being_answered_during_deletion_is_not_remembered(
    chat, action, log_capture
):
    delete = await chat.open_deletion(action)
    task, hold = await chat.answering("old-answering")
    assert await delete() == [DELETED if action == "item" else DONE]
    hold.set()
    await task
    assert chat.bot.texts[-1] == "answer 1"
    await chat.assert_nothing_remembered()
    (record,) = [r for r in log_capture.records if r["event"] == "chat.not_remembered"]
    assert (record["employee_id"], record["reason"]) == (7, "deletion")
    assert "chat.after_reply_failed" not in log_capture.text
    assert "old-answering" not in log_capture.text


@pytest.mark.parametrize("action", ["item", "all"])
async def test_ac13_waiting_turn_during_deletion_is_not_remembered(chat, action):
    delete = await chat.open_deletion(action)
    task, hold = await chat.answering("old-answering")
    waiting = await chat.waiting("old-waiting")
    await delete()
    hold.set()
    await asyncio.gather(task, waiting)
    assert chat.bot.texts[-2:] == ["answer 1", "answer 2"]
    await chat.assert_nothing_remembered()


@pytest.mark.parametrize("action", ["item", "all"])
async def test_ac13_turn_ending_during_the_deletion_is_not_remembered(chat, monkeypatch, action):
    """The turn stores its snapshot just after the existing ones were deleted."""
    delete = await chat.open_deletion(action)
    task, hold = await chat.answering("old-answering")
    delete_all = chat.container.snapshots.delete_all

    async def then_finish_the_turn(employee_id):
        await delete_all(employee_id)
        hold.set()
        await task

    monkeypatch.setattr(chat.container.snapshots, "delete_all", then_finish_the_turn)
    await delete()
    assert "answer 1" in chat.bot.texts
    await chat.assert_nothing_remembered()


@pytest.mark.parametrize("action", ["item", "all"])
async def test_ac13_message_after_deletion_is_remembered(chat, action):
    delete = await chat.open_deletion(action)
    await delete()
    await chat.say("new")
    assert await chat.remembered() == ["new"]


@pytest.mark.parametrize("action", ["item", "all"])
async def test_ac13_other_employee_not_affected(chat, action):
    delete = await chat.open_deletion(action)
    task, hold = await chat.answering("of somebody else", OTHER)
    await delete()
    hold.set()
    await task
    assert await chat.remembered() == ["of somebody else"]


async def test_ac10_new_during_turn_still_extracts(chat):
    task, hold = await chat.answering("một")
    waiting = await chat.waiting("hai")
    await chat.say("/new")
    hold.set()
    await asyncio.gather(task, waiting)
    assert await chat.remembered() == ["một", "hai"]


async def test_ac14_do_not_remember_keeps_later_waiting_turn(chat):
    """It is about the turn before it only, so a message sent after it is remembered."""
    await chat.say("một")
    async with chat.container.memory_lock(7):
        forget = chat.start(FORGET)
        await eventually(lambda: chat.redis.exists("dnr:7"))
        later = await chat.waiting("hai")
    await asyncio.gather(forget, later)
    assert await chat.remembered() == [None, "hai"]


@pytest.mark.parametrize("action", ["item", "all"])
async def test_ac13_lock_timeout_does_not_block_extraction(chat, action):
    delete = await chat.open_deletion(action)
    task, hold = await chat.answering("một")
    async with chat.container.memory_lock(7):
        assert await delete() == [MEMORY_BUSY]
    hold.set()
    await task
    assert await chat.remembered() == ["một"]


@pytest.mark.parametrize("action", ["item", "all"])
async def test_ac13_session_reset_after_failed_reset_and_retry(chat, monkeypatch, action):
    delete = await chat.open_deletion(action)
    await chat.say("một")
    with monkeypatch.context() as patch:
        patch.setattr(chat.container.sessions, "reset", AsyncMock(side_effect=ConnectionError))
        assert await delete() == [BUSY]
    assert await chat.contents() != []
    task, hold = await chat.answering("old-answering")
    assert await delete() == [GONE if action == "item" else DONE]
    assert await chat.contents() == []
    hold.set()
    await task
    await chat.say("new")
    assert "old-" not in chat.prompt() and "một" not in chat.prompt()


@pytest.mark.parametrize("action", ["item", "gone", "all"])
async def test_ac13_session_is_reset_even_if_the_report_cannot_be_sent(chat, action):
    delete = await chat.open_deletion("all" if action == "all" else "item")
    if action == "gone":
        await delete()
    await chat.say("một")
    chat.bot.messages.side_effect = NetworkError("down")
    await delete()
    assert await chat.contents() == []


async def test_ac13_second_yes_never_says_nothing_deleted(chat):
    question = await chat.open("/forget")
    data = chat.buttons(question)
    async with chat.container.memory_lock(7):
        presses = [asyncio.create_task(chat.press(question, data["Có"])) for _ in range(2)]
        await asyncio.sleep(0.05)
    await asyncio.gather(*presses)
    for label in ("Có", "Không"):
        assert await chat.press(question, data[label]) == []
        # Not a new message, but it tells an employee who never received the first one.
        assert chat.bot.answers.await_args.kwargs["text"] == DONE
    # Nor when another question was asked since.
    await chat.open("/forget")
    assert await chat.press(question, data["Có"]) == []
    assert chat.bot.texts == [t("forget.confirm", Lang.VI), DONE, t("forget.confirm", Lang.VI)]
    assert chat.buttons(question) == {}


async def test_ac13_no_or_yes_during_the_deletion_does_not_deny_it(chat, monkeypatch):
    question = await chat.open("/forget")
    data = chat.buttons(question)
    entered, release = asyncio.Event(), asyncio.Event()
    delete_all = chat.memory.delete_all

    async def slow(owner_id):
        entered.set()
        await release.wait()
        return await delete_all(owner_id)

    monkeypatch.setattr(chat.memory, "delete_all", slow)
    yes = asyncio.create_task(chat.press(question, data["Có"]))
    await entered.wait()
    # The second "Yes" gives up waiting for the lock before the first one is done.
    for label in ("Không", "Có"):
        assert await chat.press(question, data[label]) == []
        assert chat.bot.answers.await_args.kwargs["text"] == BUSY
    release.set()
    await yes
    assert chat.bot.texts[1:] == [DONE]
    assert chat.ids_of() == []


async def test_ac13_no_after_an_unfinished_deletion_does_not_deny_it(chat, monkeypatch):
    question = await chat.open("/forget")
    data = chat.buttons(question)
    with monkeypatch.context() as patch:
        patch.setattr(chat.container.sessions, "reset", AsyncMock(side_effect=ConnectionError))
        assert await chat.press(question, data["Có"]) == [BUSY]
    assert chat.ids_of() == []
    assert await chat.press(question, data["Không"]) == []
    # "Yes" still finishes it.
    assert await chat.press(question, data["Có"]) == [DONE]
    assert NOTHING_DELETED.isdisjoint(chat.bot.texts)


@pytest.mark.parametrize("closed_by", ["time", "new question"])
async def test_ac13_unfinished_deletion_after_its_question_closed_asks_to_send_forget(
    chat,
    monkeypatch,
    advance_redis,  # noqa: F811
    closed_by,
):
    question = await chat.open("/forget")
    data = chat.buttons(question)
    with monkeypatch.context() as patch:
        patch.setattr(chat.memory, "delete_all", AsyncMock(side_effect=DB_ERROR))
        assert await chat.press(question, data["Có"]) == [BUSY]
    # While the question is open, "Yes" can still finish the deletion.
    assert await chat.press(question, data["Không"]) == []
    assert chat.bot.answers.await_args.kwargs["text"] == BUSY
    if closed_by == "time":
        advance_redis(121)
    else:
        await chat.open("/forget")
    for label in ("Có", "Không"):
        assert await chat.press(question, data[label]) == []
        assert chat.bot.answers.await_args.kwargs["text"] == UNFINISHED
    assert chat.ids_of() == [3, 2, 1]
    assert NOTHING_DELETED.isdisjoint(chat.bot.texts)
    assert await chat.confirm(await chat.open("/forget")) == [DONE]
    assert chat.ids_of() == []


async def test_ac13_forget_confirm_yes_deletes_all_and_snapshots(chat):
    await chat.say("một")
    assert await chat.snapshot_keys() != []
    question = await chat.open("/forget")
    assert chat.ids_of() == [3, 2, 1]
    assert await chat.confirm(question) == [DONE]
    assert chat.ids_of() == [] and chat.ids_of(8) == [9]
    assert await chat.snapshot_keys() == [] and await chat.contents() == []
    assert chat.buttons(question) == {}


async def test_ac13_delete_all_button_asks_for_confirmation(chat):
    shown = await chat.open("/memory")
    assert await chat.press(shown, "mem:all") == []
    assert chat.text(shown) == t("forget.confirm", Lang.VI)
    assert chat.ids_of() == [3, 2, 1]
    assert await chat.confirm(shown) == [DONE]
    assert chat.ids_of() == []


async def test_ac13_forget_no_keeps_all(chat):
    await chat.say("một")
    question = await chat.open("/forget")
    data = chat.buttons(question)
    assert await chat.confirm(question, "forget.btn_no") == [t("forget.cancelled", Lang.VI)]
    assert chat.buttons(question) == {}
    assert await chat.press(question, data["Có"]) == [EXPIRED]
    assert chat.ids_of() == [3, 2, 1] and await chat.contents() != []


async def test_ac13_forget_expired_after_120s_keeps_all(chat, advance_redis):  # noqa: F811
    question = await chat.open("/forget")
    data = chat.buttons(question)
    advance_redis(121)
    for label in ("Có", "Không"):
        assert await chat.press(question, data[label]) == [EXPIRED]
    assert chat.ids_of() == [3, 2, 1]


async def test_ac13_only_the_latest_question_counts(chat):
    old, new = await chat.open("/forget"), await chat.open("/forget")
    assert await chat.confirm(old, "forget.btn_no") == [EXPIRED]
    assert chat.ids_of() == [3, 2, 1]
    assert await chat.confirm(new) == [DONE]


async def test_ac13_no_pressed_while_yes_waits_for_the_lock(chat):
    question = await chat.open("/forget")
    data = chat.buttons(question)
    async with chat.container.memory_lock(7):
        yes = asyncio.create_task(chat.press(question, data["Có"]))
        await asyncio.sleep(0.05)
        await chat.press(question, data["Không"])
    await yes
    assert chat.bot.texts[-2:] == [t("forget.cancelled", Lang.VI), EXPIRED]
    assert chat.ids_of() == [3, 2, 1]


async def test_ac11_callback_for_other_users_item_rejected(chat):
    await chat.say("một")
    shown = await chat.open("/memory")
    assert await chat.press(shown, "mem:del:9") == [t("memory.item_gone", Lang.VI)]
    assert chat.ids_of(8) == [9] and chat.ids_of() == [3, 2, 1]
    # Nor does somebody else's confirmation work.
    nonce = chat.buttons(await chat.open("/forget", OTHER))["Có"]
    assert await chat.press(shown, nonce) == [EXPIRED]
    assert chat.ids_of(8) == [9] and chat.ids_of() == [3, 2, 1]


async def test_ac13_delete_lock_timeout_reports_retry_and_keeps_item(chat, log_capture):
    await chat.say("một")
    shown = await chat.open("/memory")
    before = chat.shown[shown]
    async with chat.container.memory_lock(7):
        assert await chat.press(shown, "mem:del:3") == [MEMORY_BUSY]
    assert chat.bot.answers.await_args.args == ()
    assert chat.bot.answers.await_args.kwargs["text"] == MEMORY_BUSY
    assert chat.ids_of() == [3, 2, 1] and chat.shown[shown] == before
    assert await chat.contents() != [] and await chat.snapshot_keys() != []
    (record,) = [r for r in log_capture.records if r["event"] == "memory.delete.lock_timeout"]
    assert record["employee_id"] == 7
    assert "Câu" not in log_capture.text


async def test_ac13_forget_lock_timeout_keeps_all_and_nonce_reusable(chat):
    await chat.say("một")
    question = await chat.open("/forget")
    async with chat.container.memory_lock(7):
        assert await chat.confirm(question) == [MEMORY_BUSY]
    assert chat.ids_of() == [3, 2, 1] and await chat.contents() != []
    assert await chat.confirm(question) == [DONE]
    assert chat.ids_of() == []


async def test_ac13_failed_deletion_is_not_reported_as_done(chat, monkeypatch):
    question = await chat.open("/forget")
    with monkeypatch.context() as patch:
        patch.setattr(chat.memory, "delete_all", AsyncMock(side_effect=DB_ERROR))
        assert await chat.confirm(question) == [t("ai_busy", Lang.VI)]
    chat.bot.answers.assert_awaited_once()
    assert await chat.confirm(question) == [DONE]


@pytest.mark.parametrize("data", ["mem:del:abc", "mem:page:0", "mem:nope", "fg:yes:", "fg:yes:x"])
async def test_malformed_callback_data_ignored(chat, data):
    shown = await chat.open("/memory")
    before = dict(chat.shown)
    assert await chat.press(shown, data) == []
    chat.bot.answers.assert_awaited_once()
    assert chat.shown == before and chat.ids_of() == [3, 2, 1]


async def test_blocked_employee_cannot_use_old_buttons(chat):
    shown = await chat.open("/memory")
    chat.profiles[USER.id] = replace(chat.profiles[USER.id], status=EmployeeStatus.BLOCKED)
    await chat.press(shown, "mem:del:3")
    assert chat.ids_of() == [3, 2, 1]


async def test_list_that_cannot_be_edited_is_sent_again(chat):
    shown = await chat.open("/memory")
    chat.edits.side_effect = BadRequest("Message can't be edited")
    first, second = await chat.press(shown, "mem:del:3")
    assert first == DELETED and second.splitlines()[1] == "1. Câu m2."


async def test_unanswerable_callback_does_not_disturb_the_result(chat):
    question = await chat.open("/forget")
    chat.bot.answers.side_effect = BadRequest("Query is too old")
    chat.bot.edit_message_reply_markup.side_effect = NetworkError("down")
    assert await chat.confirm(question) == [DONE]


async def test_confirmation_with_a_client_that_returns_bytes(settings):
    redis = fakeredis.FakeAsyncRedis(server=fakeredis.FakeServer())  # as in production
    confirmation = ForgetConfirmation(redis, settings)
    nonce = await confirmation.open(7)
    assert await redis.ttl("forget:7") == settings.forget_confirm_timeout_seconds == 120
    assert await confirmation.is_open(7, nonce)
    assert not await confirmation.is_open(7, "0" * 32) and not await confirmation.is_open(8, nonce)
    assert await confirmation.progress(7, nonce) is None
    assert not await confirmation.start(8, nonce)
    for _ in range(2):  # Again after a failure.
        assert await confirmation.start(7, nonce)
        assert await confirmation.progress(7, nonce) is Deletion.STARTED
        assert not await confirmation.cancel(7, nonce)
    await confirmation.finish(7, nonce)
    assert await confirmation.progress(7, nonce) is Deletion.DONE
    assert await redis.ttl(f"forgetrun:7:{nonce}") == ForgetConfirmation.PROGRESS_TTL_SECONDS
    assert not await confirmation.start(7, nonce) and not await confirmation.cancel(7, nonce)
    nonce = await confirmation.open(7)
    assert await confirmation.cancel(7, nonce)
    assert not await confirmation.start(7, nonce) and not await confirmation.cancel(7, nonce)
    await redis.aclose()
