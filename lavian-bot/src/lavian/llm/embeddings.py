"""Turning texts into vectors: the interface, LiteLLM and a fake for tests (ADR-011)."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Protocol
from zlib import crc32

import structlog
from pydantic import SecretStr

from lavian.core.config import Settings
from lavian.core.text import normalize_for_matching
from lavian.llm.gateway import LLMUnavailable
from lavian.llm.litellm_client import LiteLLMClient, litellm

# Sent when `EMBEDDING_API_KEY` is empty. Without a key, LiteLLM would look for one in its own
# settings and in the provider's environment variable, which may hold the key of the chat model.
NO_KEY: Final = SecretStr("not-configured")

FAKE_DIMENSIONS: Final = 1024
_WORD: Final = re.compile(r"\w+")

log = structlog.get_logger()


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    """One vector for each text, in the order of the texts."""

    vectors: list[list[float]] = field(repr=False)
    # The configured name, which is stored with the vectors. The provider may spell it differently.
    model: str
    tokens: int = 0


class EmbeddingGateway(Protocol):
    """Turns texts into vectors that are close to each other when the texts mean the same."""

    async def embed(self, texts: Sequence[str], *, timeout_seconds: float) -> EmbeddingResult:
        """Return one vector per text, or raise `LLMUnavailable` on any failure or timeout."""
        ...


class IncompleteEmbeddingError(Exception):
    """The provider did not return exactly one vector for each text."""


class LiteLLMEmbeddingGateway:
    """Calls the configured model with one overall deadline and at most one retry."""

    def __init__(self, settings: Settings) -> None:
        if not settings.embedding_model:
            raise ValueError("EMBEDDING_MODEL is not set")
        self._model = settings.embedding_model
        self._client = LiteLLMClient(
            settings.embedding_api_key or NO_KEY, settings.embedding_api_base
        )
        # LiteLLM knows some servers by their address. When the model does not name a provider,
        # it then prefers the key in that provider's environment variable to the one it is given.
        names_provider = self._model.split("/")[0] in litellm.provider_list
        self._provider = "openai" if settings.embedding_api_base and not names_provider else None

    async def embed(self, texts: Sequence[str], *, timeout_seconds: float) -> EmbeddingResult:
        request = {
            "model": self._model,
            "custom_llm_provider": self._provider,
            "input": list(texts),
        }
        result, latency_ms = await self._client.call(
            litellm.aembedding,
            request,
            lambda response: _parse_response(response, self._model, len(texts)),
            purpose="embedding",
            timeout_seconds=timeout_seconds,
        )
        log.info(
            "llm.call",
            purpose="embedding",
            model=self._model,
            latency_ms=latency_ms,
            prompt_tokens=result.tokens,
        )
        return result


def _parse_response(response: Any, model: str, text_count: int) -> EmbeddingResult:
    # Providers may answer in any order; `index` is the position of the text.
    vectors = {item["index"]: item["embedding"] for item in response.data}
    if len(response.data) != text_count or vectors.keys() != set(range(text_count)):
        raise IncompleteEmbeddingError
    if not all(isinstance(vector, list) and vector for vector in vectors.values()):
        raise IncompleteEmbeddingError
    usage = getattr(response, "usage", None)
    return EmbeddingResult(
        vectors=[vectors[index] for index in range(text_count)],
        model=model,
        tokens=getattr(usage, "prompt_tokens", None) or 0,
    )


@dataclass(frozen=True, slots=True)
class EmbeddingCall:
    """The arguments of one `embed()` call."""

    texts: tuple[str, ...]
    timeout_seconds: float


class FakeEmbeddingGateway:
    """Counts words, so that texts sharing words are close: deterministic and without network.

    The words of one group in ``synonyms`` count as the same word. That is how a test relates
    languages: ``synonyms=[("phép", "leave", "cuti")]``. ``calls`` also holds failed calls.
    """

    def __init__(
        self, synonyms: Iterable[Sequence[str]] = (), *, model: str = "fake/embedding"
    ) -> None:
        self.model = model
        self.calls: list[EmbeddingCall] = []
        # Raised by the next calls, one each.
        self.errors: list[LLMUnavailable] = []
        self._synonyms = {
            normalize_for_matching(word): normalize_for_matching(group[0])
            for group in synonyms
            for word in group
        }

    async def embed(self, texts: Sequence[str], *, timeout_seconds: float) -> EmbeddingResult:
        self.calls.append(EmbeddingCall(tuple(texts), timeout_seconds))
        if self.errors:
            raise self.errors.pop(0)
        return EmbeddingResult([self._count_words(text) for text in texts], self.model)

    def _count_words(self, text: str) -> list[float]:
        vector = [0.0] * FAKE_DIMENSIONS
        for word in _WORD.findall(normalize_for_matching(text)):
            word = self._synonyms.get(word, word)
            # Not `hash()`, which differs between processes.
            vector[crc32(word.encode()) % FAKE_DIMENSIONS] += 1
        return vector
