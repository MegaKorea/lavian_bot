"""What the gateways on the LiteLLM SDK share: loading it, time limits, one retry, safe errors."""

import asyncio
import os
import time
from collections.abc import Awaitable, Callable
from typing import Any, Final

# LiteLLM reads these while it is imported, so they must be set first. By default it copies
# the .env file, secrets included, into os.environ and downloads its model price and header
# lists from GitHub. A value already in the environment wins.
os.environ.setdefault("LITELLM_MODE", "PRODUCTION")
os.environ.setdefault("LITELLM_OFFLINE_MODE", "true")

# Exported: a module that imports LiteLLM itself could load it before the lines above.
import litellm as litellm
import structlog
from litellm.exceptions import Timeout as LiteLLMTimeout
from pydantic import SecretStr

from lavian.llm.gateway import LLMErrorKind, LLMUnavailable

RETRY_DELAY_SECONDS: Final = 1.0
TRANSIENT_KINDS: Final = frozenset[LLMErrorKind]({"timeout", "rate_limited", "provider_error"})

log = structlog.get_logger()


class LiteLLMClient:
    """Calls one provider with one overall deadline and at most one retry."""

    def __init__(self, api_key: SecretStr | None, api_base: str | None) -> None:
        self._api_key = api_key
        self._api_base = api_base
        litellm.turn_off_message_logging = True
        litellm.suppress_debug_info = True
        # For embeddings, LiteLLM takes max_retries=0 as not given and uses this instead.
        litellm.DEFAULT_MAX_RETRIES = 0  # type: ignore[attr-defined]

    async def call[T](
        self,
        function: Callable[..., Awaitable[Any]],
        request: dict[str, Any],
        parse: Callable[[Any], T],
        *,
        purpose: str,
        timeout_seconds: float,
    ) -> tuple[T, int]:
        """Return the parsed response and the latency in milliseconds.

        `function` is one of LiteLLM's, such as `litellm.acompletion`. Any failure or timeout,
        also an exception of `parse`, is logged by its type and raised as `LLMUnavailable`.
        """
        started = time.perf_counter()
        result: T | None = None
        kind: LLMErrorKind = "provider_error"
        error_type: str | None = None
        try:
            response = await asyncio.wait_for(
                self._send_with_retry(function, request, timeout_seconds), timeout_seconds
            )
            result = parse(response)
        except Exception as exc:  # cancellation is a BaseException and passes through
            kind = _classify(exc)
            error_type = type(exc).__name__

        latency_ms = round((time.perf_counter() - started) * 1000)
        # Raised outside the except block so the provider's error, which may quote the
        # request, is not reachable through __context__.
        if result is None:
            log.warning(
                "llm.call",
                purpose=purpose,
                model=request["model"],
                latency_ms=latency_ms,
                error_type=error_type,
            )
            raise LLMUnavailable(kind)
        return result, latency_ms

    async def _send_with_retry(
        self,
        function: Callable[..., Awaitable[Any]],
        request: dict[str, Any],
        timeout_seconds: float,
    ) -> Any:
        """Send the request, and once more after a transient error if there is time left."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_seconds
        try:
            return await self._send(function, request, deadline - loop.time())
        except Exception as exc:
            time_left = deadline - loop.time()
            delay = _retry_delay(exc)
            if _classify(exc) not in TRANSIENT_KINDS or time_left <= delay:
                raise
        await asyncio.sleep(delay)
        return await self._send(function, request, deadline - loop.time())

    async def _send(
        self,
        function: Callable[..., Awaitable[Any]],
        request: dict[str, Any],
        timeout_seconds: float,
    ) -> Any:
        return await function(
            **request,
            api_key=self._api_key.get_secret_value() if self._api_key else None,
            api_base=self._api_base,
            timeout=timeout_seconds,
            # LiteLLM's num_retries=1 also repeats auth and bad-request errors, and adds a
            # retry inside the provider SDK. Both must be 0 for one HTTP request per call.
            num_retries=0,
            max_retries=0,
        )


def _retry_delay(error: Exception) -> float:
    """Do not spend a second request when the quota resets after the deadline."""
    headers = getattr(getattr(error, "response", None), "headers", None)
    if headers and getattr(error, "status_code", None) == 429:
        seconds = headers.get("retry-after", "").strip()
        if seconds.isascii() and seconds.isdecimal():
            return max(RETRY_DELAY_SECONDS, float(seconds))
    return RETRY_DELAY_SECONDS


def _classify(error: Exception) -> LLMErrorKind:
    if isinstance(error, TimeoutError | LiteLLMTimeout):
        return "timeout"
    # LiteLLM sets the HTTP status on every provider error, also on those it raises itself.
    status = getattr(error, "status_code", None)
    if not isinstance(status, int):
        return "provider_error"
    if status == 429:
        return "rate_limited"
    if status in (401, 403):
        return "auth"
    if 400 <= status < 500:
        return "bad_request"
    return "provider_error"
