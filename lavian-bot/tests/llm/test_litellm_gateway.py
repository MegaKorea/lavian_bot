import asyncio
import json
import pickle
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from typing import Any

import httpx
import litellm
import pytest
import respx
from litellm.types.utils import ModelResponse

from lavian.core.config import Settings
from lavian.llm import litellm_gateway
from lavian.llm.gateway import LLMErrorKind, LLMUnavailable
from lavian.llm.litellm_gateway import LiteLLMGateway
from lavian.llm.types import ChatMessage, ToolCall, ToolSchema
from tests.conftest import FAKE_ENV, LogCapture

MARK = "noi-dung-bi-mat-42"
API_KEY = FAKE_ENV["LLM_API_KEY"]
MESSAGES = [ChatMessage("system", "Be brief."), ChatMessage("user", f"hello {MARK}")]


def response(content: str | None = "hi there", **message: Any) -> ModelResponse:
    return ModelResponse(
        choices=[{"index": 0, "message": {"role": "assistant", "content": content, **message}}],
        usage={"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15},
    )


def provider_error(cls: type[Exception], **extra: Any) -> Exception:
    """A LiteLLM exception whose message quotes the prompt and the key."""
    return cls(message=f"{MARK} {API_KEY}", model="m", llm_provider="p", **extra)  # type: ignore[call-arg]


class FakeCompletion:
    """Stands in for `litellm.acompletion`; plays its outcomes, repeating the last one."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.outcomes: list[ModelResponse | Exception | Callable[[], Awaitable[Any]]] = [response()]

    async def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0) if len(self.outcomes) > 1 else self.outcomes[0]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome if isinstance(outcome, ModelResponse) else await outcome()


@pytest.fixture(autouse=True)
def _restore_litellm_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(litellm, "turn_off_message_logging", False)
    monkeypatch.setattr(litellm, "suppress_debug_info", False)


@pytest.fixture(autouse=True)
def _fast_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(litellm_gateway, "RETRY_DELAY_SECONDS", 0.01)


@pytest.fixture
def completion(monkeypatch: pytest.MonkeyPatch) -> FakeCompletion:
    fake = FakeCompletion()
    monkeypatch.setattr(litellm, "acompletion", fake)
    return fake


@pytest.fixture
def gateway(settings: Settings) -> LiteLLMGateway:
    return LiteLLMGateway(settings)


def gateway_with_timeout(settings: Settings, seconds: float) -> LiteLLMGateway:
    # model_copy skips validation, so a test can use a fraction of a second.
    return LiteLLMGateway(settings.model_copy(update={"llm_timeout_seconds": seconds}))


async def test_selects_model_by_purpose(
    gateway: LiteLLMGateway, completion: FakeCompletion
) -> None:
    chat = await gateway.complete(MESSAGES, purpose="chat")
    memory = await gateway.complete(MESSAGES, purpose="memory")

    assert [call["model"] for call in completion.calls] == ["fake/chat", "fake/memory"]
    assert (chat.model, memory.model) == ("fake/chat", "fake/memory")


@pytest.mark.parametrize(("chat", "memory"), [(0.7, 0.0), (0.0, 1.5), (None, 0.2), (0.2, None)])
async def test_temperature_by_purpose(
    settings: Settings, completion: FakeCompletion, chat: float | None, memory: float | None
) -> None:
    gateway = LiteLLMGateway(
        settings.model_copy(update={"llm_temperature": chat, "llm_memory_temperature": memory})
    )

    await gateway.complete(MESSAGES, purpose="chat")
    await gateway.complete(MESSAGES, purpose="memory")

    sent = [{k: v for k, v in call.items() if k == "temperature"} for call in completion.calls]
    assert sent == [{} if value is None else {"temperature": value} for value in (chat, memory)]


def test_ac18_litellm_message_logging_is_turned_off(settings: Settings) -> None:
    assert (litellm.turn_off_message_logging, litellm.suppress_debug_info) == (False, False)

    LiteLLMGateway(settings)

    assert litellm.turn_off_message_logging is True
    assert litellm.suppress_debug_info is True


async def test_sends_messages_limits_and_credentials(
    settings: Settings, completion: FakeCompletion
) -> None:
    gateway = LiteLLMGateway(
        settings.model_copy(
            update={"llm_api_base": "https://llm.test/v1", "llm_max_output_tokens": 77}
        )
    )

    result = await gateway.complete(MESSAGES, purpose="chat")

    (call,) = completion.calls
    assert call["messages"] == [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": f"hello {MARK}"},
    ]
    assert call["max_tokens"] == 77
    assert call["api_base"] == "https://llm.test/v1"
    assert call["api_key"] == API_KEY
    # Time left is a difference of two floats, which may round up when no time has passed.
    assert 0 < call["timeout"] <= settings.llm_timeout_seconds + 1e-6
    assert not {"tools", "response_format", "temperature"} & call.keys()
    assert (result.text, result.tool_calls) == ("hi there", ())
    assert (result.prompt_tokens, result.completion_tokens) == (12, 3)


async def test_missing_key_is_left_to_litellm(
    settings: Settings, completion: FakeCompletion
) -> None:
    gateway = LiteLLMGateway(settings.model_copy(update={"llm_api_key": None}))

    await gateway.complete(MESSAGES, purpose="chat")

    assert completion.calls[0]["api_key"] is None


async def test_json_mode_sets_response_format(
    gateway: LiteLLMGateway, completion: FakeCompletion
) -> None:
    await gateway.complete(MESSAGES, purpose="memory", json_mode=True)

    assert completion.calls[0]["response_format"] == {"type": "json_object"}


async def test_tool_call_round_trip(gateway: LiteLLMGateway, completion: FakeCompletion) -> None:
    schema = {"type": "object", "properties": {"city": {"type": "string"}}}
    raw_call = {
        "id": "call-1",
        "type": "function",
        "function": {"name": "weather", "arguments": '{"city": "Huế"}'},
    }
    completion.outcomes = [response(None, tool_calls=[raw_call]), response()]

    first = await gateway.complete(
        MESSAGES, purpose="chat", tools=[ToolSchema("weather", "Get the weather", schema)]
    )
    await gateway.complete(
        [
            *MESSAGES,
            ChatMessage("assistant", first.text, tool_calls=first.tool_calls),
            ChatMessage("tool", "sunny", tool_call_id="call-1"),
        ],
        purpose="chat",
    )

    assert first.text == ""
    assert first.tool_calls == (ToolCall("call-1", "weather", '{"city": "Huế"}'),)
    assert completion.calls[0]["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "weather",
                "description": "Get the weather",
                "parameters": schema,
            },
        }
    ]
    assert completion.calls[1]["messages"][2:] == [
        {"role": "assistant", "content": "", "tool_calls": [raw_call]},
        {"role": "tool", "content": "sunny", "tool_call_id": "call-1"},
    ]


async def test_ac17_timeout_raises_llm_unavailable(
    settings: Settings, completion: FakeCompletion, log_capture: LogCapture
) -> None:
    completion.outcomes = [lambda: asyncio.sleep(5)]
    started = time.perf_counter()

    with pytest.raises(LLMUnavailable) as caught:
        await gateway_with_timeout(settings, 0.1).complete(MESSAGES, purpose="chat")

    assert caught.value.kind == "timeout"
    assert time.perf_counter() - started < 1
    assert len(completion.calls) == 1
    assert log_capture.records[-1]["error_type"] == "TimeoutError"


async def test_ac17_timeout_covers_the_retry(
    settings: Settings, completion: FakeCompletion
) -> None:
    async def fail_slowly() -> None:
        await asyncio.sleep(0.2)
        raise provider_error(litellm.ServiceUnavailableError)

    completion.outcomes = [fail_slowly, lambda: asyncio.sleep(5)]
    started = time.perf_counter()

    with pytest.raises(LLMUnavailable) as caught:
        await gateway_with_timeout(settings, 0.4).complete(MESSAGES, purpose="chat")

    assert caught.value.kind == "timeout"
    assert time.perf_counter() - started < 0.6
    first, second = completion.calls
    assert first["timeout"] == pytest.approx(0.4, abs=0.05)
    assert second["timeout"] < 0.25


async def test_ac17_no_retry_without_time_left(
    settings: Settings, completion: FakeCompletion, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(litellm_gateway, "RETRY_DELAY_SECONDS", 1)
    completion.outcomes = [provider_error(litellm.RateLimitError)]
    started = time.perf_counter()

    with pytest.raises(LLMUnavailable) as caught:
        await gateway_with_timeout(settings, 0.5).complete(MESSAGES, purpose="chat")

    assert caught.value.kind == "rate_limited"
    assert time.perf_counter() - started < 0.4
    assert len(completion.calls) == 1


@pytest.mark.parametrize(
    ("error", "kind", "attempts"),
    [
        (provider_error(litellm.Timeout), "timeout", 2),
        (provider_error(litellm.RateLimitError), "rate_limited", 2),
        (provider_error(litellm.InternalServerError), "provider_error", 2),
        (provider_error(litellm.ServiceUnavailableError), "provider_error", 2),
        (provider_error(litellm.APIConnectionError), "provider_error", 2),
        (provider_error(litellm.AuthenticationError), "auth", 1),
        (
            provider_error(
                litellm.PermissionDeniedError,
                response=httpx.Response(403, request=httpx.Request("POST", "https://llm.test")),
            ),
            "auth",
            1,
        ),
        (provider_error(litellm.BadRequestError), "bad_request", 1),
        (provider_error(litellm.ContextWindowExceededError), "bad_request", 1),
        (provider_error(litellm.ContentPolicyViolationError), "bad_request", 1),
        (provider_error(litellm.NotFoundError), "bad_request", 1),
        (provider_error(litellm.APIError, status_code=413), "bad_request", 1),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, Exception) else None,
)
async def test_ac17_provider_error_mapped(
    gateway: LiteLLMGateway,
    completion: FakeCompletion,
    error: Exception,
    kind: LLMErrorKind,
    attempts: int,
) -> None:
    completion.outcomes = [error]

    with pytest.raises(LLMUnavailable) as caught:
        await gateway.complete(MESSAGES, purpose="chat")

    assert caught.value.kind == kind
    assert len(completion.calls) == attempts


async def test_ac17_second_attempt_can_succeed(
    gateway: LiteLLMGateway, completion: FakeCompletion
) -> None:
    completion.outcomes = [provider_error(litellm.RateLimitError), response("ok")]

    result = await gateway.complete(MESSAGES, purpose="chat")

    assert result.text == "ok"


@pytest.mark.parametrize("empty", [response(None), response(" \n"), ModelResponse(choices=[])])
async def test_ac17_empty_answer_is_unavailable(
    gateway: LiteLLMGateway, completion: FakeCompletion, empty: ModelResponse
) -> None:
    completion.outcomes = [empty]

    with pytest.raises(LLMUnavailable) as caught:
        await gateway.complete(MESSAGES, purpose="chat")

    assert caught.value.kind == "provider_error"


async def test_cancellation_propagates(gateway: LiteLLMGateway, completion: FakeCompletion) -> None:
    started = asyncio.Event()

    async def wait_for_cancellation() -> None:
        started.set()
        await asyncio.Event().wait()

    completion.outcomes = [wait_for_cancellation]
    task = asyncio.create_task(gateway.complete(MESSAGES, purpose="chat"))
    await asyncio.wait_for(started.wait(), timeout=5)

    task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(completion.calls) == 1


async def test_ac18_error_holds_no_provider_text(
    gateway: LiteLLMGateway, completion: FakeCompletion
) -> None:
    completion.outcomes = [provider_error(litellm.RateLimitError)]

    with pytest.raises(LLMUnavailable) as caught:
        await gateway.complete(MESSAGES, purpose="chat")

    error = caught.value
    assert (str(error), error.args) == ("rate_limited", ("rate_limited",))
    assert error.__cause__ is None
    assert error.__context__ is None
    # Celery may serialize it.
    assert pickle.loads(pickle.dumps(error)).kind == "rate_limited"


async def test_ac18_llm_log_has_no_message_content(
    gateway: LiteLLMGateway, completion: FakeCompletion, log_capture: LogCapture
) -> None:
    completion.outcomes = [response(f"answer {MARK}"), provider_error(litellm.BadRequestError)]

    await gateway.complete(MESSAGES, purpose="chat")
    with pytest.raises(LLMUnavailable):
        await gateway.complete(MESSAGES, purpose="memory")

    succeeded, failed = log_capture.records
    assert succeeded["event"] == failed["event"] == "llm.call"
    assert succeeded["level"] == "info"
    assert (succeeded["purpose"], succeeded["model"]) == ("chat", "fake/chat")
    assert (succeeded["prompt_tokens"], succeeded["completion_tokens"]) == (12, 3)
    assert succeeded["latency_ms"] >= 0
    assert failed["level"] == "warning"
    assert (failed["purpose"], failed["model"]) == ("memory", "fake/memory")
    assert failed["error_type"] == "BadRequestError"
    assert "dropped_fields" not in succeeded | failed
    assert MARK not in log_capture.text
    assert API_KEY not in log_capture.text


def test_key_is_not_in_repr(gateway: LiteLLMGateway) -> None:
    assert API_KEY not in repr(gateway)
    assert API_KEY not in repr(vars(gateway))


class TestThroughLiteLLM:
    """The real LiteLLM code with only HTTP faked: its retry behaviour is easy to get wrong."""

    @pytest.fixture
    def endpoint(self, monkeypatch: pytest.MonkeyPatch) -> Iterator[respx.Route]:
        # respx only intercepts httpx's own transport.
        monkeypatch.setattr(litellm, "disable_aiohttp_transport", True)
        monkeypatch.setattr(litellm, "num_retries", None)
        with respx.mock() as router:
            yield router.post("https://llm.test/v1/chat/completions")

    @pytest.fixture
    def real_gateway(self, settings: Settings) -> LiteLLMGateway:
        return LiteLLMGateway(
            settings.model_copy(
                update={"llm_model": "openai/test-model", "llm_api_base": "https://llm.test/v1"}
            )
        )

    async def test_success(
        self, endpoint: respx.Route, real_gateway: LiteLLMGateway, log_capture: LogCapture
    ) -> None:
        endpoint.respond(json=response(f"answer {MARK}").model_dump())

        result = await real_gateway.complete(MESSAGES, purpose="chat", json_mode=True)

        assert result.text == f"answer {MARK}"
        assert (result.prompt_tokens, result.completion_tokens) == (12, 3)
        request = endpoint.calls.last.request
        assert request.headers["authorization"] == f"Bearer {API_KEY}"
        assert json.loads(request.content)["response_format"] == {"type": "json_object"}
        assert MARK not in log_capture.text

    @pytest.mark.parametrize("disabled", [False, True])
    @pytest.mark.parametrize("purpose", ["chat", "memory"])
    async def test_thinking_option_on_wire(
        self, endpoint: respx.Route, real_gateway: LiteLLMGateway, disabled: bool, purpose: str
    ) -> None:
        endpoint.respond(json=response().model_dump())
        gateway = LiteLLMGateway(
            real_gateway._settings.model_copy(
                update={"llm_disable_thinking": disabled, "llm_memory_model": "openai/test-model"}
            )
        )
        await gateway.complete(MESSAGES, purpose=purpose)
        body = json.loads(endpoint.calls.last.request.content)
        if disabled:
            assert body["thinking"] == {"type": "disabled"}
        else:
            assert "thinking" not in body

    @pytest.mark.parametrize("temperature", [None, 0.0])
    async def test_temperature_in_request_body(
        self, endpoint: respx.Route, real_gateway: LiteLLMGateway, temperature: float | None
    ) -> None:
        endpoint.respond(json=response().model_dump())
        gateway = LiteLLMGateway(
            real_gateway._settings.model_copy(update={"llm_temperature": temperature})
        )

        await gateway.complete(MESSAGES, purpose="chat")

        body = json.loads(endpoint.calls.last.request.content)
        assert ("temperature" in body) is (temperature is not None)
        assert body.get("temperature") == temperature

    @pytest.mark.parametrize(
        ("status", "kind", "requests"),
        [
            (400, "bad_request", 1),
            (401, "auth", 1),
            (403, "auth", 1),
            (404, "bad_request", 1),
            (429, "rate_limited", 2),
            (500, "provider_error", 2),
            (503, "provider_error", 2),
        ],
    )
    async def test_ac17_http_error_mapped_and_request_count(
        self,
        endpoint: respx.Route,
        real_gateway: LiteLLMGateway,
        log_capture: LogCapture,
        capfd: pytest.CaptureFixture[str],
        status: int,
        kind: LLMErrorKind,
        requests: int,
    ) -> None:
        endpoint.respond(status, json={"error": {"message": f"{MARK} {API_KEY}"}})

        with pytest.raises(LLMUnavailable) as caught:
            await real_gateway.complete(MESSAGES, purpose="chat")

        assert caught.value.kind == kind
        assert endpoint.call_count == requests
        written = log_capture.text + "".join(capfd.readouterr())
        assert "llm.call" in written
        assert not re.search(f"{MARK}|{API_KEY}", written)

    @pytest.mark.parametrize(("delay", "requests"), [("3600", 1), ("0", 2), ("invalid", 2)])
    async def test_ac17_rate_limit_retry_deadline(
        self, endpoint: respx.Route, real_gateway: LiteLLMGateway, delay: str, requests: int
    ) -> None:
        endpoint.respond(429, headers={"Retry-After": delay}, json={"error": {"message": "quota"}})
        with pytest.raises(LLMUnavailable) as caught:
            await real_gateway.complete(MESSAGES, purpose="chat")
        assert caught.value.kind == "rate_limited"
        assert endpoint.call_count == requests

    async def test_ac17_hanging_provider_times_out(
        self, endpoint: respx.Route, real_gateway: LiteLLMGateway
    ) -> None:
        # RESPX records the request after the route returns. Stall the response body
        # so cancelling the read cannot hide a request that reached the provider.
        class SlowBody(httpx.AsyncByteStream):
            async def __aiter__(self) -> AsyncIterator[bytes]:
                await asyncio.sleep(5)
                yield b"{}"

        endpoint.mock(return_value=httpx.Response(200, stream=SlowBody()))
        # Allow for client initialization while keeping the deadline below the mock delay.
        slow = LiteLLMGateway(real_gateway._settings.model_copy(update={"llm_timeout_seconds": 2}))

        with pytest.raises(LLMUnavailable) as caught:
            await slow.complete(MESSAGES, purpose="chat")

        assert caught.value.kind == "timeout"
        assert endpoint.call_count == 1
