"""The `/lang` command: choosing, applying and keeping the display language (AC-20, AC-21)."""

from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from telegram import Update
from telegram.error import BadRequest, NetworkError

from lavian.bot.handlers.language import language_keyboard, parse_choice
from lavian.i18n.translate import t
from lavian.i18n.types import LANG_LABELS, Lang
from lavian.identity import repository
from lavian.identity.service import IdentityService
from lavian.identity.types import PermissionDenied, Principal, Role
from tests.bot.fakes import ACTIVE, BLOCKED, PENDING, STRANGER, USER, TelegramHarness, make_user

VIETNAMESE_USER = make_user(code="vi")
MALFORMED = [
    "lang:",
    "lang:set:",
    "lang:set:fr",
    "lang:set:EN",
    "lang:set:en ",
    "lang:set:en\n",
    "lang:set:en:vi",
    "lang:get:en",
]


def with_edits(harness):
    """Record `editMessageText`, which the shared fake bot does not provide."""
    edits = AsyncMock()
    object.__setattr__(harness.bot, "edit_message_text", edits)
    return edits


@pytest.fixture
def edits(adapter):
    return with_edits(adapter)


async def tap(harness, data, user=VIETNAMESE_USER):
    """Tap an inline button that carries the given callback data."""
    raw = harness.update(user, kind="callback").to_dict()
    raw["callback_query"]["data"] = data
    await harness.app.process_update(Update.de_json(raw, harness.bot))


async def say(harness, text):
    """Send a message and return the replies to it."""
    before = len(harness.bot.texts)
    await harness.dispatch(VIETNAMESE_USER, text)
    return harness.bot.texts[before:]


def buttons(markup):
    return [(button.text, button.callback_data) for row in markup.inline_keyboard for button in row]


@pytest.fixture
def stored_identity(monkeypatch, fake_redis):
    """The real service and its cache, over one employee kept in memory instead of PostgreSQL."""
    rows = {USER.id: replace(ACTIVE, telegram_language_code="vi")}

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        def begin(self):
            return self

    async def read_profile(session, uid):
        return rows[uid]

    async def prefer_language(session, principal, lang):
        rows[principal.telegram_user_id] = replace(
            rows[principal.telegram_user_id], preferred_language=lang
        )
        return True

    monkeypatch.setattr(repository, "read_profile", read_profile)
    monkeypatch.setattr(repository, "prefer_language", prefer_language)
    return IdentityService(Session, fake_redis)


@pytest.mark.parametrize("selected", [None, *Lang])
def test_keyboard_marks_only_the_selected_language(selected):
    assert buttons(language_keyboard(selected)) == [
        (f"✓ {label}" if lang == selected else label, f"lang:set:{lang}")
        for lang, label in LANG_LABELS.items()
    ]


@pytest.mark.parametrize("lang", Lang)
def test_parse_choice_accepts_every_button(lang):
    assert parse_choice(f"lang:set:{lang}") is lang


@pytest.mark.parametrize("data", [None, "", "xlang:set:en", *MALFORMED])
def test_parse_choice_rejects_anything_else(data):
    assert parse_choice(data) is None


@pytest.mark.parametrize(
    ("preferred", "display"), [(None, Lang.VI), (Lang.EN, Lang.EN), (Lang.ID, Lang.ID)]
)
async def test_ac21_lang_shows_three_choices(adapter, preferred, display):
    adapter.identity.get_principal.return_value = replace(ACTIVE, preferred_language=preferred)
    await adapter.dispatch(VIETNAMESE_USER, "/lang")
    sent = adapter.bot.messages.await_args.kwargs
    assert adapter.bot.texts == [t("lang.prompt", display)]
    assert sent["chat_id"] == USER.id
    labels = [text for text, _ in buttons(sent["reply_markup"])]
    assert [label.removeprefix("✓ ") for label in labels] == list(LANG_LABELS.values())
    assert [label for label in labels if label.startswith("✓")] == (
        [f"✓ {LANG_LABELS[preferred]}"] if preferred else []
    )


@pytest.mark.parametrize("lang", Lang)
async def test_ac21_choice_is_saved_and_confirmed_in_new_language(
    adapter, edits, log_capture, lang
):
    await tap(adapter, f"lang:set:{lang}")
    adapter.identity.set_preferred_language.assert_awaited_once_with(ACTIVE, lang)
    edits.assert_awaited_once()
    assert edits.await_args.args == (t("lang.set", lang),)
    assert edits.await_args.kwargs["chat_id"] == USER.id
    adapter.bot.answers.assert_awaited_once()
    assert not adapter.bot.texts
    (record,) = [r for r in log_capture.records if r["event"] == "user.lang_set"]
    assert (record["employee_id"], record["lang"]) == (ACTIVE.employee_id, lang.value)


async def test_ac21_choose_english_then_fixed_messages_in_english(
    stored_identity, settings, fake_redis, frozen_clock
):
    settings.rate_limit_per_minute = 4
    harness = TelegramHarness(settings, fake_redis, stored_identity)
    edits = with_edits(harness)
    async with harness.app:
        # Fills the profile cache, which the choice must invalidate.
        (before,) = await say(harness, "/help")
        assert before.startswith(t("help.header", Lang.VI))
        await tap(harness, "lang:set:en")
        assert edits.await_args.args == (t("lang.set", Lang.EN),)
        (listing,) = await say(harness, "/help")
        assert listing.startswith(t("help.header", Lang.EN))
        (unknown,) = await say(harness, "/abc")
        assert unknown.startswith(t("unknown_command", Lang.EN))
        assert await say(harness, "/help") == [
            t(
                "rate_limited",
                Lang.EN,
                limit=4,
                window=t("rate_window.minute", Lang.EN),
                reset_at=frozen_clock.current + timedelta(minutes=1),
            )
        ]
    await harness.container.close()


