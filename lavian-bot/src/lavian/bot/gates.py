"""Private-chat, duplicate, identity, quota and message checks, in that order."""

from collections.abc import Callable
from typing import NoReturn

import structlog
from telegram import MessageEntity, Update
from telegram.constants import ChatType
from telegram.ext import ApplicationHandlerStop, ContextTypes

from lavian.bot.container import Container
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
from lavian.identity.types import EmployeeStatus, Principal, Role, language_code_or_none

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

        def reject(reason: str) -> NoReturn:
            log.info("update.rejected", reason=reason, **fields)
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

        if actor.status != EmployeeStatus.ACTIVE or actor.employee_id is None:
            if callback:
                await callback.answer()
                reject("inactive_callback")
            if (
                actor.status in (None, EmployeeStatus.PENDING)
                and command_name(update, context) == "start"
            ):
                if not await self.services.start_limiter.allow(user.id):
                    reject("start_rate_limited")
            else:
                blocked = actor.status == EmployeeStatus.BLOCKED
                if await self.services.anon_throttle.allow(user.id):
                    await reply_fixed(
                        update,
                        context,
                        MSG_BLOCKED if blocked else MSG_NOT_APPROVED,
                        telegram_id=user.id,
                    )
                reject("blocked" if blocked else "not_approved")
        else:
            await self._active(update, context, actor, lang, reject)

        if update.message:
            if update.message.text is None:
                await reply_fixed(update, context, MSG_UNSUPPORTED)
                reject("unsupported")
            limit = self.services.settings.max_message_chars
            if len(update.message.text) > limit:
                await reply_fixed(update, context, MSG_TOO_LONG, max=limit)
                reject("too_long")
        log.info("update.received", reason="accepted", **fields)

    async def _active(
        self,
        update: Update,
        context: ContextTypes.DEFAULT_TYPE,
        actor: Principal,
        lang: Lang,
        reject: Callable[[str], NoReturn],
    ) -> None:
        callback = update.callback_query
        user = update.effective_user
        if actor.employee_id is None or user is None:
            reject("missing_identity")
        decision = await self.services.rate_limiter.hit(actor.employee_id, "minute")
        if not decision.allowed:
            if callback:
                await callback.answer()
            if decision.should_notify:
                await reply_fixed(
                    update,
                    context,
                    MSG_RATE_LIMITED,
                    limit=decision.limit,
                    window=t("rate_window.minute", lang),
                    reset_at=decision.reset_at,
                )
            reject("rate_limited")
        code = language_code_or_none(user.language_code)
        if code and code != actor.telegram_language_code:
            try:
                await self.services.identity.update_telegram_language(user.id, code)
            except Exception as exc:
                log.warning("identity.language_update_failed", error_type=type(exc).__name__)
