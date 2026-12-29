"""Private-chat, duplicate, identity, quota and message checks, in that order."""

from collections.abc import Callable
from typing import NoReturn

import structlog
from telegram import MessageEntity, Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import ApplicationHandlerStop, ContextTypes

from lavian.bot.container import Container
from lavian.bot.document_dialog import DialogStore
from lavian.bot.document_keyboards import parse_dialog_callback
from lavian.bot.messages import (
    MSG_BLOCKED,
    MSG_NOT_APPROVED,
    MSG_RATE_LIMITED,
    MSG_TOO_LONG,
    MSG_UNSUPPORTED,
    reply_fixed,
)
from lavian.i18n.resolve import resolve_display_language
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.policy import PermissionPolicy
from lavian.identity.types import EmployeeStatus, Permission, Principal, Role, language_code_or_none

log = structlog.get_logger()


def command_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str | None:
    msg = update.message
    if not msg or not msg.text or not msg.entities:
        return None
    entity = msg.entities[0]
    if entity.offset or entity.type != MessageEntity.BOT_COMMAND:
        return None
    name, separator, bot = msg.text[1 : entity.length].partition("@")
    if separator and bot.casefold() != context.bot.username.casefold():
        return None
    return name.casefold()


def _document_action(update: Update, actor: Principal, enabled: bool) -> bool:
    if not enabled or not PermissionPolicy.allows(actor, Permission.MANAGE_DOCUMENTS):
        return False
    if callback := update.callback_query:
        return isinstance(callback.data, str) and callback.data.startswith(("doc:", "docs:"))
    msg = update.message
    return bool(msg and (msg.document or msg.photo or msg.voice or msg.video or msg.audio))


class Gates:
    def __init__(self, container: Container):
        self.services = container

    async def __call__(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat, user = update.effective_chat, update.effective_user
        callback = update.callback_query
        fields: dict[str, object] = dict(
            telegram_user_id=user.id if user else None,
            update_type="callback" if callback else "message",
        )

        def log_rejection(reason: str) -> None:
            """Call this before replying to a rejected update, because the reply may fail."""
            log.info("update.rejected", reason=reason, **fields)

        def reject(reason: str) -> NoReturn:
            log_rejection(reason)
            raise ApplicationHandlerStop

        if (
            not chat
            or chat.type != ChatType.PRIVATE
            or not user
            or user.is_bot
            or (not update.message and not callback)
        ):
            reject("unsupported_update")
        if not await self.services.deduper.first_time(update.update_id):
            reject("duplicate")

        identity = self.services.identity
        actor = await identity.get_principal(user.id)
        if actor.role == Role.ADMIN:
            # A cached role can outlive a failed invalidation.
            actor = await identity.get_principal(user.id, fresh=True)
        lang, source = resolve_display_language(
            actor.preferred_language, user.language_code, actor.telegram_language_code
        )
        fields.update(employee_id=actor.employee_id, lang=lang.value, lang_source=source)
        data = context.user_data
        if data is None:
            reject("missing_context")
        data.update(principal=actor, lang=lang, lang_source=source)

        documents = _document_action(update, actor, self.services.settings.documents_enabled)
        if (
            callback
            and isinstance(callback.data, str)
            and actor.employee_id is not None
            and self.services.settings.documents_enabled
            and not documents
            and (dialog := parse_dialog_callback(callback.data))
        ):
            # Inactive and throttled users never reach the handler. End even their open dialogs.
            await DialogStore(self.services.redis, self.services.settings).cancel(
                actor.employee_id, dialog[1]
            )
        if actor.status != EmployeeStatus.ACTIVE or actor.employee_id is None:
            if callback:
                log_rejection("inactive_callback")
                await callback.answer()
                raise ApplicationHandlerStop
            if (
                actor.status in (None, EmployeeStatus.PENDING)
                and command_name(update, context) == "start"
            ):
                if not await self.services.start_limiter.allow(user.id):
                    reject("start_rate_limited")
            else:
                blocked = actor.status == EmployeeStatus.BLOCKED
                log_rejection("blocked" if blocked else "not_approved")
                if await self.services.anon_throttle.allow(user.id):
                    await reply_fixed(
                        update,
                        context,
                        MSG_BLOCKED if blocked else MSG_NOT_APPROVED,
                        telegram_id=user.id,
                    )
                raise ApplicationHandlerStop
        else:
            await self._active(update, context, actor, lang, log_rejection, documents)

        if update.message and not documents:
            if update.message.text is None:
                log_rejection("unsupported")
                await reply_fixed(update, context, MSG_UNSUPPORTED)
                raise ApplicationHandlerStop
            limit = self.services.settings.max_message_chars
            if len(update.message.text) > limit:
                log_rejection("too_long")
                await reply_fixed(update, context, MSG_TOO_LONG, max=limit)
                raise ApplicationHandlerStop
        log.info("update.received", reason="accepted", **fields)

    async def _active(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        actor: Principal,
        lang: Lang,
        log_rejection: Callable[[str], None],
        documents: bool,
    ) -> None:
        callback = update.callback_query
        user = update.effective_user
        if actor.employee_id is None or user is None:
            log_rejection("missing_identity")
            raise ApplicationHandlerStop
        decision = await self.services.rate_limiter.hit(
            actor.employee_id, "documents" if documents else "minute"
        )
        if not decision.allowed:
            log_rejection("rate_limited")
            if callback:
                try:
                    await callback.answer()
                except TelegramError as exc:
                    # The quota notice below is due only once per window, so still send it.
                    log.warning("bot.callback_answer_failed", error_type=type(exc).__name__)
            if decision.should_notify:
                await reply_fixed(
                    update,
                    context,
                    MSG_RATE_LIMITED,
                    limit=decision.limit,
                    window=t("rate_window.minute", lang),
                    reset_at=decision.reset_at,
                )
            raise ApplicationHandlerStop
        code = language_code_or_none(user.language_code)
        if code and code != actor.telegram_language_code:
            try:
                await self.services.identity.update_telegram_language(user.id, code)
            except Exception as exc:
                log.warning("identity.language_update_failed", error_type=type(exc).__name__)
