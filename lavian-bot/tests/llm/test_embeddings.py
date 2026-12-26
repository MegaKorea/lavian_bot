"""The embedding gateways (REQ-002 AC-20, AC-21).

The real gateway is tested with the real LiteLLM code and only HTTP faked: where it finds a key
and how often it sends a request differ from what its parameters suggest.
"""

import asyncio
import json
import math
import re
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import litellm
import pytest
import respx
from pydantic import SecretStr

from lavian.core.config import Settings
from lavian.core.logging import configure_logging
from lavian.llm import litellm_client
from lavian.llm.embeddings import (
    NO_KEY,
    EmbeddingCall,
    FakeEmbeddingGateway,
    LiteLLMEmbeddingGateway,
)
from lavian.llm.gateway import LLMErrorKind, LLMUnavailable
from tests.conftest import FAKE_ENV, LogCapture

MARK = "noi-dung-bi-mat-42"
KEY = "embedding-key-NOTREAL"
CHAT_KEY = FAKE_ENV["LLM_API_KEY"]
MODEL = "openai/test-embedding"
TEXTS = [f"nghỉ phép {MARK}", "công tác phí"]


def answer(*embeddings: Any) -> dict[str, Any]:
    """What a provider returns when it answers in the order of the texts."""
    return {
        "object": "list",
        "model": "as-the-provider-spells-it",
        "data": [
            {"object": "embedding", "index": index, "embedding": embedding}
            for index, embedding in enumerate(embeddings)
        ],
        "usage": {"prompt_tokens": 7, "total_tokens": 7},
    }


@pytest.fixture(autouse=True)
def _litellm_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start from LiteLLM's own values, and undo what the gateway sets."""
    monkeypatch.setattr(litellm, "turn_off_message_logging", False)
    monkeypatch.setattr(litellm, "suppress_debug_info", False)
    monkeypatch.setattr(litellm, "DEFAULT_MAX_RETRIES", 2)
    # respx only intercepts httpx's own transport.
    monkeypatch.setattr(litellm, "disable_aiohttp_transport", True)
    monkeypatch.setattr(litellm_client, "RETRY_DELAY_SECONDS", 0.01)


@pytest.fixture
def endpoint() -> Iterator[respx.Route]:
    with respx.mock() as router:
        yield router.post("https://embeddings.test/v1/embeddings")


def create_gateway(settings: Settings, **values: Any) -> LiteLLMEmbeddingGateway:
    defaults = {
        "embedding_model": MODEL,
        "embedding_api_key": SecretStr(KEY),
        "embedding_api_base": "https://embeddings.test/v1",
    }
    return LiteLLMEmbeddingGateway(settings.model_copy(update=defaults | values))


@pytest.fixture
def gateway(settings: Settings) -> LiteLLMEmbeddingGateway:
    return create_gateway(settings)


async def test_vectors_follow_the_order_of_the_texts(
    gateway: LiteLLMEmbeddingGateway, endpoint: respx.Route
) -> None:
    body = answer([0.5, 1], [0.25, -1.0])
    body["data"].reverse()
    endpoint.respond(json=body)

    result = await gateway.embed(TEXTS, timeout_seconds=5)

    assert result.vectors == [[0.5, 1], [0.25, -1.0]]
    # The configured name: a document stored with another spelling could never be found again.
    assert (result.model, result.tokens) == (MODEL, 7)
    (call,) = endpoint.calls
    sent = json.loads(call.request.content)
    assert (sent["model"], sent["input"]) == ("test-embedding", TEXTS)
    assert call.request.headers["authorization"] == f"Bearer {KEY}"


async def test_second_attempt_can_succeed(
    gateway: LiteLLMEmbeddingGateway, endpoint: respx.Route
) -> None:
    endpoint.side_effect = [httpx.Response(503), httpx.Response(200, json=answer([1.0]))]

    result = await gateway.embed(["a"], timeout_seconds=5)

    assert result.vectors == [[1.0]]
    assert endpoint.call_count == 2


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
async def test_ac21_http_error_mapped_and_request_count(
    gateway: LiteLLMEmbeddingGateway,
    endpoint: respx.Route,
    status: int,
    kind: LLMErrorKind,
    requests: int,
) -> None:
    endpoint.respond(status, json={"error": {"message": "no"}})

    with pytest.raises(LLMUnavailable) as caught:
        await gateway.embed(TEXTS, timeout_seconds=5)

    assert caught.value.kind == kind
    assert endpoint.call_count == requests


