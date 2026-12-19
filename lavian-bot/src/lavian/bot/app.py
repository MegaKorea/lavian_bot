"""Build the Telegram application without opening any network connections."""

import pkgutil
from importlib import import_module
from typing import Any

import structlog
from telegram import Update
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


class UpdateContext(CallbackContext[ExtBot[Any], dict[str, Any], dict[str, Any], dict[str, Any]]):
    """Keep authorization and language local to this update, even for overlapping requests."""

    @property
    def user_data(self) -> dict[str, Any]:
        if not hasattr(self, "_update_data"):
            self._update_data: dict[str, Any] = {}
        return self._update_data

    @user_data.setter
    def user_data(self, value: object) -> None:
        raise AttributeError("update data cannot be replaced")


async def handle_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    structlog.get_logger().error("bot.update_failed", error_type=type(context.error).__name__)
    raise ApplicationHandlerStop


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
    app.add_error_handler(handle_error)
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
