import asyncio
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from telegram import Update
from telegram.ext import CallbackQueryHandler, TypeHandler

from lavian.bot import app as app_module
from lavian.bot.commands import add_command
from lavian.bot.handlers.admin import COMMANDS
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.service import IdentityService
from lavian.identity.types import EmployeeStatus, Principal, Role
from lavian.llm.fake import FakeLLMGateway
from tests.bot.fakes import TelegramHarness, make_user

USER = make_user()
ACTIVE = Principal(7, USER.id, full_name="An", status=EmployeeStatus.ACTIVE)
BLOCKED = replace(ACTIVE, status=EmployeeStatus.BLOCKED)
PENDING = replace(ACTIVE, status=EmployeeStatus.PENDING)


@pytest.fixture
async def adapter(settings, fake_redis):
    identity = AsyncMock(spec=IdentityService)
    identity.get_principal.return_value = ACTIVE
    identity.register_pending.return_value = PENDING, False
    harness = TelegramHarness(settings, fake_redis, identity)
    async with harness.app:
        yield harness
    await harness.container.close()


def unknown(adapter):
    adapter.identity.get_principal.side_effect = lambda uid: Principal(None, uid)


async def test_ac1_unknown_user_text_gets_fixed_reply_no_llm_no_storage(
    adapter, fake_redis, log_capture
):
    unknown(adapter)
    llm = FakeLLMGateway()
    downstream = AsyncMock()
    adapter.container.agent_runner = llm
    adapter.app.add_handler(TypeHandler(Update, downstream), group=2)
    await adapter.dispatch(USER, "SensitiveMarker")
    assert adapter.bot.texts == [t("not_approved", Lang.VI, telegram_id=USER.id)]
    downstream.assert_not_called()
    assert not llm.calls and not await fake_redis.keys("sess:*")
    assert "SensitiveMarker" not in log_capture.text
    assert "not_approved" in log_capture.text
    adapter.identity.register_pending.assert_not_called()


async def test_ac1_unknown_user_start_passes_gate(adapter):
    unknown(adapter)
    await adapter.dispatch(USER, "/start@lavian_bot payload")
    adapter.identity.register_pending.assert_awaited_once_with(USER.id, USER.full_name, None)
    assert str(USER.id) in adapter.bot.texts[0]


async def test_unknown_user_start_skips_g3_minute_limiter(adapter, fake_redis):
    unknown(adapter)
    await adapter.dispatch(USER, "/start")
    assert not await fake_redis.keys("rl:m:*")
    assert not await fake_redis.keys("anon:*")
    assert len(await fake_redis.keys("rl:s:*")) == 1


async def test_start_limited_per_telegram_id(adapter, frozen_clock, log_capture):
    unknown(adapter)
    for _ in range(6):
        await adapter.dispatch(USER, "/start")
    assert len(adapter.bot.texts) == 5
    assert "start_rate_limited" in log_capture.text
    await adapter.dispatch(make_user(33), "/start")
    frozen_clock.advance(timedelta(minutes=1))
    await adapter.dispatch(USER, "/start")
    assert adapter.identity.register_pending.await_count == 7


@pytest.mark.parametrize("text", ["/start_fake", "hello /start", "/start@another_bot"])
async def test_only_real_start_is_exempt(adapter, text):
    unknown(adapter)
    await adapter.dispatch(USER, text)
    adapter.identity.register_pending.assert_not_called()


async def test_command_registry_knows_all_roles(adapter):
    registry = adapter.container.registry
    assert all(registry.knows(cmd) for cmd in (*COMMANDS, "start", "help"))
    assert not registry.knows("bogus")
    assert {info.name for info in registry.visible_for(ACTIVE)} == {"start", "help"}
    assert len(registry.visible_for(replace(ACTIVE, role=Role.ADMIN))) == len(COMMANDS) + 2


async def test_command_registry_descriptions_are_catalog_keys(adapter):
    for info in adapter.container.registry.commands.values():
        assert info.description_key == f"cmd.{info.name}.desc"
        for lang in Lang:
            assert t(info.description_key, lang).strip()


async def test_ac1_fixed_reply_throttled_when_a6_on(adapter):
    unknown(adapter)
    for text in ("A", "B", "/start", "/start"):
        await adapter.dispatch(USER, text)
    assert len(adapter.bot.texts) == 3


async def test_ac1_fixed_reply_every_time_when_a6_off(adapter, settings):
    settings.fixed_reply_throttle_seconds = 0
    adapter.identity.get_principal.return_value = PENDING
    for _ in range(2):
        await adapter.dispatch(USER, "hello")
    assert len(adapter.bot.texts) == 2


async def test_ac3_blocked_user_gets_blocked_message(adapter):
    adapter.identity.get_principal.return_value = BLOCKED
    await adapter.dispatch(USER, "A")
    await adapter.dispatch(USER, "B")
    assert adapter.bot.texts == [t("blocked", Lang.VI)]


