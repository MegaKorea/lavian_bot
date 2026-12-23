"""Basic commands and the fallback for unregistered commands."""

import structlog
from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, filters

from lavian.bot.commands import BotApplication, add_command
from lavian.bot.container import Container
from lavian.bot.gates import command_name
from lavian.bot.messages import MSG_NEW_DONE, reply_fixed
from lavian.bot.sender import send_text
from lavian.core import clock
from lavian.i18n.translate import t, welcome_text
from lavian.identity.types import EmployeeStatus, PendingAccount, Principal, Role

ORDER = 10


def register(application: BotApplication, container: Container) -> None:
    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        user = update.effective_user
        data = context.user_data
        if not user or data is None:
            return
        actor: Principal = data["principal"]
        if actor.status in (None, EmployeeStatus.PENDING):
            actor, created = await container.identity.register_pending(
                user.id, user.full_name, user.language_code
            )
            data["principal"] = actor
            if created:
                account = PendingAccount.from_telegram(user.id, user.full_name, clock.now())
                for hook in container.on_pending_registered:
                    try:
                        await hook(account)
                    except Exception as exc:
                        structlog.get_logger().warning(
                            "bot.pending_hook_failed", error_type=type(exc).__name__
                        )
        lang = data["lang"]
        if actor.status == EmployeeStatus.ACTIVE:
            text = welcome_text(actor.full_name, lang)
        elif actor.status == EmployeeStatus.BLOCKED:
            text = t("blocked", lang)
        else:
            text = t("not_approved", lang, telegram_id=user.id)
        await send_text(context.bot, user.id, text)

    async def show_commands(
        update: Update, context: ContextTypes.DEFAULT_TYPE, *, unknown: bool = False
    ) -> None:
        data = context.user_data
        if data and update.effective_chat:
            text = container.registry.render(data["principal"], data["lang"], unknown=unknown)
            await send_text(context.bot, update.effective_chat.id, text)

    async def new(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message, data = update.message, context.user_data
        if message is None or data is None or data["principal"].employee_id is None:
            return
        # Messages sent before this one may still be waiting; the id keeps them out.
        await container.sessions.reset(data["principal"].employee_id, message_id=message.message_id)
        await reply_fixed(update, context, MSG_NEW_DONE)

    add_command(application, container.registry, "start", start, "cmd.start.desc")
    add_command(
        application, container.registry, "help", show_commands, "cmd.help.desc", Role.EMPLOYEE
    )
    add_command(application, container.registry, "new", new, "cmd.new.desc", Role.EMPLOYEE)

    async def fallback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        name = command_name(update, context)
        if name and not container.registry.knows(name):
            await show_commands(update, context, unknown=True)

    application.add_handler(
        MessageHandler(filters.UpdateType.MESSAGE & filters.COMMAND, fallback), group=1
    )
