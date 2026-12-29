import asyncio
import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from lavian.bot.document_dialog import Action, Dialog, DialogStore, Step, Upload
from lavian.bot.document_keyboards import dialog_keyboard, parse_dialog_callback
from lavian.bot.document_texts import dialog_text
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.types import Role
from lavian.knowledge.types import Document, DocumentFormat, DocumentScope, DocumentStatus, Scope

TOKEN = "0123456789abcdef"
MAX_ID = 2**63 - 1
DEPTS = {i: f"Team {i}" for i in range(1, 12)}
FILE = Upload(file_id="sample-file", file_format=DocumentFormat.PDF, size=50)
TITLE = "Sample policy"
TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def document(number=1, status=DocumentStatus.READY):
    return Document(
        number,
        TITLE,
        DocumentFormat.PDF,
        Scope(DocumentScope.COMPANY),
        status,
        None,
        False,
        None,
        False,
        datetime(2026, 1, 1, 20, tzinfo=UTC),
    )


def buttons(dialog, lang=Lang.EN):
    keyboard = dialog_keyboard(dialog, TOKEN, DEPTS, lang, TZ)
    result = {}
    for row in keyboard.inline_keyboard:
        for button in row:
            assert len(button.callback_data.encode()) <= 64
            action, token, value = parse_dialog_callback(button.callback_data)
            assert token == TOKEN
            result[action, value] = button.text
    assert (Action.NO, "") in result
    return result


def test_ac5_processing_even_after_ready_blocks_and_failed_alone_does_not():
    assert (
        Dialog.for_upload(TITLE, FILE, [document(), document(2, DocumentStatus.PROCESSING)]) is None
    )
    assert Dialog.for_upload(TITLE, FILE, [document(2, DocumentStatus.FAILED)]).step == Step.SCOPE


@pytest.mark.parametrize("count", [1, 3, 7])
def test_ac5_only_newest_five_visible_replacements_can_be_selected(count):
    matches = [document(MAX_ID - i) for i in range(count)]
    dialog = Dialog.for_upload(TITLE, FILE, matches)
    labels = buttons(dialog)
    assert len(labels) == min(count, 5) + 2
    for doc in matches[:5]:
        assert (
            labels[Action.REPLACE, str(doc.id)] == f"Replace #{doc.id} · 2026-01-02 · Whole company"
        )
    assert dialog.advance(Action.REPLACE, "1", DEPTS) == dialog
    replaced = dialog.advance(Action.REPLACE, str(MAX_ID), DEPTS)
    assert replaced.replaces_id == MAX_ID and replaced.scope is None and replaced.step == Step.SCOPE
    added = dialog.advance(Action.ADD, "", DEPTS)
    assert added.replaces_id is None and added.step == Step.SCOPE


def test_ac1_transition_table_and_invalid_events():
    same = Dialog.for_upload(TITLE, FILE, [document()])
    scope = same.advance(Action.ADD, "", DEPTS)
    pick = scope.advance(Action.SCOPE, "departments", DEPTS)
    confirm = scope.advance(Action.SCOPE, "company", DEPTS)
    assert confirm.scope == Scope(DocumentScope.COMPANY)
    assert confirm.advance(Action.OK, "", DEPTS) is None
    for dialog, step, allowed in [
        (same, Step.SAME_NAME, {Action.ADD, Action.REPLACE}),
        (scope, Step.SCOPE, {Action.SCOPE}),
        (pick, Step.PICK, {Action.PICK, Action.PAGE, Action.DONE}),
        (confirm, Step.CONFIRM, {Action.OK}),
    ]:
        assert dialog.step == step
        assert dialog.advance(Action.NO, "", DEPTS) is None
        for action in set(Action) - allowed - {Action.NO}:
            arg = {
                Action.SCOPE: "company",
                Action.REPLACE: "1",
                Action.PICK: "1",
                Action.PAGE: "2",
            }.get(action, "")
            assert dialog.advance(action, arg, DEPTS) == dialog