async def test_ac3_blocked_user_start_gets_blocked_message(adapter, fake_redis):
    adapter.identity.get_principal.return_value = BLOCKED
    await adapter.dispatch(USER, "/start")
    adapter.identity.register_pending.assert_not_called()
    assert adapter.bot.texts == [t("blocked", Lang.VI)]
    assert not await fake_redis.keys("rl:s:*")


@pytest.mark.parametrize("kind", ["sticker", "photo", "document", "voice"])
async def test_ac9_sticker_photo_document_voice_rejected(adapter, kind):
    await adapter.dispatch(USER, "caption", kind=kind)
    assert adapter.bot.texts == [t("unsupported", Lang.VI)]


async def test_ac9_too_long_text_rejected(adapter, settings):
    limit = settings.max_message_chars
    downstream = AsyncMock()
    adapter.app.add_handler(TypeHandler(Update, downstream), group=2)
    await adapter.dispatch(USER, "x" * limit)
    await adapter.dispatch(USER, "x" * (limit + 1))
    assert adapter.bot.texts == [t("too_long", Lang.VI, max=limit)]
    downstream.assert_awaited_once()


async def test_callback_query_skips_g4(adapter, settings, fake_redis):
    settings.rate_limit_per_minute = 1
    downstream = AsyncMock()
    adapter.app.add_handler(CallbackQueryHandler(downstream))
    await adapter.dispatch(USER, kind="callback")
    downstream.assert_awaited_once()
    assert not adapter.bot.texts
    await adapter.dispatch(USER, kind="callback")
    assert len(adapter.bot.texts) == 1 and adapter.bot.answers.await_count == 1
    downstream.assert_awaited_once()
    assert len(await fake_redis.keys("rl:m:7:*")) == 1


@pytest.mark.parametrize("profile", [BLOCKED, PENDING, Principal(None, USER.id)])
async def test_inactive_callback_only_acknowledged(adapter, profile, fake_redis):
    adapter.identity.get_principal.return_value = profile
    await adapter.dispatch(USER, kind="callback")
    adapter.bot.answers.assert_awaited_once()
    assert not adapter.bot.texts and not await fake_redis.keys("rl:m:*")


@pytest.mark.parametrize(("once", "expected"), [(True, 1), (False, 2)])
async def test_ac16_minute_limit_reply_has_reset_time(
    adapter, settings, frozen_clock, once, expected
):
    settings.rate_limit_per_minute = 1
    settings.rate_limit_notify_once = once
    for _ in range(3):
        await adapter.dispatch(USER, "hello")
    assert len(adapter.bot.texts) == expected
    assert "00:01" in adapter.bot.texts[0]
    frozen_clock.advance(timedelta(minutes=1))
    await adapter.dispatch(USER, "hello")
    assert len(adapter.bot.texts) == expected


async def test_group_chat_ignored(adapter, fake_redis):
    for kind in ("group", "supergroup", "channel"):
        await adapter.dispatch(USER, "/start", chat_type=kind)
    adapter.identity.get_principal.assert_not_called()
    assert not adapter.bot.texts and not await fake_redis.keys("*")


async def test_duplicate_update_processed_once(adapter):
    await asyncio.gather(*(adapter.dispatch(USER, "/help", update_id=42) for _ in range(3)))
    adapter.identity.get_principal.assert_awaited_once()
    adapter.bot.messages.assert_awaited_once()


async def test_handlers_autodiscovered(settings, fake_redis, monkeypatch):
    calls = []
    callback = AsyncMock()

    def register(app, container):
        calls.append("first")
        add_command(app, container.registry, "hello", callback, "cmd.help.desc")

    modules = {
        "last": SimpleNamespace(
            __name__="last", ORDER=9, register=lambda app, container: calls.append("last")
        ),
        "first": SimpleNamespace(__name__="first", ORDER=1, register=register),
    }
    monkeypatch.setattr(
        app_module,
        "pkgutil",
        SimpleNamespace(iter_modules=lambda *args: [SimpleNamespace(name=n) for n in modules]),
    )
    monkeypatch.setattr(app_module, "import_module", modules.__getitem__)
    identity = AsyncMock(spec=IdentityService)
    identity.get_principal.return_value = ACTIVE
    harness = TelegramHarness(settings, fake_redis, identity)
    assert calls == ["first", "last"]
    assert harness.app.concurrent_updates == 64 and harness.container.registry.knows("hello")
    async with harness.app:
        await harness.dispatch(USER, "/hello")
    callback.assert_awaited_once()
    await harness.container.close()


@pytest.mark.parametrize(
    ("code", "lang"),
    [("id", Lang.ID), ("en-US", Lang.EN), ("vi", Lang.VI), ("zh-hans", Lang.VI), (None, Lang.VI)],
)
async def test_ac20_unknown_user_gets_not_approved_in_telegram_language(adapter, code, lang):
    unknown(adapter)
    await adapter.dispatch(make_user(code=code), "hello")
    assert adapter.bot.texts == [t("not_approved", lang, telegram_id=USER.id)]


