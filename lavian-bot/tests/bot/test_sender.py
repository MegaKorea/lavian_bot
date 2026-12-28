import asyncio
from unittest.mock import AsyncMock

import pytest
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions
from telegram.constants import ChatAction
from telegram.error import TelegramError

from lavian.bot import sender


@pytest.mark.parametrize(
    ("text", "limit", "chunks"),
    [
        ("", 4, []),
        ("abcde", 4, ["abcd", "e"]),
        ("ab\ncde", 5, ["ab\n", "cde"]),
        ("🐈🐈x", 4, ["🐈🐈", "x"]),
        ("a\n\nb", 3, ["a\n\n", "b"]),
        ("One. Two words", 10, ["One. ", "Two words"]),
        ("one two", 6, ["one ", "two"]),
        ("v1.25 beta", 6, ["v1.25 ", "beta"]),
        ("a b\nc d. e", 8, ["a b\n", "c d. e"]),
        ("A" * 4097, 4096, ["A" * 4096, "A"]),
    ],
)
def test_split_message(text, limit, chunks):
    assert sender.split_message(text, limit) == chunks
    assert "".join(chunks) == text


@pytest.mark.parametrize(("text", "limit"), [("x", 0), ("🐈", 1)])
def test_impossible_limit(text, limit):
    with pytest.raises(ValueError):
        sender.split_message(text, limit)


async def test_send_text_plain():
    bot = AsyncMock()
    text = "<a>_*" * 900
    await sender.send_text(bot, 42, text)
    calls = bot.send_message.await_args_list
    assert len(calls) == 2
    assert all(c.kwargs["parse_mode"] is None and c.kwargs["chat_id"] == 42 for c in calls)
    assert "".join(c.kwargs["text"] for c in calls) == text


async def test_send_text_skips_blank_chunks():
    bot = AsyncMock()
    await sender.send_text(bot, 42, "\n" + "A" * 4096)
    bot.send_message.assert_awaited_once_with(chat_id=42, text="A" * 4096, parse_mode=None)


async def test_send_text_puts_the_keyboard_under_the_last_message():
    bot = AsyncMock()
    keyboard = InlineKeyboardMarkup.from_button(InlineKeyboardButton("x", callback_data="x"))
    await sender.send_text(bot, 42, "A" * 4096 + "B" * 4096 + "\n", keyboard=keyboard)
    calls = bot.send_message.await_args_list
    assert [call.kwargs.get("reply_markup") for call in calls] == [None, keyboard]


async def test_send_text_without_link_preview():
    bot = AsyncMock()
    await sender.send_text(bot, 42, "https://example.com\n" + "A" * 4096, link_preview=False)
    calls = bot.send_message.await_args_list
    disabled = LinkPreviewOptions(is_disabled=True)
    assert [call.kwargs["link_preview_options"] for call in calls] == [disabled] * 2


async def test_typing_loop_repeats_and_cleans_up_on_error(monkeypatch):
    bot = AsyncMock()
    monkeypatch.setattr(sender, "TYPING_INTERVAL", 0.01)
    repeated = asyncio.Event()

    async def action(**kwargs):
        if bot.send_chat_action.await_count >= 2:
            repeated.set()

    bot.send_chat_action.side_effect = action
    tasks = asyncio.all_tasks()
    with pytest.raises(ValueError):
        async with sender.typing_loop(bot, 42):
            bot.send_chat_action.assert_awaited_once_with(chat_id=42, action=ChatAction.TYPING)
            await asyncio.wait_for(repeated.wait(), timeout=1)
            raise ValueError
    assert not asyncio.all_tasks() - tasks


