"""The ``lavian bot`` process: receives updates by long polling, for development (ADR-002)."""

import argparse
import asyncio
import sys
from typing import Final

import structlog
from telegram import Update

from lavian.bot.app import build_application
from lavian.bot.container import build_container
from lavian.core.config import Settings, get_settings

EXIT_FAILURE: Final = 1
EXIT_USAGE: Final = 2
EXIT_INTERRUPTED: Final = 130
ALLOWED_UPDATES: Final = (Update.MESSAGE, Update.CALLBACK_QUERY)

log = structlog.get_logger()


def run(argv: list[str]) -> int:
    """Poll Telegram until the process is stopped."""
    parser = argparse.ArgumentParser(prog="lavian bot")
    parser.add_argument("--polling", action="store_true", help="receive updates by long polling")
    if not parser.parse_args(argv).polling:
        sys.stderr.write("lavian bot: pass --polling, or use `lavian api` for the webhook\n")
        return EXIT_USAGE

    try:
        return _serve(get_settings())
    except KeyboardInterrupt:
        # PTB handles Ctrl+C while polling, so this one came during startup or cleanup. Its
        # traceback would include the error being handled, perhaps one with the token.
        return EXIT_INTERRUPTED


def _serve(settings: Settings) -> int:
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        _poll(settings, loop)
    except Exception:
        # Never let this reach the interpreter, which prints the message: that of PTB's
        # `InvalidToken` contains the token. The log keeps only the type and the frames.
        log.error("bot.failed", exc_info=True)
        return EXIT_FAILURE
    finally:
        asyncio.set_event_loop(None)
        loop.close()
    return 0


def _poll(settings: Settings, loop: asyncio.AbstractEventLoop) -> None:
    container = build_container(settings)
    try:
        application = build_application(container)
        # Closed below instead, as PTB skips this hook if building or stopping fails.
        application.post_shutdown = None
        # Runs `post_init`, which bootstraps the admins, and then deletes the webhook before the
        # first `getUpdates`. Updates that arrived in the meantime are kept.
        application.run_polling(allowed_updates=ALLOWED_UPDATES, close_loop=False)
    finally:
        loop.run_until_complete(container.close())
