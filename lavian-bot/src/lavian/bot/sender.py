"""Plain-text delivery and cancellable typing indicators."""

import asyncio
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from telegram import Bot, InlineKeyboardMarkup, LinkPreviewOptions
from telegram.constants import ChatAction, MessageLimit

TYPING_INTERVAL = 4.0
# Where a message may be cut, best first: after a line, a sentence, a word.
_BREAKS = (re.compile(r"\n"), re.compile(r"[.!?…]\s"), re.compile(r"\s"))
log = structlog.get_logger()


def split_message(text: str, limit: int = MessageLimit.MAX_TEXT_LENGTH) -> list[str]:
    """Cut after a line, else a sentence, else a word, and preserve every character.

    The limit counts UTF-16 units, as Telegram does.
    """
    if limit < 1:
        raise ValueError("limit must be positive")
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = start
        units = 0
        while end < len(text):
            units += 2 if ord(text[end]) > 0xFFFF else 1
            if units > limit:
                break
            end += 1
        if end == start:
            raise ValueError("limit too small for a Unicode character")
        if end < len(text):
            end = _last_break(text, start, end)
        chunks.append(text[start:end])
        start = end
    return chunks


def _last_break(text: str, start: int, end: int) -> int:
    for pattern in _BREAKS:
        cuts = [match.end() for match in pattern.finditer(text, start, end)]
        if cuts:
            return cuts[-1]
    return end


async def send_text(
    bot: Bot,
    chat_id: int,
    text: str,
    *,
    link_preview: bool = True,
    keyboard: InlineKeyboardMarkup | None = None,
) -> None:
    """Send the text in as many messages as it needs, with the keyboard under the last one.

    With a preview, Telegram's servers open the first link of a message as soon as it is sent. Turn
    it off for a text that may contain a link from an untrusted source.
    """
    options: dict[str, Any] = {}
    if not link_preview:
        options["link_preview_options"] = LinkPreviewOptions(is_disabled=True)
    # Telegram refuses blank messages, which would lose the remaining chunks.
    chunks = [chunk for chunk in split_message(text) if chunk.strip()]
    for number, chunk in enumerate(chunks, start=1):
        if keyboard and number == len(chunks):
            options["reply_markup"] = keyboard
        await bot.send_message(chat_id=chat_id, text=chunk, parse_mode=None, **options)


async def _typing(bot: Bot, chat_id: int) -> None:
    try:
        await bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
    except Exception as exc:  # The indicator is optional; the reply is not.
        log.warning("bot.typing_failed", error_type=type(exc).__name__)


@asynccontextmanager
async def typing_loop(bot: Bot, chat_id: int) -> AsyncIterator[None]:
    async def repeat() -> None:
        while True:
            await _typing(bot, chat_id)
            await asyncio.sleep(TYPING_INTERVAL)

    task = asyncio.create_task(repeat())
    try:
        # Let the first request start now, but do not make the block wait for a slow answer.
        await asyncio.sleep(0)
        yield
    finally:
        task.cancel()
        # Unlike `await task`, this raises only when our own caller is cancelled.
        await asyncio.wait({task})
