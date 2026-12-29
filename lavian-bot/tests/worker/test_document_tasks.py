"""The tasks about documents, without a database (REQ-002 AC-2, AC-3).

tests/db/test_document_worker.py runs them with one, and with a real file.
"""

import asyncio
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from lavian.knowledge.ingestion import FAILURE_TIMEOUT_SECONDS, processing_limits
from lavian.knowledge.parsing.reader import _END_SECONDS
from lavian.llm.embeddings import LiteLLMEmbeddingGateway
from lavian.worker import celery_app, tasks
from lavian.worker.telegram_files import REPORT_TIMEOUT_SECONDS
from tests.conftest import FAKE_ENV


class Documents:
    """An ingestor and a reporter that only take notes. An outcome can be any object here."""

    def __init__(self) -> None:
        self.outcome: object = "outcome"
        self.swept: list[object] = []
        self.ingested: list[int] = []
        self.reported: list[object] = []
        self.hangs = False

    async def ingest(self, document_id: int) -> object:
        self.ingested.append(document_id)
        if self.hangs:
            await asyncio.Event().wait()
        return self.outcome

    async def sweep(self) -> list[object]:
        return self.swept

    async def send(self, outcome: object) -> None:
        self.reported.append(outcome)


@pytest.fixture
def start(settings, monkeypatch):
    """Start the services of a worker process, with documents turned on or off."""
    started = []

    def start(model: str | None) -> celery_app.WorkerServices:
        settings.embedding_model = model
        services = celery_app.build_services(
            settings, redis=AsyncMock(), engine=MagicMock(dispose=AsyncMock())
        )
        started.append(services)
        monkeypatch.setattr(celery_app, "_services", services)
        return services

    yield start
    for services in started:
        if not services.loop.is_closed():
            services.close()


@pytest.fixture
def documents(start, monkeypatch) -> Documents:
    services = start("openai/embedding")
    notes = Documents()
    replaced = replace(services.documents, ingestor=notes, reporter=notes)
    monkeypatch.setattr(celery_app, "_services", replace(services, documents=replaced))
    return notes


def test_ac2_result_is_reported(documents):
    assert tasks.ingest_document.apply((12,)).state == "SUCCESS"
    assert (documents.ingested, documents.reported) == ([12], ["outcome"])


def test_nothing_is_reported_without_a_result(documents):
    documents.outcome = None
    assert tasks.ingest_document.apply((12,)).state == "SUCCESS"
    assert (documents.ingested, documents.reported) == ([12], [])


def test_sweep_reports_every_failure(documents):
    documents.swept = ["first", "second"]
    assert tasks.sweep_documents.apply().state == "SUCCESS"
    assert documents.reported == ["first", "second"]


def test_reports_for_which_a_sweep_has_no_time_are_logged(documents, monkeypatch, log_capture):
    monkeypatch.setattr(tasks, "SWEEP_TIMEOUT_SECONDS", 0.05)
    documents.swept = [SimpleNamespace(document_id=number) for number in (1, 2, 3)]

    async def send(outcome):
        if outcome.document_id == 2:
            await asyncio.Event().wait()

    documents.send = send
    assert isinstance(tasks.sweep_documents.apply().result, TimeoutError)
    failed = [r for r in log_capture.records if r["event"] == "documents.report_failed"]
    assert [(record["document_id"], record["reason"]) for record in failed] == [(3, "skipped")]


def test_loop_ends_a_task_that_hangs_and_stays_usable(documents, monkeypatch):
    monkeypatch.setattr(
        tasks, "processing_limits", lambda settings: MagicMock(soft_limit_seconds=10.05)
    )
    documents.hangs = True
    assert isinstance(tasks.ingest_document.apply((12,)).result, TimeoutError)
    documents.hangs = False
    assert tasks.ingest_document.apply((13,)).state == "SUCCESS"


def test_loop_gives_time_to_record_and_report_a_failure(documents, settings, monkeypatch):
    settings.document_process_timeout_seconds = 1000
    used = []

    def run(coro, timeout):
        coro.close()
        used.append(timeout)

    monkeypatch.setattr(tasks, "run_on_process_loop", run)
    tasks.ingest_document.apply((12,))
    [timeout] = used
    needed = 1000 + _END_SECONDS + FAILURE_TIMEOUT_SECONDS + REPORT_TIMEOUT_SECONDS
    # Taking the document comes on top, before the 1000 seconds begin.
    assert needed + 20 <= timeout < processing_limits(settings).soft_limit_seconds


def test_tasks_do_nothing_while_documents_are_turned_off(start, log_capture):
    services = start(None)
    assert services.documents is None
    for task, args in ((tasks.ingest_document, (12,)), (tasks.sweep_documents, ())):
        assert task.apply(args).state == "SUCCESS"
    services.engine.connect.assert_not_called()
    off = [r for r in log_capture.records if r["event"] == "documents.turned_off"]
    assert [record["task_name"] for record in off] == [
        "lavian.ingest_document",
        "lavian.sweep_documents",
    ]


def test_services_use_the_embedding_model_and_hide_the_token(start):
    services = start("openai/embedding")
    assert isinstance(services.documents.ingestor._gateway, LiteLLMEmbeddingGateway)
    assert FAKE_ENV["TELEGRAM_BOT_TOKEN"] in repr(services.documents.bot)
    assert FAKE_ENV["TELEGRAM_BOT_TOKEN"] not in repr(services)


@pytest.mark.parametrize("failing", [None, "queue", "redis"])
def test_everything_is_closed_even_if_a_part_fails(start, monkeypatch, failing):
    services = start("openai/embedding")
    queue = MagicMock()
    services = replace(services, documents=replace(services.documents, queue=queue))
    if failing:
        close = queue.close if failing == "queue" else services.redis.aclose
        close.side_effect = OSError
        with pytest.raises(OSError):
            services.close()
    else:
        services.close()
    queue.close.assert_called_once_with()
    assert services.documents.bot.request._client.is_closed
    services.redis.aclose.assert_awaited_once()
    services.engine.dispose.assert_awaited_once()
    assert services.loop.is_closed()
