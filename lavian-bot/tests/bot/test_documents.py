import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from lavian.bot.handlers import documents
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.knowledge.types import (
    MAX_FILE_BYTES,
    DocumentGone,
    DocumentLimitReached,
    DocumentStatus,
    ReplacementPending,
)
from tests.bot.document_chat import ADMIN, UploadChat
from tests.bot.fakes import ACTIVE, BLOCKED, USER
from tests.bot.test_document_dialog import document


@pytest.fixture
async def chat(settings, fake_redis):
    harness = UploadChat(settings, fake_redis)
    async with harness.app:
        yield harness
    await harness.container.close()


@pytest.mark.parametrize("cached", [False, True])
async def test_ac4_employee_file_is_refused_without_download(chat, cached, fake_redis):
    chat.identity.get_principal.side_effect = [ADMIN, ACTIVE] if cached else [ACTIVE]
    await chat.upload()
    assert chat.bot.texts == [t("unsupported", Lang.VI)]
    assert not chat.container.documents.mock_calls
    assert not await fake_redis.keys("doc:*")


async def test_admin_file_is_refused_while_documents_are_off(adapter, fake_redis):
    adapter.identity.get_principal.return_value = ADMIN
    await adapter.dispatch(USER, kind="document")
    assert adapter.bot.texts == [t("unsupported", Lang.VI)]
    assert await fake_redis.keys("rl:m:*") and not await fake_redis.keys("rl:a:*")


@pytest.mark.parametrize(
    ("kind", "item"), [("company", ""), ("departments", "3"), ("roles", "director")]
)
async def test_ac1_nothing_is_created_before_confirmation(chat, kind, item):
    await chat.upload(size=MAX_FILE_BYTES)
    service = chat.container.documents
    token = chat.button("scope").split(":")[2]
    await chat.press(f"doc:ok:{token}")
    await chat.press(f"doc:scope:{token}:{kind}")
    if item:
        await chat.press(f"doc:pick:{token}:{item}")
        await chat.press(chat.button("done"))
    ok = chat.button("ok")
    assert "AI" in chat.bot.texts[-1]
    service.create.assert_not_awaited()
    await chat.press(ok)
    await chat.press(ok)
    service.create.assert_awaited_once()
    new = service.create.await_args.args[1]
    assert (
        new.scope.kind == kind and new.title == "Guide" and new.telegram_file_id == "private-file"
    )
    assert chat.container.ingestion_queue.calls == [12]
    assert chat.bot.texts[-1] == t("documents.expired", Lang.VI)


@pytest.mark.parametrize(
    ("error", "key"), [(DocumentGone, "gone_upload"), (ReplacementPending, "pending_upload")]
)
async def test_ac5_same_name_asks_replace_or_add(chat, error, key):
    service = chat.container.documents
    service.find_by_title.return_value = [document()]
    service.create.side_effect = error
    await chat.upload()
    assert chat.button("add")
    await chat.press(chat.button("replace"))
    await chat.press(chat.button("scope"))
    await chat.press(chat.button("ok"))
    assert service.create.await_args.kwargs["replaces"] == 1
    assert chat.bot.texts[-1] == t(f"documents.{key}", Lang.VI)
    assert not chat.container.ingestion_queue.calls


async def test_ac5_processing_waits(chat, fake_redis):
    chat.container.documents.find_by_title.return_value = [
        document(status=DocumentStatus.PROCESSING)
    ]
    await chat.upload()
    assert chat.bot.texts == [t("documents.waiting", Lang.VI)]
    assert not await fake_redis.keys("doc:*")


async def test_ten_files_separate_and_sixty_actions_only_one_notice(chat, fake_redis, frozen_clock):
    await asyncio.gather(*(chat.upload(f"Guide-{i}.md") for i in range(10)))
    assert len(await fake_redis.keys("doc:*")) == 10
    assert all(any(f"Guide-{i}" in text for text in chat.bot.texts) for i in range(10))
    assert not await fake_redis.keys("rl:m:*")
    for _ in range(52):
        await chat.press("doc:bad")
    assert len(chat.bot.texts) == 11 and "60" in chat.bot.texts[-1]