async def test_ac21_hanging_provider_times_out(
    gateway: LiteLLMEmbeddingGateway, endpoint: respx.Route, log_capture: LogCapture
) -> None:
    class SlowBody(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            await asyncio.sleep(10)
            yield b"{}"

    endpoint.mock(return_value=httpx.Response(200, stream=SlowBody()))

    # Long enough for LiteLLM to create its HTTP client.
    async with asyncio.timeout(6):
        with pytest.raises(LLMUnavailable) as caught:
            await gateway.embed(TEXTS, timeout_seconds=2)

    assert caught.value.kind == "timeout"
    assert endpoint.call_count == 1
    assert log_capture.records[-1]["event"] == "llm.call"


def _with_indexes(*indexes: object) -> dict[str, Any]:
    body = answer(*([1.0] for _ in indexes))
    for item, index in zip(body["data"], indexes, strict=True):
        item["index"] = index
    return body


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(answer(), id="nothing"),
        pytest.param(answer([1.0]), id="one_missing"),
        pytest.param(answer([1.0], [1.0], [1.0]), id="one_too_many"),
        pytest.param(answer([1.0], []), id="empty_vector"),
        pytest.param(answer([1.0], None), id="no_vector"),
        pytest.param(_with_indexes(0, 0), id="same_text_twice"),
        pytest.param(_with_indexes(0, 1, 1), id="one_text_twice"),
        pytest.param(_with_indexes(1, 2), id="wrong_index"),
    ],
)
async def test_ac21_incomplete_answer_raises(
    gateway: LiteLLMEmbeddingGateway, endpoint: respx.Route, body: dict[str, Any]
) -> None:
    endpoint.respond(json=body)

    with pytest.raises(LLMUnavailable) as caught:
        await gateway.embed(TEXTS, timeout_seconds=5)

    assert caught.value.kind == "provider_error"


