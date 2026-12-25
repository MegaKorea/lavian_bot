"""`LLMGateway` calling the configured provider through the LiteLLM SDK."""

import asyncio
import os
import time
from typing import Any, Final

# LiteLLM reads these while it is imported, so they must be set first. By default it copies
# the .env file, secrets included, into os.environ and downloads its model price and header
# lists from GitHub. A value already in the environment wins.
os.environ.setdefault("LITELLM_MODE", "PRODUCTION")
os.environ.setdefault("LITELLM_OFFLINE_MODE", "true")

import litellm
import structlog
from litellm.exceptions import Timeout as LiteLLMTimeout

from lavian.core.config import Settings
from lavian.llm.gateway import LLMErrorKind, LLMUnavailable
from lavian.llm.types import ChatMessage, LLMResult, Purpose, ToolCall, ToolSchema

RETRY_DELAY_SECONDS: Final = 1.0
TRANSIENT_KINDS: Final = frozenset[LLMErrorKind]({"timeout", "rate_limited", "provider_error"})

log = structlog.get_logger()


class EmptyCompletionError(Exception):
    """The provider answered without text or tool calls."""


class LiteLLMGateway:
    """Calls the model with one overall deadline and at most one retry."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._models: dict[Purpose, str] = {
            "chat": settings.llm_model,
            "memory": settings.llm_memory_model,
        }
        self._temperatures: dict[Purpose, float | None] = {
            "chat": settings.llm_temperature,
            "memory": settings.llm_memory_temperature,
        }
        litellm.turn_off_message_logging = True
        litellm.suppress_debug_info = True

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        purpose: Purpose,
        tools: list[ToolSchema] | None = None,
        json_mode: bool = False,
    ) -> LLMResult:
        model = self._models[purpose]
        request: dict[str, Any] = {
            "model": model,
            "messages": [_message_param(message) for message in messages],
            "max_tokens": self._settings.llm_max_output_tokens,
        }
        temperature = self._temperatures[purpose]
        if temperature is not None:
            request["temperature"] = temperature
        if tools:
            request["tools"] = [_tool_param(tool) for tool in tools]
        if json_mode:
            request["response_format"] = {"type": "json_object"}
        if self._settings.llm_disable_thinking:
            request["extra_body"] = {"thinking": {"type": "disabled"}}

        started = time.perf_counter()
        result: LLMResult | None = None
        kind: LLMErrorKind = "provider_error"
        error_type: str | None = None
        try:
            response = await asyncio.wait_for(
                self._send_with_retry(request), self._settings.llm_timeout_seconds
            )
            result = _parse_response(response, model)
        except Exception as exc:  # cancellation is a BaseException and passes through
            kind = _classify(exc)
            error_type = type(exc).__name__

        latency_ms = round((time.perf_counter() - started) * 1000)
        # Raised outside the except block so the provider's error, which may quote the
        # prompt, is not reachable through __context__.
        if result is None:
            log.warning(
                "llm.call",
                purpose=purpose,
                model=model,
                latency_ms=latency_ms,
                error_type=error_type,
            )
            raise LLMUnavailable(kind)
        log.info(
            "llm.call",
            purpose=purpose,
            model=model,
            latency_ms=latency_ms,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
        )
        return result

    async def _send_with_retry(self, request: dict[str, Any]) -> object:
        """Send the request, and once more after a transient error if there is time left."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._settings.llm_timeout_seconds
        try:
            return await self._send(request, deadline - loop.time())
        except Exception as exc:
            time_left = deadline - loop.time()
            delay = _retry_delay(exc)
            if _classify(exc) not in TRANSIENT_KINDS or time_left <= delay:
                raise
        await asyncio.sleep(delay)
        return await self._send(request, deadline - loop.time())

    async def _send(self, request: dict[str, Any], timeout_seconds: float) -> object:
        api_key = self._settings.llm_api_key
        response: object = await litellm.acompletion(
            **request,
            api_key=api_key.get_secret_value() if api_key else None,
            api_base=self._settings.llm_api_base,
            timeout=timeout_seconds,
            # LiteLLM's num_retries=1 also repeats auth and bad-request errors, and adds a
            # retry inside the provider SDK. Both must be 0 for one HTTP request per call.
            num_retries=0,
            max_retries=0,
        )
        return response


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


def _message_param(message: ChatMessage) -> dict[str, Any]:
    param: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        param["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in message.tool_calls
        ]
    if message.tool_call_id is not None:
        param["tool_call_id"] = message.tool_call_id
    return param


def _tool_param(tool: ToolSchema) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": dict(tool.parameters),
        },
    }


def _parse_response(response: Any, model: str) -> LLMResult:
    if not response.choices:
        raise EmptyCompletionError
    message = response.choices[0].message
    text = message.content or ""
    tool_calls = tuple(
        ToolCall(id=call.id, name=call.function.name or "", arguments=call.function.arguments)
        for call in message.tool_calls or ()
    )
    if not text.strip() and not tool_calls:
        raise EmptyCompletionError
    usage = getattr(response, "usage", None)
    return LLMResult(
        text=text,
        tool_calls=tool_calls,
        model=model,
        prompt_tokens=getattr(usage, "prompt_tokens", None) or 0,
        completion_tokens=getattr(usage, "completion_tokens", None) or 0,
    )
