"""A committed upload survives broker failure until the next sweep."""

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from lavian.bot.handlers import documents
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.knowledge.ingestion import DocumentIngestor
from lavian.knowledge.queue import InMemoryIngestionQueue
from lavian.knowledge.service import DocumentService
from lavian.knowledge.types import DocumentStatus
from lavian.llm.embeddings import FakeEmbeddingGateway
from tests.bot.document_chat import UploadChat
from tests.bot.fakes import make_user
from tests.db.documents import SYSTEM_FAILURE, Records


@pytest.mark.db
@pytest.mark.parametrize("retry", [True, False])
@pytest.mark.parametrize("hang", [True, False])
async def test_ac1_sweep_resends_after_failed_publish(
    settings, db_session_factory, fake_redis, frozen_clock, monkeypatch, retry, hang
):
    records = Records(db_session_factory)
    admin = await records.add_employee()
    chat = UploadChat(settings, fake_redis)
    chat.user = make_user(admin.telegram_user_id)
    chat.identity.get_principal.return_value = admin
    chat.container.documents = DocumentService(db_session_factory, settings)

    async def publish(number):
        if hang:
            await asyncio.Event().wait()
        raise ConnectionError

    chat.container.ingestion_queue.enqueue = AsyncMock(side_effect=publish)
    monkeypatch.setattr(documents, "ENQUEUE_TIMEOUT_SECONDS", 0.05)
    try:
        async with chat.app:
            if retry:
                previous = await records.add_employee()
                number = await records.add_document(
                    previous, **SYSTEM_FAILURE, telegram_file_id="sample"
                )
                button = f"docs:retry:{number}"
            else:
                button = await chat.confirm_button()
                assert not await records.documents()
            await chat.press(button)
            assert chat.bot.texts[-1] == t("documents.processing", Lang.VI)
            [(number, row)] = (await records.documents()).items()
            assert row["status"] == DocumentStatus.PROCESSING and row["claimed_at"] is None
            assert row["responsible_id"] == admin.employee_id
            queue = InMemoryIngestionQueue()
            ingestor = DocumentIngestor(
                db_session_factory,
                AsyncMock(),
                FakeEmbeddingGateway(),
                queue,
                chat.container.settings,
            )
            frozen_clock.advance(timedelta(minutes=5, seconds=1))
            await ingestor.sweep()
            assert queue.calls == [number]
    finally:
        await chat.container.close()