async def check_choice_persists(identity, settings, fake_redis):
    """Choose English, start a new session, then restart the bot with an empty cache."""
    harness = TelegramHarness(settings, fake_redis, identity)
    with_edits(harness)
    async with harness.app:
        await tap(harness, "lang:set:en")
        assert await say(harness, "/new") == [t("new.done", Lang.EN)]
    await fake_redis.delete(f"idn:{USER.id}")
    restarted = TelegramHarness(
        settings, fake_redis, IdentityService(identity.sessions, fake_redis)
    )
    # Update ids start again at 1 in a new harness, and the old ones count as duplicates.
    for key in await fake_redis.keys("tg:upd:*"):
        await fake_redis.delete(key)
    async with restarted.app:
        (listing,) = await say(restarted, "/help")
        assert listing.startswith(t("help.header", Lang.EN))
        await restarted.dispatch(VIETNAMESE_USER, "/lang")
        markup = restarted.bot.messages.await_args.kwargs["reply_markup"]
        assert (f"✓ {LANG_LABELS[Lang.EN]}", "lang:set:en") in buttons(markup)
    await restarted.container.close()


async def test_ac21_choice_persists_across_sessions(stored_identity, settings, fake_redis):
    await check_choice_persists(stored_identity, settings, fake_redis)


@pytest.mark.db
async def test_ac21_choice_persists_in_postgresql(identity, settings, fake_redis):
    admin = await identity.get_principal(11)
    await identity.approve(admin, USER.id, "An", "IT", Role.EMPLOYEE)
    await check_choice_persists(identity, settings, fake_redis)
    stored = await identity.get_principal(USER.id, fresh=True)
    assert stored.preferred_language == Lang.EN


@pytest.mark.parametrize("code", ["vi", "en", "fr", None])
async def test_ac20_lang_choice_overrides_telegram_language_code(adapter, code):
    adapter.identity.get_principal.return_value = replace(ACTIVE, preferred_language=Lang.ID)
    for command, key in (("/lang", "lang.prompt"), ("/help", "help.header")):
        await adapter.dispatch(make_user(code=code), command)
        assert adapter.bot.texts[-1].startswith(t(key, Lang.ID))


@pytest.mark.parametrize("data", MALFORMED)
async def test_lang_callback_malformed_ignored(adapter, edits, data):
    await tap(adapter, data)
    adapter.bot.answers.assert_awaited_once()
    adapter.identity.set_preferred_language.assert_not_called()
    edits.assert_not_called()
    assert not adapter.bot.texts


async def test_callbacks_of_other_features_are_left_alone(adapter, edits):
    await tap(adapter, "other:lang:set:en")
    adapter.identity.set_preferred_language.assert_not_called()
    adapter.bot.answers.assert_not_called()


@pytest.mark.parametrize("principal", [BLOCKED, PENDING, STRANGER, Principal(None, USER.id)])
async def test_lang_callback_from_non_active_rejected_by_gate(adapter, edits, principal):
    adapter.identity.get_principal.return_value = principal
    await tap(adapter, "lang:set:en")
    adapter.bot.answers.assert_awaited_once()
    adapter.identity.set_preferred_language.assert_not_called()
    edits.assert_not_called()


@pytest.mark.parametrize(("principal", "key"), [(BLOCKED, "blocked"), (PENDING, "not_approved")])
async def test_lang_command_needs_an_active_account(adapter, principal, key):
    adapter.identity.get_principal.return_value = principal
    await adapter.dispatch(VIETNAMESE_USER, "/lang")
    assert adapter.bot.texts == [t(key, Lang.VI, telegram_id=USER.id)]


async def test_employee_blocked_after_the_gate_changes_nothing(adapter, edits, log_capture):
    adapter.identity.set_preferred_language.side_effect = PermissionDenied
    await tap(adapter, "lang:set:en")
    adapter.bot.answers.assert_awaited_once()
    edits.assert_not_called()
    assert not adapter.bot.texts and "user.lang_set" not in log_capture.text


async def test_failed_save_is_not_confirmed(adapter, edits):
    adapter.identity.set_preferred_language.side_effect = ConnectionError
    await tap(adapter, "lang:set:en")
    edits.assert_not_called()
    adapter.bot.answers.assert_awaited_once()
    assert adapter.bot.texts == [t("ai_busy", Lang.VI)]


@pytest.mark.parametrize(
    ("error", "replies"),
    [
        ("Message is not modified: same content", []),
        ("Message to edit not found", [t("lang.set", Lang.EN)]),
    ],
)
async def test_picker_that_cannot_be_edited(adapter, edits, error, replies):
    edits.side_effect = BadRequest(error)
    await tap(adapter, "lang:set:en")
    assert adapter.bot.texts == replies
    adapter.bot.answers.assert_awaited_once()


@pytest.mark.parametrize("error", [BadRequest("Query is too old"), NetworkError("offline")])
async def test_failed_acknowledgement_keeps_the_choice(adapter, edits, log_capture, error):
    adapter.bot.answers.side_effect = error
    await tap(adapter, "lang:set:en")
    adapter.identity.set_preferred_language.assert_awaited_once()
    edits.assert_awaited_once()
    assert "bot.callback_answer_failed" in log_capture.text
    assert "handler.error" not in log_capture.text


@pytest.mark.parametrize("lang", Lang)
async def test_help_lists_lang_command(adapter, lang):
    adapter.identity.get_principal.return_value = replace(ACTIVE, preferred_language=lang)
    await adapter.dispatch(USER, "/help")
    (text,) = adapter.bot.texts
    assert f"/lang — {t('cmd.lang.desc', lang)}" in text.splitlines()
