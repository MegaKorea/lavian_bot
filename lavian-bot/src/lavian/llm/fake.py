"""Scripted `LLMGateway` for tests: no network, deterministic, records what it was sent."""

import asyncio
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from lavian.llm.gateway import LLMUnavailable
from lavian.llm.types import ChatMessage, LLMResult, Purpose, ToolSchema


@dataclass(frozen=True, slots=True)
class LLMCall:
    """The arguments of one `complete()` call."""

    messages: tuple[ChatMessage, ...]
    purpose: Purpose
    tools: tuple[ToolSchema, ...]
    json_mode: bool


FakeReply = str | LLMResult | LLMUnavailable


class FakeLLMGateway:
    """Answers with the replies queued for the purpose, then with ``handler``.

    Replies are queued per purpose because a chat turn and its memory extraction may
    interleave. ``calls`` also holds calls that failed or were cancelled.
    """

    def __init__(self, handler: Callable[[LLMCall], FakeReply] | None = None) -> None:
        self.calls: list[LLMCall] = []
        self._handler = handler
        self._queues: dict[Purpose, deque[tuple[FakeReply, float]]] = {
            "chat": deque(),
            "memory": deque(),
        }

    def add(self, reply: FakeReply, *, purpose: Purpose = "chat", delay: float = 0) -> None:
        """Queue a reply, given after ``delay`` seconds; an `LLMUnavailable` is raised."""
        self._queues[purpose].append((reply, delay))

    async def complete(
        self,
        messages: list[ChatMessage],
        *,
        purpose: Purpose,
        tools: list[ToolSchema] | None = None,
        json_mode: bool = False,
    ) -> LLMResult:
        call = LLMCall(tuple(messages), purpose, tuple(tools or ()), json_mode)
        self.calls.append(call)
        delay = 0.0
        if self._queues[purpose]:
            reply, delay = self._queues[purpose].popleft()
        elif self._handler is not None:
            reply = self._handler(call)
        else:
            raise AssertionError(f"FakeLLMGateway has no reply left for purpose {purpose!r}")
        if delay:
            await asyncio.sleep(delay)
        if isinstance(reply, LLMUnavailable):
            raise reply
        if isinstance(reply, str):
            return LLMResult(text=reply, model=f"fake/{purpose}")
        return reply
