"""The ``lavian api`` process: receives updates by webhook and reports its health (ADR-002)."""

import argparse
import asyncio
import hmac
import json
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, Final

import structlog
import uvicorn
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.requests import ClientDisconnect
from telegram import Bot, Update

from lavian.bot.app import build_application
from lavian.bot.commands import BotApplication
from lavian.bot.container import Container, build_container
from lavian.bot.runtime import ALLOWED_UPDATES, EXIT_FAILURE, EXIT_INTERRUPTED, EXIT_USAGE
from lavian.core.config import Settings, get_settings

WEBHOOK_PATH: Final = "/telegram/webhook"
SECRET_HEADER: Final = "X-Telegram-Bot-Api-Secret-Token"
MAX_BODY_BYTES: Final = 1024 * 1024
# A probe must answer even when a server accepts the connection and then stays silent.
READINESS_TIMEOUT_SECONDS: Final = 3

type ContainerFactory = Callable[[Settings], Container]

log = structlog.get_logger()


class ApiFailedError(Exception):
    """Startup or shutdown failed. The cause is only logged, as its message may hold the token."""


def run(argv: list[str]) -> int:
    """Serve the webhook until the process is stopped."""
    argparse.ArgumentParser(prog="lavian api").parse_args(argv)
    settings = get_settings()
    try:
        app = create_app(settings)
    except ValueError as exc:
        sys.stderr.write(f"lavian api: {exc}\n")
        return EXIT_USAGE

    try:
        uvicorn.run(
            app,
            host=settings.api_host,
            port=settings.api_port,
            workers=1,
            lifespan="on",
            # Keep the filtered logging set up by the CLI.
            log_config=None,
        )
    except SystemExit:
        # uvicorn exits this way when startup fails or the port is taken, and has logged it.
        return EXIT_FAILURE
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED
    except Exception:
        log.error("api.failed", exc_info=True)
        return EXIT_FAILURE
    # uvicorn returns normally when only the cleanup failed.
    return EXIT_FAILURE if app.state.failed else 0


def create_app(
    settings: Settings, container_factory: ContainerFactory = build_container
) -> FastAPI:
    """Build the HTTP application. Nothing is opened before its lifespan starts."""
    secret = settings.telegram_webhook_secret
    if secret is None or not secret.get_secret_value():
        raise ValueError("TELEGRAM_WEBHOOK_SECRET must be set")
    expected_secret = secret.get_secret_value().encode()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Starlette hands the whole traceback of an escaping error to uvicorn, which logs it.
        # That of PTB's `InvalidToken` contains the token, so only a bare error may escape.
        try:
            async with _running_application(settings, container_factory) as (container, bot_app):
                app.state.container = container
                app.state.bot_app = bot_app
                yield
                return
        except asyncio.CancelledError as exc:
            exc.__cause__ = exc.__context__ = None
            raise
        except Exception:
            app.state.failed = True
            log.error("api.failed", exc_info=True)
        # Raised outside the except block so that the original error is not in __context__.
        raise ApiFailedError("see the api.failed log record")

    # The schema and its pages would only advertise the endpoints.
    app = FastAPI(lifespan=lifespan, openapi_url=None)
    app.state.failed = False

    @app.post(WEBHOOK_PATH)
    async def telegram_webhook(request: Request) -> JSONResponse:
        # Headers are decoded as latin-1; bytes are compared since str must be ASCII.
        given_secret = request.headers.get(SECRET_HEADER, "").encode("latin-1")
        if not hmac.compare_digest(given_secret, expected_secret):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED)
        body = await _read_body(request)
        bot_app: BotApplication = request.app.state.bot_app
        # Processed in the background: a slow answer would make Telegram send the update again.
        await bot_app.update_queue.put(_parse_update(body, bot_app.bot))
        return JSONResponse({})

    @app.get("/healthz")
    async def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok"})

    @app.get("/readyz")
    async def readyz(request: Request) -> JSONResponse:
        container: Container = request.app.state.container
        ready = await asyncio.gather(
            _is_available("postgres", _ping_postgres(container)),
            _is_available("redis", _ping_redis(container)),
        )
        if not all(ready):
            return JSONResponse({"status": "unavailable"}, status.HTTP_503_SERVICE_UNAVAILABLE)
        return JSONResponse({"status": "ok"})

    return app


@asynccontextmanager
async def _running_application(
    settings: Settings, container_factory: ContainerFactory
) -> AsyncIterator[tuple[Container, BotApplication]]:
    """Run the Telegram application; undo whatever was started, also when startup fails."""
    container = container_factory(settings)
    try:
        bot_app = build_application(container)
        bot_app.updater = None  # updates come from the webhook route
        async with bot_app:
            await container.identity.bootstrap_admins(settings.admin_telegram_ids)
            await bot_app.start()
            try:
                await _set_webhook(bot_app, settings)
                yield container, bot_app
            finally:
                # The webhook stays set, so that Telegram keeps updates until the next start.
                await bot_app.stop()
    finally:
        # PTB only calls the `post_shutdown` hook, which also closes this, when it runs the loop.
        await container.close()


async def _set_webhook(bot_app: BotApplication, settings: Settings) -> None:
    secret = settings.telegram_webhook_secret
    if settings.telegram_webhook_url is None or secret is None:
        log.warning("api.webhook_not_set", reason="no_url")
        return
    await bot_app.bot.set_webhook(
        url=settings.telegram_webhook_url,
        secret_token=secret.get_secret_value(),
        allowed_updates=ALLOWED_UPDATES,
        drop_pending_updates=False,
    )


async def _read_body(request: Request) -> bytes:
    """Read the body, giving up as soon as it is known to be too large."""
    try:
        declared_size = int(request.headers.get("content-length", "0"))
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST) from None
    if declared_size > MAX_BODY_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE)

    body = bytearray()
    try:
        async for chunk in request.stream():
            # A chunked request declares no size.
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE)
            body += chunk
    except ClientDisconnect:
        raise HTTPException(status.HTTP_400_BAD_REQUEST) from None
    return bytes(body)


def _parse_update(body: bytes, bot: Bot) -> Update:
    try:
        data: Any = json.loads(body)
        if not isinstance(data, dict):
            raise TypeError("an update is a JSON object")
        return Update.de_json(data, bot)
    except Exception as exc:
        # PTB does not validate: wrong content fails with whatever error it happens to cause.
        log.warning("webhook.invalid_update", error_type=type(exc).__name__)
    raise HTTPException(status.HTTP_400_BAD_REQUEST)


async def _is_available(service: str, ping: Awaitable[None]) -> bool:
    try:
        async with asyncio.timeout(READINESS_TIMEOUT_SECONDS):
            await ping
    except Exception as exc:
        log.warning("api.not_ready", reason=service, error_type=type(exc).__name__)
        return False
    return True


async def _ping_postgres(container: Container) -> None:
    async with container.engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def _ping_redis(container: Container) -> None:
    await container.redis.ping()
