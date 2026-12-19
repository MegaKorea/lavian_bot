import asyncio
from unittest.mock import AsyncMock

import pytest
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
