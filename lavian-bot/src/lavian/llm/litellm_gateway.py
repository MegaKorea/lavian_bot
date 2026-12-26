"""`LLMGateway` calling the configured provider through the LiteLLM SDK."""

from typing import Any

import structlog

from lavian.core.config import Settings
from lavian.llm.litellm_client import LiteLLMClient, litellm
from lavian.llm.types import ChatMessage, LLMResult, Purpose, ToolCall, ToolSchema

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
        self._client = LiteLLMClient(settings.llm_api_key, settings.llm_api_base)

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

        result, latency_ms = await self._client.call(
            litellm.acompletion,
            request,
            lambda response: _parse_response(response, model),
            purpose=purpose,
            timeout_seconds=self._settings.llm_timeout_seconds,
        )
        log.info(
            "llm.call",
            purpose=purpose,
            model=model,
            latency_ms=latency_ms,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
        )
        return result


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
