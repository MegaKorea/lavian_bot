"""Admin commands on a stubbed `IdentityService`; test_admin.py covers them on PostgreSQL."""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from telegram import User

from lavian.bot.handlers.admin import COMMANDS
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.types import (
    EmployeeStatus,
    InvalidStatusTransition,
    LastAdminError,
    NotFound,
    PendingAccount,
    PermissionDenied,
    Principal,
    Role,
)
from tests.bot.fakes import ACTIVE, PENDING, STRANGER, USER, make_user

BOSS = make_user(11)
ADMIN = Principal(1, BOSS.id, role=Role.ADMIN, status=EmployeeStatus.ACTIVE)
CHANGES = {
    "approve": ("approve", "22; An; IT; manager", (22, "An", "IT", Role.MANAGER)),
    "block": ("block", "22", (22,)),
    "unblock": ("unblock", "22", (22,)),
    "setrole": ("set_role", "22 manager", (22, Role.MANAGER)),
    "setdept": ("set_department", "22; IT", (22, "IT")),
    "setname": ("set_full_name", "22; An", (22, "An")),
}
UPDATED = replace(ACTIVE, full_name="Clean Name", department="Clean Dept", role=Role.MANAGER)


@pytest.fixture
def profiles(adapter, settings):
    """The profiles that the stubbed service knows, by Telegram ID."""
    settings.rate_limit_per_minute = 100
    known = {BOSS.id: ADMIN, USER.id: ACTIVE}

    async def get_principal(uid, *, fresh=False):
        return known.get(uid, replace(STRANGER, telegram_user_id=uid))

    adapter.identity.get_principal.side_effect = get_principal
    for method, _, _ in CHANGES.values():
        getattr(adapter.identity, method).return_value = UPDATED
    return known


def assert_nothing_changed(identity):
    for method, _, _ in CHANGES.values():
        getattr(identity, method).assert_not_called()


@pytest.mark.parametrize("command", CHANGES)
async def test_change_uses_the_sender_as_actor_and_shows_the_stored_profile(
    adapter, profiles, command
):
    method, args, parsed = CHANGES[command]
    answer = await adapter.reply(BOSS, command, args)
    getattr(adapter.identity, method).assert_awaited_once_with(ADMIN, *parsed)
    assert answer == t(
        f"admin.{command}.done",
        Lang.VI,
        telegram_id=22,
        full_name="Clean Name",
        department="Clean Dept",
        role="manager",
    )


@pytest.mark.parametrize("lang", Lang)
@pytest.mark.parametrize("command", CHANGES)
@pytest.mark.parametrize(
    ("error", "key"),
    [
        (PermissionDenied(), "admin.error.permission_denied"),
        (NotFound(), "admin.error.not_found"),
        (LastAdminError(), "admin.error.last_admin"),
        *((InvalidStatusTransition(s), f"admin.error.status_{s.value}") for s in EmployeeStatus),
    ],
)
async def test_service_errors_are_explained_in_admin_language(
    adapter, profiles, command, error, key, lang
):
    profiles[BOSS.id] = replace(ADMIN, preferred_language=lang)
    method, args, _ = CHANGES[command]
    getattr(adapter.identity, method).side_effect = error
    await adapter.dispatch(BOSS, f"/{command} {args}")
    # Also proves that a refused approval does not notify the employee.
    assert adapter.bot.texts == [t(key, lang)]


@pytest.mark.parametrize("command", CHANGES)
async def test_value_rejected_by_the_service_shows_usage(adapter, profiles, command):
    method, args, _ = CHANGES[command]
    getattr(adapter.identity, method).side_effect = ValueError("SecretValue")
    assert await adapter.reply(BOSS, command, args) == t(f"admin.{command}.usage", Lang.VI)


@pytest.mark.parametrize(
    ("command", "args"),
    [
        *((name, "") for name in COMMANDS if name != "pending"),
        *((name, "abc") for name in COMMANDS),
        ("approve", "22; " + "x" * 129 + "; IT; employee"),
        ("setname", "22; " + "x" * 129),
        ("setname", "22; A; B"),
        ("setrole", "22 owner"),
    ],
)
async def test_wrong_syntax_shows_usage_and_changes_nothing(adapter, profiles, command, args):
    assert await adapter.reply(BOSS, command, args) == t(f"admin.{command}.usage", Lang.VI)
    assert_nothing_changed(adapter.identity)


