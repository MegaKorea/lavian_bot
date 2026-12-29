"""Processing a document, as far as it needs no database (REQ-002 AC-2, AC-3 and AC-20).

tests/db/test_document_ingestion.py covers the rest.
"""

import asyncio
from datetime import timedelta

import pytest

from lavian.knowledge.ingestion import (
    EMBEDDING_BATCH,
    EMBEDDING_BATCH_TIMEOUT_SECONDS,
    EMBEDDING_RETRY_DELAYS,
    MAX_PAGES,
    IngestOutcome,
    ProcessingLimits,
    count_page_units,
    embed_texts,
    processing_limits,
)
from lavian.knowledge.parsing.child import MAX_CHARS
from lavian.knowledge.parsing.reader import ParsedDocument
from lavian.knowledge.types import DocumentFormat, DocumentScope, Scope
from lavian.llm.embeddings import FakeEmbeddingGateway
from lavian.llm.gateway import LLMUnavailable


@pytest.fixture
def gateway() -> FakeEmbeddingGateway:
    return FakeEmbeddingGateway()


@pytest.fixture(autouse=True)
def waited(monkeypatch) -> list[float]:
    """Return the waits between attempts, which take no time here."""
    delays: list[float] = []

    async def sleep(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    return delays


def test_all_limits_follow_the_setting(settings):
    settings.document_process_timeout_seconds = 1000
    assert processing_limits(settings) == ProcessingLimits(
        timeout_seconds=1000,
        soft_limit_seconds=1090,
        hard_limit_seconds=1150,
        abandoned_after=timedelta(seconds=1300),
    )


async def test_vectors_of_all_batches_are_in_the_order_of_the_texts(gateway):
    texts = [f"đoạn {number}" for number in range(2 * EMBEDDING_BATCH + 1)]
    result = await embed_texts(gateway, texts)
    sizes = [EMBEDDING_BATCH, EMBEDDING_BATCH, 1]
    assert [len(call.texts) for call in gateway.calls] == sizes
    assert {call.timeout_seconds for call in gateway.calls} == {EMBEDDING_BATCH_TIMEOUT_SECONDS}
    assert result.vectors == (await gateway.embed(texts, timeout_seconds=1)).vectors
    assert result.model == gateway.model


@pytest.mark.parametrize("kind", ["timeout", "rate_limited", "provider_error"])
async def test_only_the_batch_that_failed_is_sent_again(gateway, waited, kind):
    texts = [f"đoạn {number}" for number in range(EMBEDDING_BATCH + 1)]
    await gateway.embed(texts[:EMBEDDING_BATCH], timeout_seconds=1)
    gateway.errors = [LLMUnavailable(kind)] * 3
    result = await embed_texts(gateway, texts)
    assert [len(call.texts) for call in gateway.calls[1:]] == [EMBEDDING_BATCH] * 4 + [1]
    assert waited == list(EMBEDDING_RETRY_DELAYS)
    assert waited == sorted(set(waited))
    assert len(result.vectors) == len(texts)


async def test_ac3_embedding_fails_after_three_retries(gateway):
    gateway.errors = [LLMUnavailable("timeout")] * 9
    with pytest.raises(LLMUnavailable):
        await embed_texts(gateway, ["đoạn"])
    assert len(gateway.calls) == 4


@pytest.mark.parametrize("kind", ["auth", "bad_request"])
async def test_error_that_waiting_cannot_cure_is_not_retried(gateway, waited, kind):
    gateway.errors = [LLMUnavailable(kind)]
    with pytest.raises(LLMUnavailable, match=kind):
        await embed_texts(gateway, ["đoạn"])
    assert len(gateway.calls) == 1
    assert waited == []


@pytest.mark.parametrize(
    ("file_format", "unit_count", "chars", "expected"),
    [
        (DocumentFormat.PDF, 100, 10, 100),
        (DocumentFormat.PDF, 1, 9000, 1),
        (DocumentFormat.TXT, None, 1, 1),
        (DocumentFormat.TXT, None, 3000, 1),
        (DocumentFormat.TXT, None, 3001, 2),
        # The longest text that the reader lets through is not too long here either.
        (DocumentFormat.TXT, None, MAX_CHARS, MAX_PAGES),
        (DocumentFormat.XLSX, 40, 6000, 2),
        (DocumentFormat.DOCX, 40, 6001, 3),
    ],
)
def test_pages_are_counted_or_estimated_from_the_length(file_format, unit_count, chars, expected):
    # In two sections, neither of which is rounded up on its own.
    sections = ((None, "x" * (chars // 2)), (None, "x" * (chars - chars // 2)))
    document = ParsedDocument(sections, unit_count, image_pages=())
    assert count_page_units(document, file_format) == expected


def test_ac20_title_is_not_in_the_repr_of_an_outcome():
    outcome = IngestOutcome(
        document_id=1,
        responsible_id=2,
        title="Bảng lương",
        file_format=DocumentFormat.PDF,
        scope=Scope(DocumentScope.COMPANY),
        failure=None,
        can_retry=False,
        replaced_document_id=None,
    )
    assert "Bảng lương" not in repr(outcome)
