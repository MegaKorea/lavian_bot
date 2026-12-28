"""The document worker with a real file, its child process and the database.

Only Telegram and the embedding model are simulated (REQ-002 AC-2, 3, 17, 20 and 22).
"""

import asyncio
import logging
import tempfile
from dataclasses import replace
from datetime import timedelta

import pytest
from alembic import command

from lavian.core.logging import configure_logging
from lavian.db.engine import create_engine
from lavian.i18n.types import Lang
from lavian.identity.types import Principal
from lavian.knowledge.ingestion import processing_limits
from lavian.knowledge.parsing import reader
from lavian.knowledge.queue import InMemoryIngestionQueue
from lavian.knowledge.service import DocumentService
from lavian.knowledge.types import RETRY_PERIOD, DocumentFormat, DocumentStatus, RejectReason
from lavian.llm.embeddings import FakeEmbeddingGateway
from lavian.worker import celery_app, tasks
from lavian.worker.telegram_files import MAX_FILE_BYTES
from tests.db.documents import SYSTEM_FAILURE, Records
from tests.knowledge.files import pdf_file
from tests.worker.telegram_api import FILE_ID, NO_PREVIEW, TOKEN, refusal, telegram_server

pytestmark = pytest.mark.db

TITLE = "Bảng lương ban giám đốc"
CONTENT = "Lương tháng của ban giám đốc là số liệu mật và chỉ dành cho ban giám đốc công ty."
WAITING = {"title": TITLE, "status": DocumentStatus.PROCESSING, "telegram_file_id": FILE_ID}


class DocumentWorker:
    """One worker process, whose tasks run one after the other on its loop."""

    def __init__(self, services: celery_app.WorkerServices) -> None:
        self.services = services
        sessions = services.memory._sessions
        self.records = Records(sessions)
        self.service = DocumentService(sessions, services.settings)

    def wait(self, coro):
        return self.services.loop.run_until_complete(coro)

    def add_admin(self) -> Principal:
        """Add an administrator whose ID at Telegram cannot be taken for the one here."""
        admin = self.wait(self.records.add_employee())
        telegram_id = 1000 + admin.telegram_user_id
        self.wait(self.records.change_employee(admin, telegram_user_id=telegram_id))
        return replace(admin, telegram_user_id=telegram_id)

    def add_document(self, responsible, **values) -> int:
        return self.wait(self.records.add_document(responsible, **WAITING | values))

    def document(self, document_id: int) -> dict[str, object]:
        return self.wait(self.records.documents())[document_id]

    def ingest(self, document_id: int) -> None:
        assert tasks.ingest_document.apply((document_id,)).state == "SUCCESS"
        assert asyncio.all_tasks(self.services.loop) == set()

    def sweep(self) -> None:
        assert tasks.sweep_documents.apply().state == "SUCCESS"


@pytest.fixture
def telegram():
    with telegram_server() as api:
        api.file = pdf_file(CONTENT)
        yield api


@pytest.fixture
def queue(monkeypatch) -> InMemoryIngestionQueue:
    queue = InMemoryIngestionQueue()
    monkeypatch.setattr(celery_app, "CeleryIngestionQueue", lambda publisher: queue)
    return queue


@pytest.fixture
def start_worker(
    alembic_config, empty_database, settings, monkeypatch, telegram, queue, fake_redis
):
    command.upgrade(alembic_config, "head")
    started = []

    def start(model: str | None = "fake/embedding") -> DocumentWorker:
        settings.embedding_model = model
        services = celery_app.build_services(
            settings,
            redis=fake_redis,
            engine=create_engine(empty_database),
            embeddings=FakeEmbeddingGateway(),
        )
        started.append(services)
        monkeypatch.setattr(celery_app, "_services", services)
        return DocumentWorker(services)

    yield start
    for services in started:
        services.close()


@pytest.fixture
def worker(start_worker) -> DocumentWorker:
    return start_worker()


def test_ac2_uploaded_file_can_be_used(worker, telegram, tmp_path, monkeypatch, log_capture):
    configure_logging("DEBUG")
    logging.getLogger().addHandler(log_capture)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    admin = worker.add_admin()
    document = worker.add_document(admin)
    telegram.file = pdf_file(CONTENT, "7", pictures={2})
    worker.ingest(document)
    row = worker.document(document)
    assert (row["status"], row["telegram_file_id"]) == (DocumentStatus.READY, None)
    assert worker.wait(worker.records.documents_with_passages()) == {document}
    assert telegram.messages == [
        {
            "chat_id": admin.telegram_user_id,
            "text": f"Đã dùng được: {TITLE} · Toàn công ty · 2 trang.\n"
            "Các trang chỉ có ảnh nên mình không đọc được: 2.",
            "preview": NO_PREVIEW,
            "buttons": [],
        }
    ]
    assert list(tmp_path.rglob("*")) == []
    assert "documents.ready" in log_capture.text
    for secret in (TOKEN, FILE_ID, TITLE, CONTENT[:20]):
        assert secret not in log_capture.text


