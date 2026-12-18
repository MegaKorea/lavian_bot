"""The interface every model call goes through (ADR-004)."""

from typing import Literal, Protocol

from lavian.llm.types import ChatMessage, LLMResult, Purpose, ToolSchema

LLMErrorKind = Literal["timeout", "rate_limited", "provider_error", "auth", "bad_request"]


class LLMUnavailable(Exception):  # noqa: N818 (name fixed by DESIGN-001)
    """The model gave no usable answer.

    Only holds the kind of failure: provider messages can quote the prompt.
    """

    def __init__(self, kind: LLMErrorKind) -> None:
        super().__init__(kind)
        self.kind: LLMErrorKind = kind


class LLMGateway(Protocol):
    """Sends messages to the model configured for a purpose."""

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        purpose: Purpose,
        tools: list[ToolSchema] | None = None,
        json_mode: bool = False,
    ) -> LLMResult:
        """Return the model's answer, or raise `LLMUnavailable` on any failure or timeout."""
        ...
