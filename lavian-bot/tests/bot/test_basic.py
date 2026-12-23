"""The commands that everybody has, and the reply to commands that do not exist."""

from dataclasses import replace
from unittest.mock import AsyncMock

import pytest
from telegram import User

from lavian.bot.handlers.admin import COMMANDS as ADMIN_COMMANDS
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.types import EmployeeStatus, PendingAccount, Role
from tests.bot.fakes import ACTIVE, PENDING, STRANGER, USER, TelegramHarness, make_user

LANGUAGES = [("en-US", Lang.EN), ("id", Lang.ID)]


@pytest.fixture
def stranger(adapter):
    """The adapter, for a sender whom `/start` registers."""
    adapter.identity.get_principal.return_value = STRANGER
    adapter.identity.register_pending.return_value = PENDING, True
    adapter.container.on_pending_registered.clear()
    return adapter


def not_approved(lang=Lang.VI):
    return t("not_approved", lang, telegram_id=USER.id)


async def test_ac1_unknown_user_start_registers_pending_and_shows_id(stranger):
    await stranger.dispatch(USER, "/start")
    stranger.identity.register_pending.assert_awaited_once_with(USER.id, USER.full_name, None)
    assert stranger.bot.texts == [not_approved()]
    assert str(USER.id) in stranger.bot.texts[0]


async def test_ac1_start_reply_not_throttled(stranger, settings):
    assert settings.fixed_reply_throttle_seconds > 0
    assert settings.start_rate_limit_per_minute == 5
    for _ in range(3):
        await stranger.dispatch(USER, "/start")
    assert stranger.bot.texts == [not_approved()] * 3


async def test_pending_hook_called_only_when_created(stranger, frozen_clock):
    hook = AsyncMock()
    stranger.container.on_pending_registered.append(hook)
    user = User(USER.id, "  An\n", False, last_name="Nguyễn\u200b " + "x" * 200)
    await stranger.dispatch(user, "/start")
    name = ("An Nguyễn " + "x" * 200)[:128]
    hook.assert_awaited_once_with(PendingAccount(USER.id, name, frozen_clock.current))

    stranger.identity.register_pending.return_value = PENDING, False
    await stranger.dispatch(user, "/start")
    hook.assert_awaited_once()
    assert len(stranger.bot.texts) == 2


async def test_failing_pending_hook_affects_neither_reply_nor_other_hooks(stranger, log_capture):
    failing, following = AsyncMock(side_effect=RuntimeError("SecretMarker")), AsyncMock()
    stranger.container.on_pending_registered.extend([failing, following])
    await stranger.dispatch(USER, "/start")
    failing.assert_awaited_once()
    following.assert_awaited_once()
    assert stranger.bot.texts == [not_approved()]
    (record,) = [r for r in log_capture.records if r["event"] == "bot.pending_hook_failed"]
    assert record["error_type"] == "RuntimeError"
    assert "SecretMarker" not in log_capture.text


@pytest.mark.parametrize(
    ("status", "text"),
    [(EmployeeStatus.ACTIVE, "Chào anh/chị An!"), (EmployeeStatus.BLOCKED, t("blocked", Lang.VI))],
)
async def test_start_answers_by_the_status_found_when_registering(stranger, status, text):
    """An admin may approve or block the account while its `/start` is processed."""
    stranger.identity.register_pending.return_value = replace(ACTIVE, status=status), False
    await stranger.dispatch(USER, "/start")
    assert stranger.bot.texts == [text]


async def test_active_user_start_greets_by_name(adapter):
    await adapter.dispatch(USER, "/start")
    assert adapter.bot.texts == ["Chào anh/chị An!"]
    adapter.identity.register_pending.assert_not_called()


@pytest.mark.parametrize("code, lang", [(None, Lang.VI), *LANGUAGES])
async def test_ac29_active_user_without_name_start_greeting(adapter, code, lang):
    adapter.identity.get_principal.return_value = replace(ACTIVE, full_name=None)
    await adapter.dispatch(make_user(code=code), "/start")
    assert adapter.bot.texts == [t("welcome.no_name", lang)]
    assert "None" not in adapter.bot.texts[0]


@pytest.mark.parametrize("code, lang", [(None, Lang.VI), *LANGUAGES])
async def test_ac7_new_command_resets_session(adapter, code, lang):
    sessions, snapshots = adapter.container.sessions, adapter.container.snapshots
    old = await sessions.append(ACTIVE.employee_id, "user", "old question")
    other = await sessions.append(8, "user", "of somebody else")
    await snapshots.put(ACTIVE.employee_id, old.session_id, 1, "old question", "answer")

    await adapter.dispatch(make_user(code=code), "/new")

    assert adapter.bot.texts == [t("new.done", lang)]
    current = await sessions.load(ACTIVE.employee_id)
    assert current.messages == [] and current.session_id != old.session_id
    assert await sessions.load(8) == other
    # The worker still has to remember what the ended conversation was about (AC-10).
    assert await snapshots.get(ACTIVE.employee_id, old.session_id, 1) is not None