@pytest.mark.parametrize(
    ("file", "reason"),
    [
        (b"%PDF-1.7 broken", RejectReason.CORRUPT),
        (b"not a PDF file", RejectReason.WRONG_FORMAT),
        (b"%PDF-" + bytes(MAX_FILE_BYTES), RejectReason.TOO_LARGE),
        (pdf_file("", pictures={1}), RejectReason.NO_TEXT),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_ac3_file_that_cannot_be_used(worker, telegram, file, reason):
    document = worker.add_document(worker.add_admin())
    telegram.file = file
    worker.ingest(document)
    row = worker.document(document)
    assert (row["status"], row["failure"]) == (DocumentStatus.FAILED, reason)
    assert worker.wait(worker.records.documents_with_passages()) == set()
    [message] = telegram.messages
    assert message["text"].startswith(f"Không nạp được: {TITLE}\n")
    assert message["buttons"] == []


def test_ac3_document_beyond_its_time_fails_and_the_next_one_works(
    worker, telegram, settings, monkeypatch
):
    children = []
    start = asyncio.create_subprocess_exec

    async def start_and_remember(*args, **options):
        children.append(await start(*args, **options))
        return children[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", start_and_remember)
    admin = worker.add_admin()
    slow, normal = worker.add_document(admin), worker.add_document(admin)
    settings.document_process_timeout_seconds = 2
    monkeypatch.setattr(worker.services.documents.ingestor, "_limits", processing_limits(settings))
    with monkeypatch.context() as patch:
        patch.setattr(reader, "_CHILD_PROGRAM", "import time; time.sleep(600)")
        worker.ingest(slow)
    [child] = children
    assert child.returncode is not None
    row = worker.document(slow)
    assert (row["status"], row["failure"]) == (DocumentStatus.FAILED, RejectReason.SYSTEM)
    [message] = telegram.messages
    assert message["buttons"] == [("Thử lại", f"docs:retry:{slow}")]

    limits = processing_limits(settings.model_copy(update={"document_process_timeout_seconds": 60}))
    monkeypatch.setattr(worker.services.documents.ingestor, "_limits", limits)
    worker.ingest(normal)
    assert worker.document(normal)["status"] == DocumentStatus.READY


def test_failed_download_can_be_retried_by_another_administrator(worker, telegram):
    first, second = worker.add_admin(), worker.add_admin()
    worker.wait(worker.records.change_employee(second, preferred_language=Lang.EN))
    document = worker.add_document(first)
    telegram.failures["download"] = refusal(404, "Not Found")
    worker.ingest(document)
    telegram.failures.clear()
    assert worker.wait(worker.service.retry(second, document))
    worker.ingest(document)
    assert [(m["chat_id"], m["text"].partition(":")[0]) for m in telegram.messages] == [
        (first.telegram_user_id, "Không nạp được"),
        (second.telegram_user_id, "Ready to use"),
    ]


def test_failed_report_changes_nothing(worker, telegram, log_capture):
    document = worker.add_document(worker.add_admin())
    telegram.failures["sendMessage"] = refusal(403, "Forbidden: bot was blocked by the user")
    worker.ingest(document)
    assert worker.document(document)["status"] == DocumentStatus.READY
    assert "documents.report_failed" in log_capture.text


def test_sweep_reports_the_document_of_a_worker_that_died(
    worker, telegram, queue, settings, frozen_clock
):
    admin = worker.add_admin()
    now = frozen_clock.current
    abandoned = worker.add_document(
        admin, claimed_at=now - processing_limits(settings).abandoned_after - timedelta(seconds=1)
    )
    forgotten = worker.add_document(admin, created_at=now - timedelta(minutes=6))
    worker.sweep()
    assert worker.document(abandoned)["failure"] == RejectReason.SYSTEM
    assert queue.calls == [forgotten]
    [message] = telegram.messages
    assert message["chat_id"] == admin.telegram_user_id
    assert message["buttons"] == [("Thử lại", f"docs:retry:{abandoned}")]


def test_late_failure_of_a_replacement_can_only_be_sent_again(worker, telegram, frozen_clock):
    """As after a day without a worker."""
    admin = worker.add_admin()
    old = worker.wait(worker.records.add_document(admin, title=TITLE))
    worker.add_document(
        admin, replaces_id=old, claimed_at=frozen_clock.current - RETRY_PERIOD - timedelta(hours=1)
    )
    worker.sweep()
    [message] = telegram.messages
    assert message["buttons"] == []
    assert message["text"].split("\n")[1:] == [
        "Hệ thống gặp lỗi khi xử lý file. Anh/chị vui lòng gửi lại file.",
        "Bản cũ vẫn đang được dùng.",
    ]
    assert worker.document(old)["status"] == DocumentStatus.READY


def test_document_waits_while_documents_are_turned_off(start_worker, telegram, queue, frozen_clock):
    worker = start_worker(None)
    admin = worker.add_admin()
    document = worker.add_document(admin, file_format=DocumentFormat.PDF)
    before = worker.document(document)
    failed = worker.add_document(admin, created_at=frozen_clock.current, **SYSTEM_FAILURE)
    frozen_clock.advance(timedelta(days=2))
    worker.ingest(document)
    worker.sweep()
    assert worker.document(document) == before
    assert before["claimed_at"] is None
    assert worker.document(failed)["status"] == DocumentStatus.FAILED
    assert (queue.calls, telegram.calls) == ([], [])

    worker = start_worker()
    worker.sweep()
    assert queue.calls == [document]
    worker.ingest(document)
    assert worker.document(document)["status"] == DocumentStatus.READY
