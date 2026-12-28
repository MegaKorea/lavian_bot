"""Telegram for the document worker: loads uploaded files and reports results (ADR-013).

The worker never asks for updates, so it does not compete with the process that runs the bot.
"""

import asyncio
from typing import Final

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from telegram import Bot
from telegram.error import BadRequest, TelegramError
from telegram.request import HTTPXRequest

from lavian.bot.document_keyboards import retry_keyboard
from lavian.bot.document_texts import report_text
from lavian.bot.sender import send_text
from lavian.core.config import Settings
from lavian.i18n.resolve import resolve_display_language
from lavian.identity import repository as identity
from lavian.identity.types import EmployeeStatus
from lavian.knowledge.ingestion import IngestOutcome
from lavian.knowledge.parsing.reader import Rejected
from lavian.knowledge.types import RejectReason

# Also the largest file that Telegram gives to a bot.
MAX_FILE_BYTES: Final = 20 * 1024 * 1024
CONNECT_TIMEOUT_SECONDS: Final = 10
# For each part of a file, not for all of it.
READ_TIMEOUT_SECONDS: Final = 30
REPORT_TIMEOUT_SECONDS: Final = 15

log = structlog.get_logger()


def create_bot(settings: Settings) -> Bot:
    """Create a client that connects on first use. The caller must close it with `close_bot`."""
    request = HTTPXRequest(
        connect_timeout=CONNECT_TIMEOUT_SECONDS, read_timeout=READ_TIMEOUT_SECONDS
    )
    token = settings.telegram_bot_token.get_secret_value()
    # Otherwise the bot would create a second client, for the updates that it never asks for.
    return Bot(token, request=request, get_updates_request=request)


async def close_bot(bot: Bot) -> None:
    # `Bot.shutdown` does nothing unless `Bot.initialize` has called Telegram before.
    await bot.request.shutdown()


class DownloadFailed(Exception):  # noqa: N818
    """Telegram did not give the file. Holds only the type of the original error.

    The address of a file contains the bot token, and that error may quote it.
    """


class TelegramFiles:
    """`FileSource` that keeps the file in memory only (AC-17)."""

    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    async def fetch(self, file_id: str) -> bytes:
        try:
            return await self._load(file_id)
        except TelegramError as error:
            failure = _describe(error)
        # Raised outside the except block so that the original error is not kept in __context__.
        raise failure

    async def _load(self, file_id: str) -> bytes:
        file = await self._bot.get_file(file_id)
        if file.file_size and file.file_size > MAX_FILE_BYTES:
            raise Rejected(RejectReason.TOO_LARGE)
        data = await file.download_as_bytearray()
        # Telegram does not always tell the size.
        if len(data) > MAX_FILE_BYTES:
            raise Rejected(RejectReason.TOO_LARGE)
        return bytes(data)


def _describe(error: TelegramError) -> Rejected | DownloadFailed:
    # Telegram has no code of its own for this refusal, and trying again would not help.
    if isinstance(error, BadRequest) and "too big" in error.message.lower():
        return Rejected(RejectReason.TOO_LARGE)
    error_type = type(error).__name__
    log.warning("documents.download_failed", error_type=error_type)
    return DownloadFailed(error_type)


class DocumentReporter:
    """Tells the person responsible for a document how the work on it ended (AC-2, AC-3)."""

    def __init__(self, bot: Bot, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._bot = bot
        self._sessions = sessions

    async def send(self, outcome: IngestOutcome) -> None:
        """Send the report. An error is only logged: `/docs` shows the status as well."""
        try:
            async with asyncio.timeout(REPORT_TIMEOUT_SECONDS):
                await self._send(outcome)
        except asyncio.CancelledError:
            # The task ran out of time. Nobody else knows that this report is missing.
            log.warning(
                "documents.report_failed", document_id=outcome.document_id, reason="cancelled"
            )
            raise
        except Exception as error:
            log.warning("documents.report_failed", document_id=outcome.document_id, exc_info=error)

    async def _send(self, outcome: IngestOutcome) -> None:
        async with self._sessions() as session:
            person = await identity.read_profile_by_id(session, outcome.responsible_id)
            departments = dict(await identity.departments(session))
        # Somebody who has lost only the role is told so. A blocked account gets nothing.
        if person is None or person.status != EmployeeStatus.ACTIVE:
            return
        lang, _ = resolve_display_language(
            person.preferred_language, None, person.telegram_language_code
        )
        text = report_text(outcome, departments, lang)
        keyboard = None
        if outcome.can_retry:
            keyboard = retry_keyboard(outcome.document_id, lang)
        # The name of a file may look like a link.
        await send_text(
            self._bot, person.telegram_user_id, text, link_preview=False, keyboard=keyboard
        )
