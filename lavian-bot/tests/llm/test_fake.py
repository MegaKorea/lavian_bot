import asyncio
from unittest.mock import patch

import pytest

from lavian.llm.fake import FakeLLMGateway, LLMCall
from lavian.llm.gateway import LLMGateway, LLMUnavailable
from lavian.llm.types import ChatMessage, LLMResult, ToolCall

HELLO = [ChatMessage("user", "hello")]


async def test_replies_in_order_per_purpose() -> None:
    fake = FakeLLMGateway()
    tool_request = LLMResult("", tool_calls=(ToolCall("1", "weather", "{}"),))
    fake.add(tool_request)
    fake.add("done")
    fake.add('{"ops": []}', purpose="memory")

    assert (await fake.complete(HELLO, purpose="memory")).text == '{"ops": []}'
    assert await fake.complete(HELLO, purpose="chat") == tool_request
    assert (await fake.complete(HELLO, purpose="chat")).text == "done"


async def test_handler_answers_when_queue_is_empty() -> None:
    def echo(call: LLMCall) -> str:
        return call.messages[-1].content.upper()

    fake = FakeLLMGateway(echo)
    fake.add("scripted")

    assert (await fake.complete(HELLO, purpose="chat")).text == "scripted"
    assert (await fake.complete(HELLO, purpose="chat")).text == "HELLO"


async def test_records_a_copy_of_the_arguments() -> None:
    fake = FakeLLMGateway(lambda _: "ok")
    messages = list(HELLO)

    await fake.complete(messages, purpose="memory", json_mode=True)
    messages.append(ChatMessage("user", "later"))

    assert fake.calls == [LLMCall(tuple(HELLO), "memory", (), True)]


async def test_ac17_raises_scripted_error_after_delay() -> None:
    fake = FakeLLMGateway()
    fake.add(LLMUnavailable("rate_limited"), delay=0.05)
    with (
        patch("lavian.llm.fake.asyncio.sleep") as sleep,
        pytest.raises(LLMUnavailable) as caught,
    ):
        await fake.complete(HELLO, purpose="chat")

    sleep.assert_awaited_once_with(0.05)
    assert caught.value.kind == "rate_limited"


async def test_delayed_reply_can_be_cancelled() -> None:
    fake = FakeLLMGateway()
    fake.add("late", delay=5)

    with pytest.raises(TimeoutError):
        await asyncio.wait_for(fake.complete(HELLO, purpose="chat"), 0.05)

    assert len(fake.calls) == 1


async def test_fails_clearly_without_a_reply() -> None:
    gateway: LLMGateway = FakeLLMGateway()

    with pytest.raises(AssertionError, match="no reply left for purpose 'chat'"):
        await gateway.complete(HELLO, purpose="chat")