async def test_typing_failure_does_not_interrupt_reply(log_capture):
    bot = AsyncMock()
    bot.send_chat_action.side_effect = TelegramError("SecretMarker")
    async with sender.typing_loop(bot, 42):
        await sender.send_text(bot, 42, "reply")
    bot.send_message.assert_awaited_once()
    assert "bot.typing_failed" in log_capture.text and "SecretMarker" not in log_capture.text


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("A" * 4096, 1),
        ("A" * 4094 + "🐈", 1),
        ("A" * 4095 + "🐈", 2),
        ("A" * 100_000, 25),
        ("word " * 20_000, 25),
    ],
    ids=["exact", "exact_emoji", "emoji_over", "unbroken", "words"],
)
def test_chunks_fit_the_telegram_limit(text, count):
    chunks = sender.split_message(text)
    assert "".join(chunks) == text and len(chunks) == count
    assert all(0 < len(chunk.encode("utf-16-le")) // 2 <= 4096 for chunk in chunks)


async def test_send_text_stops_at_the_first_failure():
    bot = AsyncMock()
    await sender.send_text(bot, 42, "")
    bot.send_message.assert_not_called()
    bot.send_message.side_effect = [None, TelegramError("failed"), None]
    with pytest.raises(TelegramError):
        await sender.send_text(bot, 42, "A" * 4096 * 3)
    assert bot.send_message.await_count == 2


def test_typing_is_repeated_every_four_seconds():
    assert sender.TYPING_INTERVAL == 4


async def test_slow_typing_request_does_not_hold_up_the_reply():
    bot = AsyncMock()
    tasks = asyncio.all_tasks()

    async def hang(**kwargs):
        await asyncio.Event().wait()

    bot.send_chat_action.side_effect = hang
    async with asyncio.timeout(1):
        async with sender.typing_loop(bot, 42):
            bot.send_chat_action.assert_called_once_with(chat_id=42, action=ChatAction.TYPING)
    assert not asyncio.all_tasks() - tasks


async def test_cancelled_typing_loop_leaves_no_task():
    bot = AsyncMock()
    tasks = asyncio.all_tasks()
    entered = asyncio.Event()

    async def reply():
        async with sender.typing_loop(bot, 42):
            entered.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(reply())
    await asyncio.wait_for(entered.wait(), timeout=1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not asyncio.all_tasks() - tasks


async def test_typing_loops_are_independent(monkeypatch):
    bot = AsyncMock()
    monkeypatch.setattr(sender, "TYPING_INTERVAL", 0.001)
    repeated = asyncio.Event()
    async with sender.typing_loop(bot, 1):
        async with sender.typing_loop(bot, 2):
            pass
        bot.send_chat_action.reset_mock()

        async def action(**kwargs):
            repeated.set()

        bot.send_chat_action.side_effect = action
        await asyncio.wait_for(repeated.wait(), timeout=1)
    assert {call.kwargs["chat_id"] for call in bot.send_chat_action.call_args_list} == {1}


async def test_unexpected_typing_error_does_not_replace_the_outcome(log_capture):
    bot = AsyncMock()
    bot.send_chat_action.side_effect = RuntimeError("SecretMarker")
    async with sender.typing_loop(bot, 42):
        await asyncio.sleep(0)
    with pytest.raises(ValueError, match="body"):
        async with sender.typing_loop(bot, 42):
            await asyncio.sleep(0)
            raise ValueError("body")
    assert "bot.typing_failed" in log_capture.text and "SecretMarker" not in log_capture.text


async def test_cancellation_during_typing_cleanup_is_not_swallowed():
    bot = AsyncMock()
    tasks = asyncio.all_tasks()
    cleaning, release = asyncio.Event(), asyncio.Event()

    async def close_slowly(**kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            cleaning.set()
            await release.wait()

    async def reply():
        async with sender.typing_loop(bot, 42):
            pass

    bot.send_chat_action.side_effect = close_slowly
    task = asyncio.create_task(reply())
    await asyncio.wait_for(cleaning.wait(), timeout=1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    release.set()
    if remaining := asyncio.all_tasks() - tasks:
        await asyncio.wait(remaining, timeout=1)
    assert not asyncio.all_tasks() - tasks