@pytest.mark.parametrize("revoked", [ACTIVE, BLOCKED])
async def test_revoked_admin_and_employee_retry(chat, fake_redis, revoked):
    ok = await chat.confirm_button()
    before = list(chat.bot.texts)
    chat.identity.get_principal.return_value = revoked
    await chat.press(ok)
    await chat.press("docs:retry:12")
    assert not await fake_redis.keys("doc:*")
    assert chat.bot.texts == before
    chat.container.documents.create.assert_not_called()
    chat.container.documents.retry.assert_not_called()


@pytest.mark.parametrize("retry", [False, True])
async def test_limit_keeps_button_and_original_admin_not_required(chat, retry):
    service = chat.container.documents
    if retry:
        button = "docs:retry:12"
        operation = service.retry
        other = replace(ADMIN, employee_id=77)
        chat.identity.get_principal.return_value = other
    else:
        button = await chat.confirm_button()
        operation = service.create
    operation.side_effect = [DocumentLimitReached, True if retry else document(12)]
    await chat.press(button)
    assert "500" in chat.bot.texts[-1] and not chat.container.ingestion_queue.calls
    await chat.press(button)
    assert chat.container.ingestion_queue.calls == [12]
    if retry:
        operation.assert_awaited_with(other, 12)


async def test_database_error_sends_one_busy_and_confirmation_can_be_reused(chat):
    button = await chat.confirm_button()
    chat.container.documents.create.side_effect = [RuntimeError("offline"), document(12)]
    await chat.press(button)
    assert chat.bot.texts[2:] == [t("ai_busy", Lang.VI)]
    await chat.press(button)
    assert chat.container.ingestion_queue.calls == [12]


@pytest.mark.parametrize("kind", ["voice", "photo", "audio", "video", "zip", "too_large"])
async def test_ac3_unsupported_or_large_media(chat, kind):
    if kind == "zip":
        await chat.upload("archive.zip")
    elif kind == "too_large":
        await chat.upload(size=MAX_FILE_BYTES + 1)
    elif kind in ("audio", "video"):
        await chat.app.process_update(
            chat.message(
                USER, {kind: dict(file_id="x", file_unique_id="x", width=10, height=10, duration=1)}
            )
        )
    else:
        await chat.dispatch(USER, kind=kind)
    assert ("20 MB" if kind == "too_large" else "PDF") in chat.bot.texts[-1]
    assert not chat.container.documents.mock_calls


@pytest.mark.parametrize("status", list(DocumentStatus))
async def test_retry_race_reads_current_status(chat, status):
    service = chat.container.documents
    service.retry.return_value = False
    service.get.return_value = document(status=status)
    await chat.press("docs:retry:1")
    key = {"ready": "already_ready", "processing": "processing", "failed": "retry_closed"}[status]
    assert chat.bot.texts == [t(f"documents.{key}", Lang.VI)]
    assert not chat.container.ingestion_queue.calls


@pytest.mark.parametrize("retry", [True, False])
@pytest.mark.parametrize("hang", [True, False])
async def test_publish_failure_still_reports_processing(
    chat, monkeypatch, retry, hang, log_capture
):
    async def publish(number):
        if hang:
            await asyncio.Event().wait()
        raise RuntimeError("private-file")

    monkeypatch.setattr(documents, "ENQUEUE_TIMEOUT_SECONDS", 0.05)
    chat.container.ingestion_queue.enqueue = AsyncMock(side_effect=publish)
    button = "docs:retry:12" if retry else await chat.confirm_button()
    async with asyncio.timeout(1):
        await chat.press(button)
    assert chat.bot.texts[-1] == t("documents.processing", Lang.VI)
    assert "documents.enqueue_failed" in log_capture.text and "private-file" not in log_capture.text
