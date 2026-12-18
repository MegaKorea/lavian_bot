"""Provider-independent messages, tools and results exchanged with an `LLMGateway`."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

Purpose = Literal["chat", "memory"]
ChatRole = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True, slots=True)
class ToolCall:
    """A tool invocation requested by the model."""

    id: str
    name: str
    arguments: str  # JSON text written by the model: validate it before use


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """One message of the prompt."""

    role: ChatRole
    content: str
    tool_calls: tuple[ToolCall, ...] = ()  # role "assistant" only
    tool_call_id: str | None = None  # role "tool" only: the call this message answers


@dataclass(frozen=True, slots=True)
class ToolSchema:
    """A tool offered to the model."""

    name: str
    description: str
    parameters: Mapping[str, object]  # JSON Schema of the arguments


@dataclass(frozen=True, slots=True)
class LLMResult:
    """A completed model call."""

    text: str  # empty when the model only requested tools
    tool_calls: tuple[ToolCall, ...] = ()
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
