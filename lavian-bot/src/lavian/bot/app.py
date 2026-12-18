from typing import Any

import structlog
from telegram import Message, Update, User
from telegram.constants import MessageLimit
from telegram.ext import Application, ContextTypes, MessageHandler, filters

from lavian.bot.commands import CommandRegistry
from lavian.bot.handlers import admin
from lavian.core import clock
from lavian.i18n.resolve import resolve_display_language
from lavian.i18n.translate import t, welcome_text
from lavian.identity.policy import PermissionPolicy
from lavian.identity.service import IdentityService
from lavian.identity.types import EmployeeStatus, PendingAccount, Permission, Role


class ProfileCommands:
    def __init__(self, identity: IdentityService, send: admin.SendNotice | None = None):
        self.identity = identity
        self.registry = CommandRegistry()
        self.on_pending_registered: list[admin.PendingHook] = []
        for name in ("start", "help"):
            self.registry.add(name, f"cmd.{name}.desc", Role.EMPLOYEE)
        self.admin = admin.register(self.registry, identity, self.on_pending_registered, send)

    async def _registered(self, user: User) -> None:
        account = PendingAccount.from_telegram(user.id, user.full_name, clock.now())
        for hook in self.on_pending_registered:
            try:
                await hook(account)
            except Exception as exc:
                structlog.get_logger().warning(
                    "bot.pending_hook_failed", error_type=type(exc).__name__
                )

    async def reply(self, user: User, name: str, args: str) -> str:
        actor = await self.identity.get_principal(user.id)
        # Recheck privileged reads after a failed eviction without bypassing anonymous caching.
        if actor.role == Role.ADMIN:
            actor = await self.identity.get_principal(user.id, fresh=True)
        if name == "start" and actor.status in (None, EmployeeStatus.PENDING):
            actor, created = await self.identity.register_pending(
                user.id, user.full_name, user.language_code
            )
            if created:
                await self._registered(user)
        elif (
            actor.employee_id is not None
            and user.language_code
            and actor.telegram_language_code != user.language_code
        ):
            await self.identity.update_telegram_language(user.id, user.language_code)
        lang, _ = resolve_display_language(
            actor.preferred_language, user.language_code, actor.telegram_language_code
        )
        if actor.status == EmployeeStatus.BLOCKED:
            return t("blocked", lang)
        if not PermissionPolicy.allows(actor, Permission.CHAT):
            return t("not_approved", lang, telegram_id=user.id)
        if name == "start":
            return welcome_text(actor.full_name, lang)
        if name in admin.COMMANDS and PermissionPolicy.allows(actor, Permission.MANAGE_EMPLOYEES):
            return await self.admin.reply(name, actor, lang, args)
        lines = [t("help.header" if name == "help" else "unknown_command", lang)]
        lines.extend(
            f"/{info.name} — {t(info.description_key, lang)}"
            for info in self.registry.visible_for(actor)
        )
        return "\n".join(lines)

    async def handle(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message, user = update.message, update.effective_user
        if not message or not message.text or not user or user.is_bot:
            return
        command, *args = message.text[1:].split(maxsplit=1)
        name, suffix, bot = command.partition("@")
        if suffix and bot.casefold() != context.bot.username.casefold():
            return
        reply = await self.reply(user, name.casefold(), args[0] if args else "")
        await send_lines(message, reply)


async def send_lines(message: Message, text: str) -> None:
    # Profile fields are bounded. Split the pending list only between accounts.
    chunk = ""
    for line in text.splitlines():
        candidate = f"{chunk}\n{line}" if chunk else line
        if len(candidate.encode("utf-16-le")) // 2 > MessageLimit.MAX_TEXT_LENGTH:
            await message.reply_text(chunk, parse_mode=None)
            chunk = line
        else:
            chunk = candidate
    if chunk:
        await message.reply_text(chunk, parse_mode=None)


async def handle_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    structlog.get_logger().error("bot.command_failed", error_type=type(context.error).__name__)


def register_profiles(
    application: Application[Any, Any, Any, Any, Any, Any], identity: IdentityService
) -> None:
    async def send(uid: int, text: str) -> None:
        await application.bot.send_message(chat_id=uid, text=text, parse_mode=None)

    commands = ProfileCommands(identity, send)
    application.add_handler(
        MessageHandler(
            filters.UpdateType.MESSAGE & filters.ChatType.PRIVATE & filters.COMMAND, commands.handle
        )
    )
    application.add_error_handler(handle_error)