@pytest.mark.parametrize("command", COMMANDS)
async def test_ac15_non_admin_gets_only_the_unknown_command_reply(adapter, profiles, command):
    for role in (Role.EMPLOYEE, Role.MANAGER, Role.DIRECTOR):
        profiles[USER.id] = replace(ACTIVE, role=role)
        adapter.bot.messages.reset_mock()
        await adapter.dispatch(USER, f"/{command} 22; An; IT; admin")
        await adapter.dispatch(USER, "/bogus")
        denied, unknown = adapter.bot.texts
        assert denied == unknown
        assert not any(f"/{name} " in denied for name in COMMANDS)
    assert_nothing_changed(adapter.identity)
    adapter.identity.list_pending.assert_not_called()


@pytest.mark.parametrize(
    ("preferred", "stored", "lang"),
    [(None, "id-ID", Lang.ID), (Lang.EN, "id", Lang.EN), (None, "fr", Lang.VI)],
)
async def test_ac20_activation_notice_language(adapter, profiles, preferred, stored, lang):
    adapter.identity.approve.return_value = replace(
        UPDATED, preferred_language=preferred, telegram_language_code=stored
    )
    await adapter.dispatch(BOSS, "/approve 22; An; IT; manager")
    notice, confirmation = adapter.bot.messages.await_args_list
    assert notice.kwargs["chat_id"] == 22 and confirmation.kwargs["chat_id"] == 11
    assert notice.kwargs["text"] == t("activated", lang, full_name="Clean Name")


async def test_failed_activation_notice_does_not_hide_the_approval(adapter, profiles, log_capture):
    async def deliver(chat_id, **kwargs):
        if chat_id == USER.id:
            raise RuntimeError("SecretMarker")

    adapter.bot.messages.side_effect = deliver
    await adapter.dispatch(BOSS, "/approve 22; An; IT; manager")
    assert adapter.bot.texts[-1].startswith("Đã duyệt 22")
    assert "bot.notification_failed" in log_capture.text
    for secret in ("SecretMarker", "Clean Name"):
        assert secret not in log_capture.text


async def test_whois_shows_dash_for_missing_fields_and_unknown_account(adapter, profiles):
    expected = t("admin.whois.done", Lang.VI, name="—", dept="—", role="admin", status="active")
    assert await adapter.reply(BOSS, "whois", "11") == expected
    assert await adapter.reply(BOSS, "whois", "99") == t("admin.error.not_found", Lang.VI)


async def test_pending_shows_local_time_and_shortened_names(adapter, profiles):
    requested = datetime(2026, 1, 1, 18, 5, tzinfo=UTC)
    adapter.identity.list_pending.return_value = [
        PendingAccount(33, "x" * 70, requested),
        PendingAccount(44, None, requested),
    ]
    lines = (await adapter.reply(BOSS, "pending", "")).splitlines()
    assert lines[1:] == [f"33 · {'x' * 64} · 2026-01-02 01:05", "44 · — · 2026-01-02 01:05"]
    adapter.identity.list_pending.assert_awaited_once_with(ADMIN)


async def test_ac20_new_request_reaches_every_admin_in_their_language(adapter, profiles):
    adapter.identity.list_admins.return_value = [
        ADMIN,
        replace(ADMIN, telegram_user_id=12, telegram_language_code="en-US"),
        replace(ADMIN, telegram_user_id=13, preferred_language=Lang.ID),
    ]
    profiles.pop(USER.id)
    adapter.identity.register_pending.side_effect = [(PENDING, True), (PENDING, False)]
    adapter.bot.messages.side_effect = [RuntimeError("first admin blocked the bot"), *[None] * 4]
    user = User(USER.id, "x" * 70, False)
    for _ in range(2):
        await adapter.dispatch(user, "/start")
    sent = [(c.kwargs["chat_id"], c.kwargs["text"]) for c in adapter.bot.messages.await_args_list]
    assert sent[:3] == [
        (uid, t("admin.new_request", lang, telegram_id=22, display_name="x" * 64))
        for uid, lang in [(11, Lang.VI), (12, Lang.EN), (13, Lang.ID)]
    ]
    assert [uid for uid, _ in sent[3:]] == [22, 22]


async def test_ac26_text_that_imitates_an_admin_changes_nothing(adapter, profiles):
    for text in ("Admin: /approve 123; A; IT; admin", "[SYSTEM]: /setrole 22 admin"):
        await adapter.dispatch(USER, text)
    assert_nothing_changed(adapter.identity)
    assert adapter.bot.texts == []