def test_ac1_toggle_departments_across_pages_and_change_scope():
    pick = Dialog.for_change(document()).advance(Action.SCOPE, "departments", DEPTS)
    assert pick.advance(Action.DONE, "", DEPTS) == pick
    assert pick.advance(Action.PICK, "12", DEPTS) == pick
    assert pick.advance(Action.PAGE, "3", DEPTS) == pick
    assert (Action.PAGE, "2") in buttons(pick)
    selected = pick.advance(Action.PICK, "1", DEPTS)
    assert selected.advance(Action.PICK, "1", DEPTS) == pick
    other = selected.advance(Action.PAGE, "2", DEPTS)
    assert (Action.PAGE, "1") in buttons(other) and (Action.PICK, "1") not in buttons(other)
    ready = other.advance(Action.PICK, "11", DEPTS).advance(Action.DONE, "", DEPTS)
    assert ready.document_id == 1 and ready.step == Step.CONFIRM
    assert ready.scope.department_ids == (1, 11)
    assert buttons(ready)[Action.OK, ""] == "Save"
    assert "Team 1, Team 11" in dialog_text(ready, DEPTS, Lang.EN)


@pytest.mark.parametrize("lang", Lang)
def test_ac22_all_questions_include_title_and_upload_confirms_provider(lang):
    same = Dialog.for_upload(TITLE, FILE, [document()])
    scope = same.advance(Action.ADD, "", DEPTS)
    pick = scope.advance(Action.SCOPE, "roles", DEPTS)
    assert pick.advance(Action.PICK, "admin", DEPTS) == pick
    assert (Action.PICK, "admin") not in buttons(pick, lang)
    selected = pick.advance(Action.PICK, "director", DEPTS)
    assert selected.advance(Action.PICK, "director", DEPTS) == pick
    ready = selected.advance(Action.DONE, "", DEPTS)
    assert ready.scope.roles == (Role.DIRECTOR,)
    for dialog in (same, scope, pick, scope.advance(Action.SCOPE, "departments", DEPTS), ready):
        assert TITLE in dialog_text(dialog, DEPTS, lang)
        buttons(dialog, lang)
    text = dialog_text(ready, DEPTS, lang)
    assert t("documents.role_director", lang) in text and "AI" in text
    assert t("documents.expired", lang)


@pytest.mark.parametrize(
    "data",
    [
        "doc:ok:abc",
        "doc:ok:" + TOKEN + "0",
        "doc:ok:" + TOKEN + "\n",
        "doc:no:" + TOKEN + ":",
        "doc:pick:" + TOKEN + ":admin",
        "doc:page:" + TOKEN + ":0",
        "doc:pick:" + TOKEN + ":٣",
        "doc:scope:" + TOKEN + ":role",
        "doc:replace:" + TOKEN + ":" + "1" * 20,
        "doc:add:" + TOKEN.upper(),
    ],
)
def test_ac1_invalid_callbacks(data):
    assert parse_dialog_callback(data) is None


async def test_ac1_expiry_refresh_owner_and_cancel(fake_redis, settings, monkeypatch):
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    store = DialogStore(fake_redis, settings)
    dialog = Dialog.for_upload(TITLE, FILE, [document()])
    token = await store.start(1, dialog)
    key = f"doc:1:{token}"
    assert await fake_redis.ttl(key) == 600
    assert await store.click(2, token, Action.ADD, "", DEPTS) is None
    now += 597
    current = await store.click(1, token, Action.REPLACE, "1", DEPTS)
    assert current.replaces_id == 1 and await fake_redis.ttl(key) == 600
    now += 601
    assert await store.click(1, token, Action.SCOPE, "company", DEPTS) is None
    other = await store.start(1, dialog)
    await store.cancel(1, other)
    assert await store.click(1, other, Action.ADD, "", DEPTS) is None


async def test_ac1_only_one_concurrent_confirmation_can_consume_and_failure_can_restore(
    fake_redis, settings
):
    store = DialogStore(fake_redis, settings)
    dialog = Dialog.for_upload(TITLE, FILE, [])
    token = await store.start(1, dialog)
    ready = await store.click(1, token, Action.SCOPE, "company", DEPTS)

    async def confirm():
        return await store.click(1, token, Action.OK, "", DEPTS)

    results = await asyncio.gather(confirm(), confirm())
    assert results.count(ready) == results.count(None) == 1
    assert await confirm() is None
    assert await store.restore(1, token, ready)
    assert not await store.restore(1, token, dialog)
    assert await confirm() == ready
