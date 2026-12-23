"""`/memory` and `/forget`: employees see and delete what is remembered about them.

Items are deleted together with every waiting extraction, under the employee's `MemoryWriteLock`,
so that the worker cannot store them again. Messages that are still waiting or being answered are
not remembered either. Without the lock nothing is deleted.
"""

import secrets
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

import structlog
from redis.asyncio import Redis
from telegram import Bot, CallbackQuery, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import CallbackQueryHandler, ContextTypes

from lavian.bot.commands import BotApplication, add_command
from lavian.bot.container import Container
from lavian.bot.keyboards import MemoryAction, forget_keyboard, memory_keyboard, parse_callback
from lavian.bot.messages import MSG_AI_BUSY
from lavian.bot.sender import split_message
from lavian.core.config import Settings
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.types import Role
from lavian.memory.long_term.snapshots import MemoryLockTimeout

ORDER = 15

MSG_MEMORY_BUSY: Final = "memory_busy"
PAGE_SIZE: Final = 10
# In UTF-16 units, as Telegram counts: a full page and its header must fit into one message.
MAX_ITEM_UNITS: Final = 390

log = structlog.get_logger()


class Deletion(StrEnum):
    """How far the deletion confirmed by the "Yes" to one question came."""

    STARTED = "started"  # Running, or failed: perhaps the memories are gone.
    DONE = "done"


# KEYS: open question, progress of its deletion. ARGV: nonce, STARTED, DONE, TTL.
_START_SCRIPT: Final = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] or redis.call('GET', KEYS[2]) == ARGV[3] then return 0 end
redis.call('SET', KEYS[2], ARGV[2], 'EX', ARGV[4])
return 1
"""

# KEYS: open question, progress of its deletion. ARGV: nonce.
_CANCEL_SCRIPT: Final = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] or redis.call('EXISTS', KEYS[2]) == 1 then return 0 end
redis.call('DEL', KEYS[1])
return 1
"""


class ForgetConfirmation:
    """The open `/forget` question of an employee; asking again replaces it.

    The progress of a deletion is kept much longer than the question is open, so that buttons
    pressed late or twice are not answered with "nothing was deleted".
    """

    PROGRESS_TTL_SECONDS: Final = 24 * 3600

    def __init__(self, redis: Redis, settings: Settings) -> None:
        self._redis = redis
        self._ttl_seconds = settings.forget_confirm_timeout_seconds
        self._start = redis.register_script(_START_SCRIPT)
        self._cancel = redis.register_script(_CANCEL_SCRIPT)

    async def open(self, employee_id: int) -> str:
        nonce = secrets.token_hex(16)
        await self._redis.set(_nonce_key(employee_id), nonce, ex=self._ttl_seconds)
        return nonce

    async def is_open(self, employee_id: int, nonce: str) -> bool:
        stored = await self._redis.get(_nonce_key(employee_id))
        return (stored.decode() if isinstance(stored, bytes) else stored) == nonce

    async def start(self, employee_id: int, nonce: str) -> bool:
        """Begin the deletion, again if it failed; False if the question is no longer open."""
        keys = [_nonce_key(employee_id), _progress_key(employee_id, nonce)]
        states = Deletion.STARTED.value, Deletion.DONE.value
        args = [nonce, *states, str(self.PROGRESS_TTL_SECONDS)]
        return bool(await self._start(keys=keys, args=args))

    async def finish(self, employee_id: int, nonce: str) -> None:
        """Close the question after its deletion."""
        key = _progress_key(employee_id, nonce)
        await self._redis.set(key, Deletion.DONE.value, ex=self.PROGRESS_TTL_SECONDS)

    async def cancel(self, employee_id: int, nonce: str) -> bool:
        """Close the question; False if it is no longer open or its deletion has started."""
        keys = [_nonce_key(employee_id), _progress_key(employee_id, nonce)]
        return bool(await self._cancel(keys=keys, args=[nonce]))

    async def progress(self, employee_id: int, nonce: str) -> Deletion | None:
        """Return None if no deletion was started with this question."""
        stored = await self._redis.get(_progress_key(employee_id, nonce))
        if stored is None:
            return None
        return Deletion(stored.decode() if isinstance(stored, bytes) else stored)


def _nonce_key(employee_id: int) -> str:
    return f"forget:{employee_id}"


