"""Answers text messages of active employees (DESIGN-001, "Xử lý một tin văn bản")."""

import asyncio
import time
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Final
from uuid import UUID

import structlog
from telegram import Message, Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes, MessageHandler, filters

from lavian.agent.context import ChatContext, LanguageContext
from lavian.agent.runner import AgentReply
from lavian.bot.commands import BotApplication
from lavian.bot.container import Container
from lavian.bot.messages import (
    MSG_AI_BUSY,
    MSG_BUSY_PREVIOUS,
    MSG_DONT_REMEMBER_ACK,
    MSG_DONT_REMEMBER_RETRY,
    MSG_RATE_LIMITED,
    reply_fixed,
)
from lavian.bot.sender import send_text, typing_loop
from lavian.core.guards import RateDecision, UserBusy
from lavian.core.injection import looks_like_injection
from lavian.i18n.detect import detect_language_request
from lavian.i18n.translate import t, welcome_text
from lavian.i18n.types import Lang
from lavian.identity.types import Principal
from lavian.memory.long_term.sensitive import contains_sensitive, is_do_not_remember
from lavian.memory.long_term.snapshots import DeletionMark
from lavian.memory.short_term import TurnRef

ORDER = 20

# A turn must end before its `UserLock` expires, as the lock is not renewed. The remainder of
# the lock's lifetime covers its slow acquisition and release.
TURN_SHARE_OF_LOCK: Final = 10 / 12
APOLOGY_SHARE_OF_LOCK: Final = 1 / 12
# Slightly more than the publisher needs to give up on a broker that does not answer.
ENQUEUE_TIMEOUT_SECONDS: Final = 5

log = structlog.get_logger()


@dataclass(slots=True)
class _Turn:
    """One message and how far its processing came, which decides how a failure is answered."""

    message: Message
    text: str
    principal: Principal
    employee_id: int
    lang: Lang
    started: float
    first_action_ms: int
    # Tells whether the employee deleted memories while this turn waited or was answered.
    deletion_mark: DeletionMark
    # Sent if the processing fails before the answer is being sent.
    apology: str
    # What a "don't remember this" message is told about the turn before it.
    forget_notice: str | None = None
    # Set before sending: from then on a part of the answer may have been delivered.
    answering: bool = False
    # The stored snapshot that the worker is to be told about.
    extraction: tuple[UUID, int] | None = None


