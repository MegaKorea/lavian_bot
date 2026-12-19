"""Plain-text delivery and cancellable typing indicators."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import structlog
from telegram import Bot
from telegram.constants import ChatAction, MessageLimit
from telegram.error import TelegramError

TYPING_INTERVAL = 4.0
log = structlog.get_logger()


def split_message(text: str, limit: int = MessageLimit.MAX_TEXT_LENGTH) -> list[str]:
    """Prefer complete lines and preserve every character, including newlines."""
    if limit < 1:
        raise ValueError("limit must be positive")
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start
        last_line = start
        units = 0
        while end < len(text):
            units += 2 if ord(text[end]) > 0xFFFF else 1
            if units > limit:
                break
            if text[end] == "\n":
                last_line = end + 1
            end += 1
        if end == start:
            raise ValueError("limit too small for a Unicode character")
        if end < len(text) and last_line > start:
            end = last_line
        chunks.append(text[start:end])
        start = end
    return chunks


async def send_text(bot: Bot, chat_id: int, text: str) -> None:
    for chunk in split_message(text):
        await bot.send_message(chat_id=chat_id, text=chunk, parse_mode=None)


async def _typing(bot: Bot, chat_id: int) -> None:
    try:
        await bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    except TelegramError as exc:
        log.warning("bot.typing_failed", error_type=type(exc).__name__)


@asynccontextmanager
async def typing_loop(bot: Bot, chat_id: int) -> AsyncIterator[None]:
    async def repeat() -> None:
        while True:
            await asyncio.sleep(TYPING_INTERVAL)
            await _typing(bot, chat_id)

    await _typing(bot, chat_id)
    task = asyncio.create_task(repeat())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