def _progress_key(employee_id: int, nonce: str) -> str:
    return f"forgetrun:{employee_id}:{nonce}"


@dataclass(frozen=True, slots=True)
class _Request:
    """Who asks, and the chat to answer in."""

    bot: Bot
    chat_id: int
    owner: int
    lang: Lang

    async def send(self, text: str, keyboard: InlineKeyboardMarkup | None = None) -> int:
        """Send a new message and return its id."""
        message = await self.bot.send_message(
            chat_id=self.chat_id, text=text, reply_markup=keyboard, parse_mode=None
        )
        return message.message_id

    async def edit(self, message_id: int, text: str, keyboard: InlineKeyboardMarkup | None) -> None:
        """Replace a message; one that Telegram no longer lets us edit is sent again."""
        try:
            await self.bot.edit_message_text(
                text,
                chat_id=self.chat_id,
                message_id=message_id,
                reply_markup=keyboard,
                parse_mode=None,
            )
        except BadRequest as exc:
            if "not modified" not in exc.message.casefold():
                await self.send(text, keyboard)

    async def remove_buttons(self, message_id: int) -> None:
        """Optional, because buttons that remain are refused by their nonce."""
        try:
            await self.bot.edit_message_reply_markup(chat_id=self.chat_id, message_id=message_id)
        except TelegramError as exc:
            log.warning("memory.buttons_kept", error_type=type(exc).__name__)