class ChatHandler:
    def __init__(self, container: Container) -> None:
        self._services = container

    async def __call__(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        started = time.perf_counter()
        message, data = update.message, context.user_data
        if message is None or message.text is None or data is None:
            return
        principal: Principal = data["principal"]
        if principal.employee_id is None:
            return
        # Before waiting for the lock: a deletion must also cover the messages that wait. Without
        # the mark the message is not processed, just as without the lock.
        mark = await self._services.snapshots.read_deletion_mark(principal.employee_id)
        async with typing_loop(context.bot, message.chat_id):
            turn = _Turn(
                message=message,
                text=message.text,
                principal=principal,
                employee_id=principal.employee_id,
                lang=data["lang"],
                started=started,
                first_action_ms=_ms_since(started),
                deletion_mark=mark,
                apology=t(MSG_AI_BUSY, data["lang"]),
            )
            try:
                async with self._services.user_lock.acquire(turn.employee_id):
                    await self._process(context, turn)
            except UserBusy:
                await reply_fixed(update, context, MSG_BUSY_PREVIOUS)
        # Neither the typing indicator nor the employee's next message waits for the broker.
        if turn.extraction is not None:
            await self._enqueue(turn.employee_id, *turn.extraction)

    async def _process(self, context: ContextTypes.DEFAULT_TYPE, turn: _Turn) -> None:
        """Answer the message, or apologize if that fails before the answer is being sent."""
        lock_seconds = self._services.user_lock.TTL_SECONDS
        try:
            async with asyncio.timeout(lock_seconds * TURN_SHARE_OF_LOCK):
                await self._answer(context, turn)
        except TelegramError:
            # Another message would most likely fail as well. The error handler logs this.
            raise
        except Exception as exc:
            log.warning("chat.failed", employee_id=turn.employee_id, error_type=type(exc).__name__)
            if turn.answering:
                return
            try:
                async with asyncio.timeout(lock_seconds * APOLOGY_SHARE_OF_LOCK):
                    await self._send(context, turn, turn.apology)
            except TimeoutError:
                # Not raised: the error handler would apologize again, perhaps a second time.
                log.warning("chat.apology_timeout", employee_id=turn.employee_id)

    async def _answer(self, context: ContextTypes.DEFAULT_TYPE, turn: _Turn) -> None:
        services, employee_id, text = self._services, turn.employee_id, turn.text
        do_not_remember = is_do_not_remember(text)
        if do_not_remember:
            # Until the forgetter reports success, nothing may claim that it did.
            turn.forget_notice = MSG_DONT_REMEMBER_RETRY
        decision = await services.rate_limiter.hit(employee_id, "day")
        if not decision.allowed:
            await self._refuse(context, turn, decision)
            return

        # Before anything that can fail for long, so that the message is not lost (AC-17).
        message_id = turn.message.message_id
        session = await services.sessions.append(employee_id, "user", text, message_id=message_id)
        session_id, number = session.session_id, session.turn
        if do_not_remember:
            # Directly after the message was stored: after a failure in between, the next request
            # would be about this message and nobody would know what was not forgotten.
            await self._forget_previous(
                turn, session.previous, uncertain=session.previous_uncertain
            )
            # A message sent before `/new` must not see the conversation that began after it.
            if not session.superseded:
                session = await services.sessions.load(employee_id)
        requested_language = detect_language_request(text)
        if requested_language is not None:
            await services.sessions.set_reply_language(
                employee_id, requested_language, message_id=message_id
            )
            session = session.model_copy(update={"reply_language": requested_language})
        injection_suspected = looks_like_injection(text)
        remember = not (
            do_not_remember
            or injection_suspected
            or turn.message.forward_origin is not None
            or contains_sensitive(text)
        )
        if not turn.principal.welcomed:
            # The gates read the profile before this message had the lock, so the message before
            # it may have been greeted since.
            turn.principal = await services.identity.get_principal(
                turn.principal.telegram_user_id, fresh=True
            )

        async with asyncio.timeout(services.settings.llm_timeout_seconds):
            reply = await services.agent_runner.run(
                turn.principal,
                ChatContext("private", turn.message.chat_id),
                session,
                text,
                LanguageContext(display=turn.lang, session=session.reply_language),
                injection_suspected=injection_suspected,
            )
        greeting = (
            None if turn.principal.welcomed else welcome_text(turn.principal.full_name, turn.lang)
        )
        turn.answering = True
        await self._send(context, turn, reply.text, greeting=greeting)
        self._log_reply(
            turn,
            reply,
            session_lang_set=requested_language is not None,
            injection_suspected=injection_suspected,
        )

        # The employee has the answer: from here on failures are only logged, each on its own.
        if greeting is not None:
            await self._after_reply(turn, "welcomed", services.identity.mark_welcomed(employee_id))
        # Without the greeting and the notice, which the model would imitate in later turns.
        await self._after_reply(
            turn,
            "session",
            services.sessions.append(employee_id, "assistant", reply.text, message_id=message_id),
        )
        # The snapshot is stored under the lock: a "don't remember this" right after this message
        # must find it.
        if remember:
            stored = await self._after_reply(
                turn,
                "snapshot",
                services.snapshots.put(
                    employee_id, session_id, number, text, reply.text, begun=turn.deletion_mark
                ),
            )
            if stored:
                turn.extraction = (session_id, number)
            elif stored is False:
                log.info("chat.not_remembered", employee_id=employee_id, reason="deletion")

    async def _refuse(
        self, context: ContextTypes.DEFAULT_TYPE, turn: _Turn, decision: RateDecision
    ) -> None:
        """Tell that the daily quota is used up, but still forget the previous turn if asked to."""
        notice = ""
        if decision.should_notify:
            notice = t(
                MSG_RATE_LIMITED,
                turn.lang,
                limit=decision.limit,
                window=t("rate_window.day", turn.lang),
                reset_at=decision.reset_at,
            )
        # The notice is not repeated today, so it must also be sent if forgetting fails.
        turn.apology = notice
        if turn.forget_notice is not None:
            # The refused message opens no turn, so the latest one is the one before it.
            previous = await self._services.sessions.last_turn(turn.employee_id)
            await self._forget_previous(turn, previous)
        turn.answering = True
        # Without any text nothing is sent.
        await self._send(context, turn, notice)

    async def _forget_previous(
        self, turn: _Turn, previous: TurnRef | None, *, uncertain: bool = False
    ) -> None:
        services = self._services
        try:
            outcome = await services.previous_turn_forgetter.forget(turn.employee_id, previous)
        except Exception:
            # Perhaps the turn is still in the session, where the agent would see it next time.
            if previous is not None:
                try:
                    await services.sessions.remove_turn(turn.employee_id, *previous)
                except Exception as exc:
                    log.warning(
                        "chat.previous_turn_kept",
                        employee_id=turn.employee_id,
                        error_type=type(exc).__name__,
                    )
            raise
        if outcome == "ack" and not uncertain:
            turn.forget_notice = MSG_DONT_REMEMBER_ACK

    async def _send(
        self,
        context: ContextTypes.DEFAULT_TYPE,
        turn: _Turn,
        text: str,
        *,
        greeting: str | None = None,
    ) -> None:
        """Send the text with the fixed texts around it, which use the display language."""
        notice = t(turn.forget_notice, turn.lang) if turn.forget_notice else None
        parts = [part for part in (greeting, text, notice) if part]
        await send_text(context.bot, turn.message.chat_id, "\n\n".join(parts))

    async def _after_reply[T](self, turn: _Turn, step: str, action: Awaitable[T]) -> T | None:
        """Run a step that must not disturb the delivered answer; None if it failed."""
        try:
            return await action
        except Exception as exc:
            log.warning(
                "chat.after_reply_failed",
                employee_id=turn.employee_id,
                reason=step,
                error_type=type(exc).__name__,
            )
            return None

    async def _enqueue(self, employee_id: int, session_id: UUID, turn: int) -> None:
        """Ask for the extraction. If this fails, the turn is not remembered."""
        try:
            async with asyncio.timeout(ENQUEUE_TIMEOUT_SECONDS):
                await self._services.extraction_queue.enqueue(employee_id, session_id, turn)
        except Exception as exc:
            log.warning(
                "chat.enqueue_failed", employee_id=employee_id, error_type=type(exc).__name__
            )

    def _log_reply(
        self, turn: _Turn, reply: AgentReply, *, session_lang_set: bool, injection_suspected: bool
    ) -> None:
        log.info(
            "chat.reply",
            employee_id=turn.employee_id,
            latency_ms=_ms_since(turn.started),
            first_action_ms=turn.first_action_ms,
            guarded=reply.guarded,
            prompt_tokens=reply.usage.prompt_tokens,
            completion_tokens=reply.usage.completion_tokens,
            lang=turn.lang,
            session_lang_set=session_lang_set,
            injection_suspected=injection_suspected,
        )


def _ms_since(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def register(application: BotApplication, container: Container) -> None:
    text_message = filters.UpdateType.MESSAGE & filters.TEXT & ~filters.COMMAND
    application.add_handler(
        MessageHandler(text_message & filters.ChatType.PRIVATE, ChatHandler(container))
    )