async def test_new_command_without_session(adapter):
    await adapter.dispatch(USER, "/new")
    assert adapter.bot.texts == [t("new.done", Lang.VI)]


async def test_new_command_does_not_claim_a_failed_reset(adapter, monkeypatch):
    monkeypatch.setattr(adapter.container.sessions, "reset", AsyncMock(side_effect=ConnectionError))
    await adapter.dispatch(USER, "/new")
    assert adapter.bot.texts == [t("ai_busy", Lang.VI)]


@pytest.mark.parametrize("command", ["/new", "/help", "/unknown"])
@pytest.mark.parametrize("principal", [STRANGER, PENDING], ids=["unknown", "pending"])
async def test_ac1_other_commands_need_approval(adapter, principal, command):
    adapter.identity.get_principal.return_value = principal
    await adapter.dispatch(USER, command)
    assert adapter.bot.texts == [not_approved()]


@pytest.mark.parametrize("role", list(Role))
async def test_help_lists_commands_for_role(adapter, role):
    adapter.identity.get_principal.return_value = replace(ACTIVE, role=role)
    await adapter.dispatch(USER, "/help")
    (text,) = adapter.bot.texts
    header, *lines = text.splitlines()
    assert header == t("help.header", Lang.VI)
    for name in ("start", "help", "new"):
        assert f"/{name} — {t(f'cmd.{name}.desc', Lang.VI)}" in lines
    listed = {line.split()[0].removeprefix("/") for line in lines}
    assert listed & set(ADMIN_COMMANDS) == (set(ADMIN_COMMANDS) if role == Role.ADMIN else set())


async def test_unknown_command_lists_commands(adapter):
    await adapter.dispatch(USER, "/abc with arguments")
    (text,) = adapter.bot.texts
    assert text.startswith(t("unknown_command", Lang.VI) + "\n")
    assert "/help" in text and "/new" in text
    assert "/approve" not in text


@pytest.mark.parametrize("command", ["/help", "/new", "/start", "/NEW", "/approve 11"])
async def test_known_command_gets_exactly_one_reply(adapter, command):
    await adapter.dispatch(USER, command)
    assert len(adapter.bot.texts) == 1
    # An employee's `/approve` is answered like an unknown command, but by the admin handler.
    is_unknown = adapter.bot.texts[0].startswith(t("unknown_command", Lang.VI))
    assert is_unknown == command.startswith("/approve")


@pytest.mark.parametrize("suffix", ["@lavian_bot", "@Lavian_Bot"])
async def test_command_with_bot_suffix_recognized(adapter, suffix):
    await adapter.dispatch(USER, "/help" + suffix)
    (text,) = adapter.bot.texts
    assert text.startswith(t("help.header", Lang.VI))


async def test_unknown_command_with_bot_suffix(adapter):
    await adapter.dispatch(USER, "/abc@lavian_bot")
    await adapter.dispatch(USER, "/abc@other_bot")
    (text,) = adapter.bot.texts
    assert text.startswith(t("unknown_command", Lang.VI))


async def test_ac20_start_reply_in_telegram_language_and_code_stored(stranger):
    await stranger.dispatch(make_user(code="id"), "/start")
    stranger.identity.register_pending.assert_awaited_once_with(USER.id, USER.full_name, "id")
    assert stranger.bot.texts == [not_approved(Lang.ID)]


@pytest.mark.db
async def test_ac20_start_language_code_reaches_the_pending_record(identity, settings, fake_redis):
    harness = TelegramHarness(settings, fake_redis, identity, AsyncMock())
    async with harness.app:
        assert await harness.reply(make_user(code="id"), "start", "") == not_approved(Lang.ID)
    await harness.container.close()
    stored = await identity.get_principal(USER.id, fresh=True)
    assert stored.status == EmployeeStatus.PENDING
    assert stored.telegram_language_code == "id"


@pytest.mark.parametrize("code, lang", LANGUAGES)
async def test_ac20_help_and_unknown_command_localized(adapter, code, lang):
    for command, header in (("/help", "help.header"), ("/abc", "unknown_command")):
        adapter.bot.messages.reset_mock()
        await adapter.dispatch(make_user(code=code), command)
        (text,) = adapter.bot.texts
        assert text.startswith(t(header, lang) + "\n")
        assert f"/new — {t('cmd.new.desc', lang)}" in text.splitlines()