class MemoryHandlers:
    def __init__(self, container: Container) -> None:
        self._services = container
        self._confirmation = ForgetConfirmation(container.redis, container.settings)

    async def memory(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if request := _request(update, context):
            await request.send(*await self._render(request, page=1))

    async def forget(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if request := _request(update, context):
            await request.send(*await self._ask(request))

    async def button(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        callback, request = update.callback_query, _request(update, context)
        if callback is None:
            return
        notice = None
        try:
            parsed = parse_callback(callback.data or "")
            if request and callback.message and parsed:
                notice = await self._press(request, callback.message.message_id, *parsed)
        finally:
            await _answer(callback, notice)

    async def _press(
        self, request: _Request, message_id: int, action: MemoryAction, argument: str
    ) -> str | None:
        """Carry out the action of a button and return what to show over the chat, if anything."""
        try:
            match action:
                case MemoryAction.DELETE:
                    await self._delete_item(request, message_id, int(argument))
                case MemoryAction.PAGE:
                    await request.edit(message_id, *await self._render(request, int(argument)))
                case MemoryAction.DELETE_ALL:
                    # In place of the list, which would otherwise keep showing deleted items.
                    await request.edit(message_id, *await self._ask(request))
                case MemoryAction.CONFIRM:
                    return await self._delete_all(request, message_id, argument)
                case MemoryAction.CANCEL:
                    return await self._cancel(request, message_id, argument)
        except MemoryLockTimeout:
            # Nothing was deleted, and the same button works again.
            log.warning("memory.delete.lock_timeout", employee_id=request.owner)
            busy = t(MSG_MEMORY_BUSY, request.lang)
            await request.send(busy)
            return busy
        return None

    async def _render(
        self, request: _Request, page: int
    ) -> tuple[str, InlineKeyboardMarkup | None]:
        """Return the text and buttons of a page, or of the last one if there are fewer."""
        memory, lang = self._services.memory, request.lang
        items, total = await memory.list(
            request.owner, offset=(page - 1) * PAGE_SIZE, limit=PAGE_SIZE
        )
        pages = max(1, -(-total // PAGE_SIZE))
        if page > pages:
            page = pages
            items, total = await memory.list(
                request.owner, offset=(page - 1) * PAGE_SIZE, limit=PAGE_SIZE
            )
        if not items:
            return t("memory.empty", lang), None
        first = (page - 1) * PAGE_SIZE + 1
        lines = [t("memory.header", lang)]
        lines += [
            f"{number}. {_shorten(item.content.get(lang))}"
            for number, item in enumerate(items, first)
        ]
        keyboard = memory_keyboard([item.id for item in items], first, page, pages, lang)
        return "\n".join(lines), keyboard

    async def _ask(self, request: _Request) -> tuple[str, InlineKeyboardMarkup]:
        nonce = await self._confirmation.open(request.owner)
        return t("forget.confirm", request.lang), forget_keyboard(nonce, request.lang)

    async def _delete_item(self, request: _Request, message_id: int, item_id: int) -> None:
        services, owner = self._services, request.owner
        async with services.memory_lock(owner):
            await self._forget_turns(owner)
            deleted = await services.memory.delete(owner, item_id)
            # Also if the item is gone: perhaps this failed after the item was deleted.
            await services.sessions.reset(owner)
        await self._report(
            request, "memory.deleted_session_reset" if deleted else "memory.item_gone"
        )
        await request.edit(message_id, *await self._render(request, page=1))

    async def _delete_all(self, request: _Request, message_id: int, nonce: str) -> str | None:
        services, owner, confirmation = self._services, request.owner, self._confirmation
        confirmed = False
        if await confirmation.is_open(owner, nonce):
            try:
                async with services.memory_lock(owner):
                    # While this waited, "No" or another "Yes" may have closed the question.
                    confirmed = await confirmation.start(owner, nonce)
                    if confirmed:
                        await self._forget_turns(owner)
                        await services.memory.delete_all(owner)
                        await services.sessions.reset(owner)
                        # Only now: after a failure the same button must work again.
                        await confirmation.finish(owner, nonce)
            except MemoryLockTimeout:
                if await confirmation.progress(owner, nonce) is None:
                    raise
        if not confirmed:
            return await self._refuse(request, message_id, nonce)
        await self._report(request, "forget.done")
        await request.remove_buttons(message_id)
        return None

    async def _cancel(self, request: _Request, message_id: int, nonce: str) -> str | None:
        if not await self._confirmation.cancel(request.owner, nonce):
            return await self._refuse(request, message_id, nonce)
        await request.send(t("forget.cancelled", request.lang))
        await request.remove_buttons(message_id)
        return None

    async def _refuse(self, request: _Request, message_id: int, nonce: str) -> str | None:
        """Answer a press that did nothing, but never deny a deletion made with this question."""
        progress = await self._confirmation.progress(request.owner, nonce)
        if progress is Deletion.STARTED:
            # Its result is still to be reported, or it failed. Then "Yes" can finish it, but only
            # while the question is open.
            is_open = await self._confirmation.is_open(request.owner, nonce)
            return t(MSG_AI_BUSY if is_open else "forget.unfinished", request.lang)
        if progress is None:
            await request.send(t("forget.expired", request.lang))
        await request.remove_buttons(message_id)
        # Repeated over the chat, in case the message that reported the deletion was not delivered.
        return t("forget.done", request.lang) if progress is Deletion.DONE else None

    async def _forget_turns(self, owner: int) -> None:
        """Let no turn that has begun be extracted, whether its snapshot is stored or not yet."""
        await self._services.snapshots.mark_deletion(owner)
        await self._services.snapshots.delete_all(owner)

    async def _report(self, request: _Request, key: str) -> None:
        """Report the result, and keep earlier messages out of the next session.

        The session has ended, but a message sent before the deletion may still be waiting or
        being answered. It would start the next session, perhaps with what was just deleted. A
        button press has no message id to compare with, but the report is newer than all of them,
        so its id is the marker. That of the list would be older than the marker of a previous
        deletion, so the second item deleted from it would reset nothing.
        """
        report_id = await request.send(t(key, request.lang))
        await self._services.sessions.reset(request.owner, message_id=report_id)


def _request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> _Request | None:
    chat, data = update.effective_chat, context.user_data
    if chat is None or data is None or data["principal"].employee_id is None:
        return None
    return _Request(context.bot, chat.id, data["principal"].employee_id, data["lang"])


def _shorten(text: str) -> str:
    chunks = split_message(text, MAX_ITEM_UNITS)
    return chunks[0] + "…" if len(chunks) > 1 else text


async def _answer(callback: CallbackQuery, text: str | None) -> None:
    """Stop the button's spinner. Fails if waiting for the lock took too long, which is harmless."""
    try:
        await callback.answer(text)
    except TelegramError as exc:
        log.warning("bot.callback_answer_failed", error_type=type(exc).__name__)


def register(application: BotApplication, container: Container) -> None:
    handlers, registry = MemoryHandlers(container), container.registry
    add_command(application, registry, "memory", handlers.memory, "cmd.memory.desc", Role.EMPLOYEE)
    add_command(application, registry, "forget", handlers.forget, "cmd.forget.desc", Role.EMPLOYEE)
    application.add_handler(CallbackQueryHandler(handlers.button, pattern=r"^(mem|fg):"))
