import argparse
import asyncio

from telegram import Update

from lavian.bot.app import build_application
from lavian.bot.container import build_container
from lavian.core.config import get_settings


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="lavian bot")
    parser.add_argument("--polling", action="store_true", required=True)
    parser.parse_args(argv)
    app = build_application(build_container(get_settings()))
    asyncio.set_event_loop(asyncio.new_event_loop())
    app.run_polling(allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY], stop_signals=None)
    return 0
