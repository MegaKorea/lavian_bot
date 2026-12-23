"""Build the Telegram application without opening any network connections."""

import pkgutil
from contextvars import ContextVar
from importlib import import_module
from typing import Any

import structlog
from telegram import Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import (
    AIORateLimiter,
    Application,
    ApplicationHandlerStop,
    CallbackContext,
    ContextTypes,
    ExtBot,
    TypeHandler,
)

from lavian.bot import handlers
from lavian.bot.commands import BotApplication
from lavian.bot.container import Container
from lavian.bot.gates import Gates
from lavian.bot.messages import MSG_AI_BUSY, reply_fixed
from lavian.core.guards import ApologyLimiter
from lavian.i18n.resolve import resolve_display_language

log = structlog.get_logger()

# The update being processed by this asyncio task, and its data.
_current_update: ContextVar[tuple[object, dict[str, Any]] | None] = ContextVar(
    "current_update", default=None
)


class UpdateContext(CallbackContext[ExtBot[Any], dict[str, Any], dict[str, Any], dict[str, Any]]):
    """Keep authorization and language local to this update, even for overlapping requests."""

    @classmethod
    def from_update(
        cls, update: object, application: Application[Any, Any, Any, Any, Any, Any]
    ) -> "UpdateContext":
        context = super().from_update(update, application)
        # PTB builds a second context for the error handler, which needs the same data.
        current = _current_update.get()
        if current is None or current[0] is not update:
            current = (update, {})
            _current_update.set(current)
        context._update_data = current[1]
        return context

    @property
    def user_data(self) -> dict[str, Any]:
        if not hasattr(self, "_update_data"):
            self._update_data: dict[str, Any] = {}
        return self._update_data

    @user_data.setter
    def user_data(self, value: object) -> None:
        raise AttributeError("update data cannot be replaced")


class ErrorHandler:
    """Ends an update whose handler or gate has failed."""

    def __init__(self, limiter: ApologyLimiter) -> None:
        self._limiter = limiter

    async def __call__(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        """Log the error without its message, apologize, and let no other handler run."""
        user = update.effective_user if isinstance(update, Update) else None
        data = context.user_data or {}
        principal = data.get("principal")
        log.error(
            "handler.error",
            error_type=type(context.error).__name__,
            telegram_user_id=user.id if user else None,
            employee_id=principal.employee_id if principal else None,
        )
        # When Telegram itself failed, another message would most likely fail as well.
        if isinstance(update, Update) and not isinstance(context.error, TelegramError):
            try:
                await self._apologize(update, context)
            except Exception as exc:
                # Whatever happens here, a failed gate must not let the update through.
                log.warning("handler.error_reply_failed", error_type=type(exc).__name__)
        raise ApplicationHandlerStop

    async def _apologize(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        chat, user, data = update.effective_chat, update.effective_user, context.user_data
        if not chat or chat.type != ChatType.PRIVATE or not user or data is None:
            return
        if not self._limiter.allow(user.id):
            return
        if "lang" not in data:
            # The gates failed before they knew the profile.
            data["lang"], _ = resolve_display_language(None, user.language_code, None)
        await reply_fixed(update, context, MSG_AI_BUSY)


def build_application(container: Container, *, bot: ExtBot[Any] | None = None) -> BotApplication:
    builder = Application.builder().context_types(ContextTypes(context=UpdateContext))
    if bot is None:
        bot = ExtBot(
            token=container.settings.telegram_bot_token.get_secret_value(),
            rate_limiter=AIORateLimiter(),
        )

    async def bootstrap(app: BotApplication) -> None:
        await container.identity.bootstrap_admins(container.settings.admin_telegram_ids)

    async def shutdown(app: BotApplication) -> None:
        await container.close()

    app: BotApplication = (
        builder.bot(bot).concurrent_updates(64).post_init(bootstrap).post_shutdown(shutdown).build()
    )
    app.add_error_handler(ErrorHandler(ApologyLimiter(container.settings)))
    app.add_handler(TypeHandler(Update, Gates(container)), group=-1)
    modules = [
        import_module(info.name)
        for info in pkgutil.iter_modules(handlers.__path__, handlers.__name__ + ".")
        if not info.name.split(".")[-1].startswith("_")
    ]
    for module in sorted(modules, key=lambda m: (getattr(m, "ORDER", 0), m.__name__)):
        register = getattr(module, "register", None)
        if callable(register):
            register(app, container)
    return app
