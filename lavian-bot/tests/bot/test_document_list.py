from dataclasses import replace
from unittest.mock import AsyncMock

import pytest

from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.knowledge.access import DocumentAccess
from lavian.knowledge.types import (
    Deletion,
    DocumentLimitReached,
    DocumentScope,
    DocumentStatus,
    ReplacementChanged,
    Scope,
    VisibleDocument,
)
from tests.bot.document_chat import ADMIN, UploadChat
from tests.bot.fakes import ACTIVE, USER
from tests.bot.test_document_dialog import document


@pytest.fixture
async def chat(settings, fake_redis):
    harness = UploadChat(settings, fake_redis)
    harness.container.document_access = AsyncMock(spec=DocumentAccess)
    harness.container.documents.get.return_value = document()
    async with harness.app:
        yield harness
    await harness.container.close()


def buttons(chat):
    markup = chat.bot.messages.await_args.kwargs.get("reply_markup")
    return (
        [button.callback_data for row in markup.inline_keyboard for button in row] if markup else []
    )


async def test_ac6_admin_sees_every_document_and_status(chat):
    docs = [
        replace(document(i, status), title=f"Title {i}", replaces_id=4 if i == 1 else None)
        for i, status in enumerate(DocumentStatus, 1)
    ]
    chat.container.documents.list_all.return_value = (docs, 3)
    await chat.dispatch(USER, "/docs")
    text = chat.bot.texts[-1]
    for doc in docs:
        assert doc.title in text and t(f"documents.status_{doc.status}", Lang.VI) in text
        assert f"docs:open:{doc.id}" in buttons(chat)
    assert "2026-01-02" in text and "Thay #4" in text and "Toàn công ty" in text
    await chat.dispatch(USER, "/help")
    assert "/docs" in chat.bot.texts[-1]


@pytest.mark.parametrize("pending", [True, False])
async def test_ac6_delete_needs_confirmation(chat, pending):
    service = chat.container.documents
    service.get.return_value = replace(document(), replacement_pending=pending)
    service.delete.return_value = Deletion(pending)
    await chat.press("docs:open:1")
    assert "docs:del:1" in buttons(chat)
    await chat.press("docs:del:1")
    assert ("bản thay" in chat.bot.texts[-1].lower()) == pending
    service.delete.assert_not_called()
    await chat.press("docs:delok:1")
    service.delete.assert_awaited_once_with(ADMIN, 1, expected_pending=pending)
    assert ("bản thay" in chat.bot.texts[-1].lower()) == pending
    assert t("documents.remove_message", Lang.VI) in chat.bot.texts[-1]


async def test_ac17_forged_or_outdated_confirmation_does_not_delete(chat):
    service = chat.container.documents
    await chat.press("docs:delok:1")
    service.get.return_value = replace(document(), replacement_pending=True)
    await chat.press("docs:delok:1")
    service.delete.assert_not_called()
    service.delete.return_value = None
    await chat.press("docs:delok:1")
    assert chat.bot.texts[-1] == t("documents.gone", Lang.VI)


async def test_ac14_employee_sees_only_readable_titles(chat):
    chat.identity.get_principal.return_value = ACTIVE
    visible = chat.container.document_access.visible
    visible.return_value = []
    await chat.dispatch(USER, "/docs")
    assert chat.bot.texts == [t("documents.empty", Lang.VI)]
    visible.return_value = [VisibleDocument(4, "Public", document().uploaded_at)]
    await chat.dispatch(USER, "/docs")
    visible.assert_awaited_with(ACTIVE.employee_id)
    assert chat.bot.texts[-1] == "Public" and not buttons(chat)
    for action in ("open", "del", "delok", "scope", "retry"):
        await chat.press(f"docs:{action}:4")
    assert len(chat.bot.texts) == 2 and not chat.container.documents.mock_calls


async def test_ac14_hidden_same_name_changes_nothing_in_docs(chat):
    visible = chat.container.document_access.visible
    visible.return_value = [VisibleDocument(2, "Public", document().uploaded_at)]
    chat.identity.get_principal.return_value = ACTIVE
    await chat.dispatch(USER, "/docs")
    chat.container.documents.list_all.return_value = (
        [replace(document(i), title="Public") for i in (1, 2)],
        2,
    )
    await chat.dispatch(USER, "/docs")
    assert chat.bot.texts == ["Public", "Public"]
    chat.identity.get_principal.return_value = ADMIN
    await chat.dispatch(USER, "/docs")
    assert "#1" in chat.bot.texts[-1] and "#2" in chat.bot.texts[-1]