async def test_ac20_texts_and_key_are_written_nowhere(
    gateway: LiteLLMEmbeddingGateway,
    endpoint: respx.Route,
    log_capture: LogCapture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    # Also checks what LiteLLM would log at this level.
    configure_logging("DEBUG")
    refusal = {"error": {"message": f"{MARK} {KEY}"}}
    endpoint.side_effect = [
        httpx.Response(200, json=answer([0.123], [0.456])),
        httpx.Response(400, json=refusal),
    ]

    result = await gateway.embed(TEXTS, timeout_seconds=5)
    with pytest.raises(LLMUnavailable) as caught:
        await gateway.embed(TEXTS, timeout_seconds=5)
    # LiteLLM reports a finished call in the background.
    await asyncio.sleep(0.2)

    succeeded, failed = [r for r in log_capture.records if r["event"] == "llm.call"]
    assert (succeeded["purpose"], succeeded["model"]) == ("embedding", MODEL)
    assert (succeeded["level"], succeeded["prompt_tokens"]) == ("info", 7)
    assert (failed["purpose"], failed["model"]) == ("embedding", MODEL)
    assert (failed["level"], failed["error_type"]) == ("warning", "BadRequestError")
    assert "dropped_fields" not in succeeded | failed
    written = log_capture.text + "".join(capfd.readouterr())
    assert not re.search(f"{MARK}|{KEY}", written)
    error = caught.value
    assert (error.args, error.__cause__, error.__context__) == (("bad_request",), None, None)
    # Vectors tell what a text is about.
    assert "0.123" not in repr(result)
    assert KEY not in repr(vars(gateway)) + repr(vars(gateway._client))


@pytest.mark.parametrize("key", [None, SecretStr(""), SecretStr(KEY)], ids=["none", "blank", "set"])
@pytest.mark.parametrize(
    ("model", "api_base"),
    [
        (MODEL, None),
        (MODEL, "https://embeddings.test/v1"),
        ("text-embedding-3-small", None),
        ("mistral/mistral-embed", None),
        ("cohere/embed-multilingual-v3.0", None),
        # LiteLLM recognises the provider by the address.
        ("mistral-embed", "https://api.mistral.ai/v1"),
        ("BAAI/bge-m3", "https://integrate.api.nvidia.com/v1"),
    ],
)
async def test_chat_key_is_never_sent_to_the_embedding_provider(
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    model: str,
    api_base: str | None,
    key: SecretStr | None,
) -> None:
    """The chat key is where LiteLLM looks for a key: in its settings and in the environment."""
    for name in ("OPENAI_API_KEY", "MISTRAL_API_KEY", "COHERE_API_KEY", "NVIDIA_NIM_API_KEY"):
        monkeypatch.setenv(name, CHAT_KEY)
    for name in ("api_key", "openai_key", "cohere_key"):
        monkeypatch.setattr(litellm, name, CHAT_KEY)
    values = {"embedding_model": model, "embedding_api_key": key, "embedding_api_base": api_base}
    gateway = create_gateway(settings, **values)

    with respx.mock() as router:
        any_address = router.route().respond(401)
        with pytest.raises(LLMUnavailable) as caught:
            await gateway.embed(["a"], timeout_seconds=5)

    assert caught.value.kind == "auth"
    (call,) = any_address.calls
    sent = f"{call.request.url} {call.request.headers.raw} {call.request.content!r}"
    assert CHAT_KEY not in sent
    assert (key or NO_KEY).get_secret_value() in sent


def test_gateway_needs_a_model(settings: Settings) -> None:
    with pytest.raises(ValueError, match="EMBEDDING_MODEL"):
        LiteLLMEmbeddingGateway(settings)


# --- FakeEmbeddingGateway ---------------------------------------------------------------


def _distance(first: list[float], second: list[float]) -> float:
    """The cosine distance, like `<=>` of pgvector."""
    product = sum(a * b for a, b in zip(first, second, strict=True))
    return 1 - product / (math.hypot(*first) * math.hypot(*second))


async def test_fake_texts_sharing_words_are_close() -> None:
    texts = ["Nghỉ phép năm?", "NGHI PHEP NAM", "nghỉ phép không lương", "công tác phí"]

    result = await FakeEmbeddingGateway().embed(texts, timeout_seconds=1)

    question, same_words, two_words, no_word = result.vectors
    assert _distance(question, same_words) == pytest.approx(0)
    assert _distance(question, two_words) == pytest.approx(1 - 2 / math.sqrt(12))
    assert _distance(question, no_word) == 1


async def test_fake_relates_languages_only_through_declared_synonyms() -> None:
    texts = ["phép năm", "Annual leave", "cuti tahunan"]
    synonyms = [("phép", "leave", "cuti"), ("năm", "annual", "tahunan")]

    related = await FakeEmbeddingGateway(synonyms).embed(texts, timeout_seconds=1)
    unrelated = await FakeEmbeddingGateway().embed(texts, timeout_seconds=1)

    assert related.vectors[0] == related.vectors[1] == related.vectors[2]
    assert _distance(unrelated.vectors[0], unrelated.vectors[1]) == 1


async def test_fake_gives_the_same_vector_in_every_process() -> None:
    result = await FakeEmbeddingGateway(model="fake/other").embed(["phép"], timeout_seconds=1)

    assert (result.vectors[0].index(1), sum(result.vectors[0])) == (966, 1)
    assert result.model == "fake/other"


async def test_fake_raises_the_given_errors_and_records_all_calls() -> None:
    fake = FakeEmbeddingGateway()
    fake.errors = [LLMUnavailable("timeout")]

    with pytest.raises(LLMUnavailable, match="timeout"):
        await fake.embed(["a", "b"], timeout_seconds=1)
    await fake.embed(["c"], timeout_seconds=2)

    assert fake.calls == [EmbeddingCall(("a", "b"), 1), EmbeddingCall(("c",), 2)]