async def test_ac20_blocked_and_rate_limited_messages_localized(adapter, settings, frozen_clock):
    settings.rate_limit_per_minute = 1
    adapter.identity.get_principal.return_value = BLOCKED
    await adapter.dispatch(make_user(code="id"), "/start")
    adapter.identity.get_principal.return_value = ACTIVE
    await adapter.dispatch(USER, "hello")
    await adapter.dispatch(make_user(code="en-US"), "hello")
    assert adapter.bot.texts == [
        t("blocked", Lang.ID),
        t(
            "rate_limited",
            Lang.EN,
            limit=1,
            window="minute",
            reset_at=frozen_clock.current + timedelta(minutes=1),
        ),
    ]
    adapter.identity.update_telegram_language.assert_not_called()


async def test_ac20_preferred_language_beats_telegram_code(adapter):
    adapter.identity.get_principal.return_value = replace(ACTIVE, preferred_language=Lang.ID)
    await adapter.dispatch(make_user(code="en"), "/start")
    assert adapter.bot.texts == [t("welcome", Lang.ID, full_name="An")]


async def test_ac20_unsupported_and_too_long_localized(adapter, settings):
    user = make_user(code="id")
    await adapter.dispatch(user, kind="sticker")
    await adapter.dispatch(user, "x" * (settings.max_message_chars + 1))
    assert adapter.bot.texts == [
        t("unsupported", Lang.ID),
        t("too_long", Lang.ID, max=settings.max_message_chars),
    ]


async def test_language_code_change_persisted_once(adapter):
    user = make_user(code="en-US")
    await adapter.dispatch(user, "hi")
    adapter.identity.get_principal.return_value = replace(ACTIVE, telegram_language_code="en-US")
    await adapter.dispatch(user, "hi")
    for actor in [BLOCKED, PENDING, Principal(None, USER.id)]:
        adapter.identity.get_principal.return_value = actor
        await adapter.dispatch(user, "hi")
    adapter.identity.update_telegram_language.assert_awaited_once_with(USER.id, "en-US")


async def test_language_write_failure_does_not_stop_command(adapter, log_capture):
    adapter.identity.update_telegram_language.side_effect = RuntimeError("SecretMarker")
    await adapter.dispatch(make_user(code="en-US"), "/start")
    assert adapter.bot.texts == ["Hello, An!"]
    assert (
        "SecretMarker" not in log_capture.text
        and "identity.language_update_failed" in log_capture.text
    )


async def test_concurrent_updates_keep_separate_contexts(adapter):
    entered, release = asyncio.Event(), asyncio.Event()
    seen = []

    async def read(update, context):
        if update.update_id == 1:
            entered.set()
            await release.wait()
        else:
            release.set()
        seen.append((update.update_id, context.user_data["lang"]))

    adapter.app.add_handler(TypeHandler(Update, read), group=2)
    task = asyncio.create_task(adapter.dispatch(make_user(code="id"), "first"))
    await asyncio.wait_for(entered.wait(), timeout=3)
    await adapter.dispatch(make_user(code="en"), "second")
    await asyncio.wait_for(task, timeout=3)
    assert sorted(seen) == [(1, Lang.ID), (2, Lang.EN)]


async def test_gate_failure_never_dispatches_commands(adapter, log_capture):
    adapter.container.deduper.first_time = AsyncMock(side_effect=RuntimeError("SecretMarker"))
    await adapter.dispatch(USER, "/start")
    adapter.identity.get_principal.assert_not_called()
    assert not adapter.bot.texts
    assert "bot.update_failed" in log_capture.text and "SecretMarker" not in log_capture.text


async def test_bot_suffix_and_fallback_have_one_reply(adapter):
    for command in ("/help@lavian_bot", "/unknown", "/start", "/whois 11"):
        adapter.bot.messages.reset_mock()
        await adapter.dispatch(USER, command)
        adapter.bot.messages.assert_awaited_once()
    adapter.bot.messages.reset_mock()
    await adapter.dispatch(USER, "/help@other_bot")
    adapter.bot.messages.assert_not_called()


@pytest.mark.db
async def test_language_region_persists_after_g3_only(identity, settings, fake_redis, monkeypatch):
    settings.rate_limit_per_minute = 2
    await identity.approve(await identity.get_principal(11), 22, "An", "IT", Role.EMPLOYEE)
    write = AsyncMock(wraps=identity.update_telegram_language)
    monkeypatch.setattr(identity, "update_telegram_language", write)
    harness = TelegramHarness(settings, fake_redis, identity)
    async with harness.app:
        for code in ("en-US", "en-US", "id"):
            await harness.dispatch(make_user(code=code), "hello")
    write.assert_awaited_once_with(22, "en-US")
    assert (await identity.get_principal(22)).telegram_language_code == "en-US"
    await harness.container.close()