async def test_ac16_scope_change_from_docs(chat):
    service = chat.container.documents
    await chat.press("docs:scope:1")
    await chat.press(chat.button("scope"))
    service.set_scope.assert_not_called()
    await chat.press(chat.button("ok"))
    service.set_scope.assert_awaited_once_with(ADMIN, 1, Scope(DocumentScope.COMPANY))
    service.create.assert_not_called()
    assert chat.bot.texts[-1] == t("documents.scope_saved", Lang.VI)


@pytest.mark.parametrize("lang", Lang)
async def test_ac22_full_pages_fit_telegram_and_paginate(chat, lang):
    title = "X" * 128
    actor = replace(ACTIVE, preferred_language=lang)
    chat.identity.get_principal.return_value = actor
    chat.container.document_access.visible.return_value = [
        VisibleDocument(i, title, document().uploaded_at) for i in range(1, 22)
    ]
    await chat.dispatch(USER, "/docs")
    text = chat.bot.texts[-1]
    assert text.count(title) == 20 and len(text.encode("utf-16-le")) < 8192
    assert "docs:page:2" in buttons(chat)
    await chat.press("docs:page:2")
    assert chat.bot.texts[-1].count(title) == 1 and "docs:page:1" in buttons(chat)
    chat.identity.get_principal.return_value = replace(ADMIN, preferred_language=lang)
    chat.identity.list_departments.return_value = [(i, "D" * 100) for i in range(1, 6)]
    scope = Scope(DocumentScope.DEPARTMENTS, (1, 2, 3, 4, 5))
    docs = [replace(document(i), title=title, scope=scope) for i in range(1, 11)]
    chat.container.documents.list_all.return_value = (docs, 11)
    await chat.dispatch(USER, "/docs")
    text = chat.bot.texts[-1]
    assert text.count(title) == 10 and "D" * 100 not in text and len(text) < 4096
    assert "docs:page:2" in buttons(chat)
    chat.container.documents.get.return_value = docs[0]
    await chat.press("docs:open:1")
    assert chat.bot.texts[-1].count("D" * 100) == 5


async def test_ac6_retry_only_while_eligible_and_limit_keeps_button(chat):
    service = chat.container.documents
    service.get.return_value = document(status=DocumentStatus.FAILED)
    await chat.press("docs:open:1")
    assert "docs:retry:1" not in buttons(chat)
    service.get.return_value = replace(service.get.return_value, can_retry=True)
    await chat.press("docs:open:1")
    assert "docs:retry:1" in buttons(chat)
    service.retry.side_effect = DocumentLimitReached
    await chat.press("docs:retry:1")
    assert "500" in chat.bot.texts[-1] and not chat.container.ingestion_queue.calls


async def test_docs_disabled(adapter):
    await adapter.dispatch(USER, "/docs")
    assert t("unknown_command", Lang.VI) in adapter.bot.texts[-1]
    await adapter.dispatch(USER, "/help")
    assert "/docs" not in adapter.bot.texts[-1]


async def test_ac6_replacement_arrives_while_waiting_for_lock(chat):
    service = chat.container.documents
    await chat.press("docs:del:1")
    service.get.side_effect = [document(), replace(document(), replacement_pending=True)]
    service.delete.side_effect = ReplacementChanged
    await chat.press("docs:delok:1")
    assert t("documents.also_delete", Lang.VI) in chat.bot.texts[-1]
    assert "docs:delok:1" in buttons(chat)
    service.delete.assert_awaited_once_with(ADMIN, 1, expected_pending=False)


@pytest.mark.parametrize("lang", Lang)
async def test_ac6_supplementary_characters_keep_ten_buttons_together(chat, lang):
    title = "𠀀" * 128
    department = "𠀀" * 100
    chat.identity.get_principal.return_value = replace(ADMIN, preferred_language=lang)
    chat.identity.list_departments.return_value = [(1, department)]
    docs = [
        replace(
            document(2**63 - i),
            title=title,
            scope=Scope(DocumentScope.DEPARTMENTS, (1,)),
            replaces_id=2**62,
        )
        for i in range(1, 11)
    ]
    chat.container.documents.list_all.return_value = (docs, 10)
    await chat.dispatch(USER, "/docs")
    assert len(chat.bot.texts) == 1 and len(buttons(chat)) == 10
    assert chat.bot.texts[0].count(title) == 10
    chat.container.documents.get.return_value = docs[0]
    await chat.press(buttons(chat)[0])
    assert department in chat.bot.texts[-1]
