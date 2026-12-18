import argparse
import asyncio
from typing import Any

from redis.asyncio import Redis
from telegram import Update
from telegram.ext import AIORateLimiter, Application

from lavian.bot.app import register_profiles
from lavian.core.config import get_settings
from lavian.db.engine import create_engine, create_session_factory
from lavian.identity.service import IdentityService
from lavian.memory.short_term import SessionStore


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="lavian bot")
    parser.add_argument("--polling", action="store_true", required=True)
    parser.parse_args(argv)
    settings = get_settings()
    engine = create_engine(settings)
    redis = Redis.from_url(settings.redis_url.get_secret_value())
    sessions = SessionStore(redis, settings)
    identity = IdentityService(create_session_factory(engine), redis, sessions.reset)

    async def bootstrap(app: Application[Any, Any, Any, Any, Any, Any]) -> None:
        await identity.bootstrap_admins(settings.admin_telegram_ids)

    async def shutdown(app: Application[Any, Any, Any, Any, Any, Any]) -> None:
        await redis.aclose()
        await engine.dispose()

    app = (
        Application.builder()
        .token(settings.telegram_bot_token.get_secret_value())
        .rate_limiter(AIORateLimiter())
        .post_init(bootstrap)
        .post_shutdown(shutdown)
        .build()
    )
    register_profiles(app, identity)
    asyncio.set_event_loop(asyncio.new_event_loop())
    app.run_polling(allowed_updates=[Update.MESSAGE], stop_signals=None)
    return 0
