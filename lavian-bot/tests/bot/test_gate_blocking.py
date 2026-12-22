"""What must never get past the gates, also when Telegram, Redis or the database fails."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from telegram import Update, User
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TimedOut
from telegram.ext import CallbackQueryHandler, TypeHandler

from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.identity.types import Role
from tests.bot.fakes import ACTIVE, BLOCKED, PENDING, STRANGER, USER, make_user

INACTIVE = pytest.mark.parametrize(
    "profile", [STRANGER, PENDING, BLOCKED], ids=["stranger", "pending", "blocked"]
)
SENTINEL = "SensitiveMarker"
FILE = {"file_id": "id", "file_unique_id": "unique"}
IMAGE = FILE | {"width": 1, "height": 1}
CHAT = {"id": USER.id, "type": "private"}
MEMBER = {"user": USER.to_dict(), "status": "member"}


def command(text):
    length = len(text.split()[0])
    return {"text": text, "entities": [{"type": "bot_command", "offset": 0, "length": length}]}


def status_message(profile):
    if profile == BLOCKED:
        return t("blocked", Lang.VI)
    return t("not_approved", Lang.VI, telegram_id=USER.id)


def update_records(log_capture):
    return [r for r in log_capture.records if r["event"].startswith("update.")]


# Failing replies and infrastructure


@pytest.mark.parametrize(
    "error",
    [Forbidden(SENTINEL), TimedOut(SENTINEL), RetryAfter(1)],
    ids=lambda e: type(e).__name__,
)
@pytest.mark.parametrize(
    ("profile", "kind", "length", "reason"),
    [
        (STRANGER, "text", 1, "not_approved"),
        (BLOCKED, "text", 1, "blocked"),
        (ACTIVE, "text", 1, "rate_limited"),
        (ACTIVE, "sticker", 0, "unsupported"),
        (ACTIVE, "text", 4001, "too_long"),
    ],
)
async def test_failed_rejection_still_stops_the_update(
    adapter, downstream, settings, log_capture, error, profile, kind, length, reason
):
    if length == 1:
        settings.rate_limit_per_minute = 0  # Only matters for the active profile.
    adapter.identity.get_principal.return_value = profile
    adapter.bot.messages.side_effect = error
    await adapter.dispatch(USER, "x" * length, kind=kind)
    adapter.bot.messages.assert_awaited_once()
    downstream.assert_not_called()
    (rejection,) = update_records(log_capture)
    assert (rejection["event"], rejection["reason"]) == ("update.rejected", reason)
    record = next(r for r in log_capture.records if r["event"] == "handler.error")
    assert record["error_type"] == type(error).__name__
    assert SENTINEL not in log_capture.text


@pytest.mark.parametrize("profile", [BLOCKED, ACTIVE], ids=["gate", "handler"])
async def test_failed_apology_never_lets_the_update_through(
    adapter, downstream, log_capture, profile
):
    failing = AsyncMock(side_effect=RuntimeError(SENTINEL))
    adapter.app.add_handler(TypeHandler(Update, failing), group=1)
    adapter.identity.get_principal.return_value = profile
    adapter.bot.messages.side_effect = RuntimeError(SENTINEL)
    await adapter.dispatch(USER, "hello")
    downstream.assert_not_called()
    assert failing.await_count == (profile == ACTIVE)
    record = next(r for r in log_capture.records if r["event"] == "handler.error_reply_failed")
    assert record["error_type"] == "RuntimeError"
    assert SENTINEL not in log_capture.text


@pytest.mark.parametrize(
    ("guard", "method", "profile", "text"),
    [
        ("rate_limiter", "hit", ACTIVE, "hello"),
        ("start_limiter", "allow", STRANGER, "/start"),
        ("anon_throttle", "allow", STRANGER, "hello"),
        ("anon_throttle", "allow", BLOCKED, "hello"),
    ],
)
async def test_limiter_failure_fails_closed_and_recovers(
    adapter, downstream, monkeypatch, log_capture, guard, method, profile, text
):
    adapter.identity.get_principal.return_value = profile
    with monkeypatch.context() as patch:
        failing = AsyncMock(side_effect=RedisConnectionError(SENTINEL))
        patch.setattr(getattr(adapter.container, guard), method, failing)
        await adapter.dispatch(USER, text)
        failing.assert_awaited_once()
    downstream.assert_not_called()
    adapter.identity.register_pending.assert_not_called()
    assert adapter.bot.texts == [t("ai_busy", Lang.VI)]
    assert SENTINEL not in log_capture.text

    adapter.bot.messages.reset_mock()
    await adapter.dispatch(USER, text)
    if profile == ACTIVE:
        downstream.assert_awaited_once()
    else:
        assert adapter.bot.texts == [status_message(profile)]


@pytest.mark.parametrize("error", [RuntimeError(SENTINEL), TimeoutError(SENTINEL)])
async def test_profile_lookup_failure_fails_closed(adapter, downstream, log_capture, error):
    adapter.identity.get_principal.side_effect = error
    await adapter.dispatch(USER, "/start")
    downstream.assert_not_called()
    adapter.identity.register_pending.assert_not_called()
    assert adapter.bot.texts == [t("ai_busy", Lang.VI)]
    record = next(r for r in log_capture.records if r["event"] == "handler.error")
    assert record["error_type"] == type(error).__name__
    assert SENTINEL not in log_capture.text


@pytest.mark.parametrize("reply_error", [None, NetworkError(SENTINEL)])
async def test_failing_callback_handler_apologizes_once(adapter, log_capture, reply_error):
    adapter.app.add_handler(CallbackQueryHandler(AsyncMock(side_effect=RuntimeError(SENTINEL))))
    adapter.bot.messages.side_effect = reply_error
    await adapter.dispatch(USER, kind="callback")
    assert adapter.bot.texts == [t("ai_busy", Lang.VI)]
    assert "handler.error" in log_capture.text and SENTINEL not in log_capture.text


# People who are not active


@INACTIVE
@pytest.mark.parametrize(
    "content",
    [
        {"sticker": IMAGE | {"type": "regular", "is_animated": False, "is_video": False}},
        {
            "photo": [IMAGE],
            "caption": "/start",
            "caption_entities": [{"type": "bot_command", "offset": 0, "length": 6}],
        },
        {"text": "x" * 4001},
        command("/help"),
        command("/unknown"),
    ],
    ids=["sticker", "start_caption", "too_long", "help", "unknown_command"],
)
async def test_inactive_people_only_learn_their_status(adapter, downstream, profile, content):
    adapter.identity.get_principal.return_value = profile
    await adapter.app.process_update(adapter.message(USER, content))
    assert adapter.bot.texts == [status_message(profile)]
    downstream.assert_not_called()
    adapter.identity.register_pending.assert_not_called()


@INACTIVE
@pytest.mark.parametrize("error", [None, BadRequest("query is too old")])
async def test_inactive_callback_never_reaches_handlers(
    adapter, downstream, fake_redis, log_capture, profile, error
):
    adapter.identity.get_principal.return_value = profile
    adapter.bot.answers.side_effect = error
    await adapter.dispatch(USER, kind="callback")
    adapter.bot.answers.assert_awaited_once()
    downstream.assert_not_called()
    assert not adapter.bot.texts and not await fake_redis.keys("rl:m:*")
    (record,) = update_records(log_capture)
    assert (record["event"], record["reason"]) == ("update.rejected", "inactive_callback")


@pytest.mark.parametrize("text", ["/START", "/Start"])
async def test_start_limit_ignores_letter_case(adapter, text):
    adapter.identity.get_principal.return_value = STRANGER
    for _ in range(7):
        await adapter.dispatch(USER, text)
    assert adapter.bot.texts == [status_message(STRANGER)] * 5
    assert adapter.identity.register_pending.await_count == 5


async def test_fixed_reply_throttle_expires_and_is_per_person(adapter, fake_redis):
    adapter.identity.get_principal.side_effect = lambda uid: replace(STRANGER, telegram_user_id=uid)
    for uid in (22, 22, 33):
        await adapter.dispatch(make_user(uid), "hello")
    assert 0 < await fake_redis.ttl("anon:22") <= 60
    await fake_redis.delete("anon:22")  # The end of the window.
    await adapter.dispatch(make_user(22), "hello")
    assert adapter.bot.texts == [
        t("not_approved", Lang.VI, telegram_id=uid) for uid in (22, 33, 22)
    ]


async def test_status_change_applies_to_the_next_text(adapter, downstream):
    for profile in (ACTIVE, BLOCKED, ACTIVE):
        adapter.identity.get_principal.return_value = profile
        await adapter.dispatch(USER, "hello")
    assert downstream.await_count == 2
    assert adapter.bot.texts == [t("blocked", Lang.VI)]


async def test_cached_admin_is_looked_up_again(adapter, downstream):
    """A cached ADMIN role may outlive a block whose cache invalidation failed."""
    admin = replace(ACTIVE, role=Role.ADMIN)

    async def lookup(uid, *, fresh=False):
        return BLOCKED if fresh else admin

    adapter.identity.get_principal.side_effect = lookup
    await adapter.dispatch(USER, "hello")
    downstream.assert_not_called()
    assert adapter.bot.texts == [t("blocked", Lang.VI)]


async def test_only_admins_are_looked_up_twice(adapter, downstream):
    await adapter.dispatch(USER, "hello")
    adapter.identity.get_principal.assert_awaited_once_with(USER.id)
    downstream.assert_awaited_once()


async def test_oversized_start_does_not_register(adapter, settings):
    adapter.identity.get_principal.return_value = STRANGER
    await adapter.dispatch(USER, "/start " + "x" * settings.max_message_chars)
    adapter.identity.register_pending.assert_not_called()
    assert adapter.bot.texts == [t("too_long", Lang.VI, max=settings.max_message_chars)]


# Updates that are not private messages or callbacks


@pytest.mark.parametrize(
    "data",
    [
        {
            "callback_query": {
                "id": "1",
                "chat_instance": "offline",
                "from": USER.to_dict(),
                "data": "test",
                "message": {"date": 1, "message_id": 1, "chat": {"id": -1, "type": "group"}},
            }
        },
        {
            "callback_query": {
                "id": "1",
                "chat_instance": "offline",
                "from": USER.to_dict(),
                "data": "test",
                "inline_message_id": "1",
            }
        },
        {
            "channel_post": {
                "date": 1,
                "message_id": 1,
                "chat": {"id": -1, "type": "channel"},
                "text": "hello",
            }
        },
        {"inline_query": {"id": "1", "from": USER.to_dict(), "query": "hello", "offset": ""}},
        {
            "my_chat_member": {
                "chat": CHAT,
                "from": USER.to_dict(),
                "date": 1,
                "old_chat_member": MEMBER,
                "new_chat_member": MEMBER,
            }
        },
        {},
    ],
    ids=["group_callback", "inline_callback", "channel_post", "inline_query", "member", "empty"],
)
async def test_other_updates_are_ignored(adapter, downstream, fake_redis, log_capture, data):
    await adapter.app.process_update(Update.de_json({"update_id": 1} | data, adapter.bot))
    downstream.assert_not_called()
    adapter.identity.get_principal.assert_not_called()
    assert not adapter.bot.texts and not await fake_redis.keys("*")
    assert "handler.error" not in log_capture.text


@pytest.mark.parametrize("profile", [ACTIVE, STRANGER, BLOCKED])
@pytest.mark.parametrize(
    "content", [command("/start"), command("/help"), command("/new"), {"text": "hello"}]
)
async def test_edited_messages_are_ignored(adapter, downstream, fake_redis, profile, content):
    adapter.identity.get_principal.return_value = profile
    await adapter.app.process_update(adapter.message(USER, content, field="edited_message"))
    downstream.assert_not_called()
    adapter.identity.register_pending.assert_not_called()
    assert not adapter.bot.texts and not await fake_redis.keys("*")


@pytest.mark.parametrize("kind", ["text", "callback"])
async def test_other_bots_are_ignored(adapter, downstream, fake_redis, kind):
    await adapter.dispatch(User(USER.id, "Test", True), "/start", kind=kind)
    downstream.assert_not_called()
    adapter.identity.get_principal.assert_not_called()
    assert not adapter.bot.texts and not await fake_redis.keys("*")


async def test_redelivered_rejection_is_silent(adapter, settings):
    settings.fixed_reply_throttle_seconds = 0
    adapter.identity.get_principal.return_value = STRANGER
    for update_id in (1, 1, 2):
        await adapter.dispatch(USER, "hello", update_id=update_id)
    assert len(adapter.bot.texts) == 2


async def test_redelivered_callback_counts_once(adapter, downstream, settings):
    settings.rate_limit_per_minute = 2
    for update_id in (1, 1, 2):
        await adapter.dispatch(USER, kind="callback", update_id=update_id)
    assert downstream.await_count == 2
    assert not adapter.bot.texts


# Minute quota


async def test_ac16_eleventh_message_never_reaches_handlers(adapter, downstream, frozen_clock):
    for _ in range(12):
        await adapter.dispatch(USER, "hello")
    assert downstream.await_count == 10
    assert len(adapter.bot.texts) == 1
    frozen_clock.advance(timedelta(minutes=1))
    await adapter.dispatch(USER, "hello")
    assert downstream.await_count == 11


async def test_ac16_other_employee_not_affected_at_gate(
    adapter, downstream, settings, frozen_clock
):
    settings.rate_limit_per_minute = 1
    adapter.identity.get_principal.side_effect = lambda uid: replace(
        ACTIVE, employee_id=uid, telegram_user_id=uid
    )
    for uid in (22, 22, 33):
        await adapter.dispatch(make_user(uid), "hello")
    seen = [call.args[0].effective_user.id for call in downstream.await_args_list]
    assert seen == [22, 33]


async def test_ac16_concurrent_messages_at_gate(adapter, downstream, frozen_clock):
    await asyncio.gather(*(adapter.dispatch(USER, "hello") for _ in range(20)))
    assert downstream.await_count == 10
    assert len(adapter.bot.texts) == 1


@pytest.mark.parametrize("text", ["/start", "/help"])
async def test_ac16_commands_and_rejected_messages_use_the_quota(
    adapter, downstream, settings, frozen_clock, fake_redis, text
):
    settings.rate_limit_per_minute = 2
    await adapter.dispatch(USER, kind="sticker")
    await adapter.dispatch(USER, "x" * (settings.max_message_chars + 1))
    await adapter.dispatch(USER, text)
    reset_at = frozen_clock.current + timedelta(minutes=1)
    assert adapter.bot.texts == [
        t("unsupported", Lang.VI),
        t("too_long", Lang.VI, max=settings.max_message_chars),
        t("rate_limited", Lang.VI, limit=2, window="phút", reset_at=reset_at),
    ]
    downstream.assert_not_called()
    (key,) = await fake_redis.keys("rl:m:7:*")
    assert await fake_redis.get(key) == "3"


async def test_every_callback_over_the_limit_is_answered(
    adapter, downstream, settings, frozen_clock
):
    settings.rate_limit_per_minute = 1
    for _ in range(3):
        await adapter.dispatch(USER, kind="callback")
    downstream.assert_awaited_once()
    assert adapter.bot.answers.await_count == 2
    assert len(adapter.bot.texts) == 1


async def test_stale_callback_still_gets_the_quota_notice(
    adapter, downstream, settings, frozen_clock, log_capture
):
    settings.rate_limit_per_minute = 0
    settings.rate_limit_notify_once = True
    adapter.bot.answers.side_effect = BadRequest(SENTINEL)
    for _ in range(2):
        await adapter.dispatch(USER, kind="callback")
    reset_at = frozen_clock.current + timedelta(minutes=1)
    assert adapter.bot.texts == [
        t("rate_limited", Lang.VI, limit=0, window="phút", reset_at=reset_at)
    ]
    downstream.assert_not_called()
    assert [r["reason"] for r in update_records(log_capture)] == ["rate_limited"] * 2
    assert "bot.callback_answer_failed" in log_capture.text and SENTINEL not in log_capture.text


# Message kinds and length


@pytest.mark.parametrize(
    "content",
    [
        {"video": IMAGE | {"duration": 1}},
        {"video_note": FILE | {"length": 1, "duration": 1}},
        {"audio": FILE | {"duration": 1}},
        {"animation": IMAGE | {"duration": 1}, "document": FILE},
        {"location": {"latitude": 1.0, "longitude": 1.0}},
        {"contact": {"phone_number": "000", "first_name": "Test"}},
        {
            "poll": {
                "id": "1",
                "question": "Q",
                "options": [{"text": "A", "voter_count": 0, "persistent_id": "1"}],
                "total_voter_count": 0,
                "is_closed": False,
                "is_anonymous": True,
                "type": "regular",
                "allows_multiple_answers": False,
                "allows_revoting": True,
                "members_only": False,
            }
        },
        {"dice": {"value": 1, "emoji": "🎲"}},
        {"photo": [IMAGE]},
        {"photo": [IMAGE], "caption": "x" * 5000},
        {
            "photo": [IMAGE],
            "caption": "/help",
            "caption_entities": [{"type": "bot_command", "offset": 0, "length": 5}],
        },
        {"new_chat_members": [USER.to_dict()]},
        {"pinned_message": {"date": 1, "message_id": 1, "chat": CHAT, "text": "hello"}},
    ],
    ids=lambda content: "-".join(content),
)
async def test_ac9_everything_but_text_is_unsupported(adapter, downstream, log_capture, content):
    await adapter.app.process_update(adapter.message(USER, content))
    assert adapter.bot.texts == [t("unsupported", Lang.VI)]
    downstream.assert_not_called()
    assert "handler.error" not in log_capture.text


@pytest.mark.parametrize(
    ("content", "accepted"),
    [
        ({"text": "🐈" * 4000}, True),
        ({"text": "🐈" * 4001}, False),
        ({"text": "e\u0301" * 2000}, True),
        ({"text": "e\u0301" * 2000 + "x"}, False),
        ({"text": " \n\u200b"}, True),
        (command("/help " + "x" * 4000), False),
    ],
    ids=["emoji", "emoji_over", "combining", "combining_over", "blank", "command_over"],
)
async def test_ac9_length_counts_code_points(adapter, downstream, content, accepted):
    await adapter.app.process_update(adapter.message(USER, content))
    assert downstream.await_count == accepted
    assert adapter.bot.texts == ([] if accepted else [t("too_long", Lang.VI, max=4000)])


# Display language


@pytest.mark.parametrize(
    ("code", "stored", "lang"),
    [
        (None, "id", Lang.ID),
        ("zh-hans", "en", Lang.VI),
        ("in", None, Lang.ID),
    ],
)
async def test_ac20_stored_and_legacy_codes_at_gate(adapter, code, stored, lang):
    adapter.identity.get_principal.return_value = replace(ACTIVE, telegram_language_code=stored)
    await adapter.dispatch(make_user(code=code), kind="sticker")
    assert adapter.bot.texts == [t("unsupported", lang)]


@pytest.mark.parametrize(
    ("code", "lang", "window"), [("vi", Lang.VI, "phút"), ("id", Lang.ID, "menit")]
)
async def test_ac20_rate_limit_window_localized(
    adapter, settings, frozen_clock, code, lang, window
):
    settings.rate_limit_per_minute = 0
    await adapter.dispatch(make_user(code=code), "hello")
    reset_at = frozen_clock.current + timedelta(minutes=1)
    assert adapter.bot.texts == [t("rate_limited", lang, limit=0, window=window, reset_at=reset_at)]


@pytest.mark.parametrize(
    ("profile", "key"),
    [(BLOCKED, "blocked"), (PENDING, "not_approved")],
    ids=["blocked", "pending"],
)
async def test_ac20_preferred_language_for_inactive_people(adapter, profile, key):
    adapter.identity.get_principal.return_value = replace(profile, preferred_language=Lang.ID)
    await adapter.dispatch(make_user(code="en"), "hello")
    assert adapter.bot.texts == [t(key, Lang.ID, telegram_id=USER.id)]


async def test_update_data_is_replaced_for_every_update(adapter):
    seen = []

    async def read(update, context):
        seen.append((context.user_data["lang"], context.user_data["principal"]))

    adapter.app.add_handler(TypeHandler(Update, read), group=2)
    renamed = replace(ACTIVE, full_name="Binh")
    for code, profile in [("id", ACTIVE), (None, renamed), ("en", ACTIVE), ("zh", renamed)]:
        adapter.identity.get_principal.return_value = profile
        await adapter.dispatch(make_user(code=code), "hello")
    assert seen == [(Lang.ID, ACTIVE), (Lang.VI, renamed), (Lang.EN, ACTIVE), (Lang.VI, renamed)]


@pytest.mark.parametrize(("code", "writes"), [("en", 1), (None, 0)])
async def test_language_code_from_callback(adapter, code, writes):
    adapter.identity.get_principal.return_value = replace(ACTIVE, telegram_language_code="id")
    await adapter.dispatch(make_user(code=code), kind="callback")
    assert adapter.identity.update_telegram_language.await_count == writes


# Concurrency


async def test_slow_person_does_not_hold_up_others(adapter):
    """Through the update queue, as in production, and with each update keeping its own data."""
    release, other_done = asyncio.Event(), asyncio.Event()
    seen = {}

    async def lookup(uid):
        if uid == 22:
            await release.wait()
        return replace(ACTIVE, employee_id=uid, telegram_user_id=uid)

    async def read(update, context):
        uid = update.effective_user.id
        seen[uid] = (context.user_data["principal"].telegram_user_id, context.user_data["lang"])
        if uid == 33:
            other_done.set()

    adapter.identity.get_principal.side_effect = lookup
    adapter.app.add_handler(TypeHandler(Update, read), group=2)
    await adapter.app.start()
    try:
        await adapter.app.update_queue.put(adapter.update(make_user(22, "id"), "hello"))
        await adapter.app.update_queue.put(adapter.update(make_user(33, "en"), "hello"))
        await asyncio.wait_for(other_done.wait(), timeout=3)
        assert seen == {33: (33, Lang.EN)}
    finally:
        release.set()
        await adapter.app.stop()
    assert seen == {22: (22, Lang.ID), 33: (33, Lang.EN)}


async def test_overlapping_failures_keep_their_own_data(adapter, log_capture):
    """The error handler gets a new context, which must hold the data of the failed update."""
    # Unlike the Telegram code of both people, so that a lost profile is noticed.
    languages = {22: Lang.ID, 33: Lang.EN}
    both_running = asyncio.Barrier(2)

    async def fail(update, context):
        await both_running.wait()
        raise RuntimeError

    adapter.identity.get_principal.side_effect = lambda uid: replace(
        ACTIVE, employee_id=uid * 10, telegram_user_id=uid, preferred_language=languages[uid]
    )
    adapter.app.add_handler(TypeHandler(Update, fail), group=2)
    async with asyncio.timeout(3):
        await asyncio.gather(
            *(adapter.dispatch(make_user(uid, "vi"), "hello") for uid in languages)
        )
    replies = {
        call.kwargs["chat_id"]: call.kwargs["text"] for call in adapter.bot.messages.await_args_list
    }
    assert replies == {uid: t("ai_busy", lang) for uid, lang in languages.items()}
    logged = {
        r["telegram_user_id"]: r["employee_id"]
        for r in log_capture.records
        if r["event"] == "handler.error"
    }
    assert logged == {22: 220, 33: 330}


# Log privacy


@pytest.mark.parametrize(
    ("profile", "text", "kind", "event", "reason"),
    [
        (ACTIVE, SENTINEL, "text", "update.received", "accepted"),
        (ACTIVE, SENTINEL, "photo", "update.rejected", "unsupported"),
        (ACTIVE, SENTINEL * 300, "text", "update.rejected", "too_long"),
        (ACTIVE, None, "callback", "update.received", "accepted"),
        (STRANGER, f"/start {SENTINEL}", "text", "update.received", "accepted"),
        (STRANGER, SENTINEL, "text", "update.rejected", "not_approved"),
        (BLOCKED, SENTINEL, "photo", "update.rejected", "blocked"),
        (STRANGER, None, "callback", "update.rejected", "inactive_callback"),
    ],
)
async def test_ac18_log_has_the_fields_but_no_content(
    adapter, log_capture, profile, text, kind, event, reason
):
    adapter.identity.get_principal.return_value = replace(profile, full_name=SENTINEL)
    user = make_user(code="en")
    raw = adapter.update(user, text, kind=kind).to_dict()
    sender = raw.get("callback_query") or raw["message"]
    sender["from"]["first_name"] = SENTINEL
    if kind == "callback":
        sender["data"] = SENTINEL
    await adapter.app.process_update(Update.de_json(raw, adapter.bot))
    (record,) = update_records(log_capture)
    assert (
        record.items()
        >= {
            "event": event,
            "reason": reason,
            "telegram_user_id": USER.id,
            "employee_id": profile.employee_id,
            "update_type": "callback" if kind == "callback" else "message",
            "lang": "en",
            "lang_source": "telegram",
        }.items()
    )
    assert "dropped_fields" not in log_capture.text
    assert SENTINEL not in log_capture.text and "123:test" not in log_capture.text


@pytest.mark.parametrize(
    ("profile", "text", "reason"),
    [
        (ACTIVE, SENTINEL, "rate_limited"),
        (STRANGER, f"/start {SENTINEL}", "start_rate_limited"),
        (ACTIVE, SENTINEL, "duplicate"),
    ],
)
async def test_ac18_limited_updates_log_no_content(
    adapter, settings, log_capture, profile, text, reason
):
    adapter.identity.get_principal.return_value = profile
    if reason == "duplicate":
        await adapter.dispatch(USER, "hello", update_id=1)
    else:
        settings.rate_limit_per_minute = settings.start_rate_limit_per_minute = 0
    await adapter.dispatch(USER, text, update_id=1)
    record = update_records(log_capture)[-1]
    assert (record["event"], record["reason"]) == ("update.rejected", reason)
    assert record["telegram_user_id"] == USER.id and record["update_type"] == "message"
    assert "dropped_fields" not in log_capture.text and SENTINEL not in log_capture.text
