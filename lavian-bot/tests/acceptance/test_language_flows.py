"""The language of fixed messages and of the prompt (REQ-001: AC-19 to AC-21).

Which language the model then answers in is checked with a real model in `tests/llm_eval`.
"""

import json
from datetime import timedelta

import pytest

from lavian.i18n.translate import t
from lavian.i18n.types import LANG_LABELS, Lang
from lavian.identity.types import Role
from lavian.llm.gateway import LLMUnavailable
from tests.agent.factories import chooses

pytestmark = pytest.mark.db

TELEGRAM_CODES = {Lang.VI: "vi", Lang.EN: "en-US", Lang.ID: "id"}


def languages_in_prompt(harness, call=-1):
    """Return the display language and the requested one, as the model is told."""
    lines = harness.system_prompt(call).splitlines()
    return tuple(
        next(line.removeprefix(name) for line in lines if line.startswith(name))
        for name in ("display_language: ", "session_language: ")
    )


@pytest.mark.parametrize(
    ("code", "lang"),
    [("id", Lang.ID), ("en-GB", Lang.EN), ("ms", Lang.VI), (None, Lang.VI)],
)
async def test_ac20_stranger_is_answered_in_telegram_language(harness, code, lang):
    stranger = harness.new_user(language_code=code)
    waiting = t("not_approved", lang, telegram_id=stranger.id)
    assert await harness.say(stranger, "/start") == [waiting]
    assert await harness.say(stranger, f"{harness.marker} Halo") == [waiting]


async def test_ac19_language_changes_within_a_conversation(harness, active_employee):
    marker = harness.marker
    employee = await active_employee(language_code="id")
    first = f"{marker} Bunga majemuk itu apa?"
    second = f"{marker} Give me an example with 100 million"
    request = f"{marker} jawab pakai bahasa Inggris aja"
    answers = [f"{marker} Bunga atas bunga.", f"{marker} For example"]
    for answer in answers:
        harness.llm.add(answer)

    await harness.say(employee, first)
    assert languages_in_prompt(harness) == ("id", "none")
    await harness.say(employee, second)
    assert languages_in_prompt(harness) == ("id", "none")
    history = [("user", first), ("assistant", answers[0]), ("user", second)]
    assert harness.conversation() == history

    # The model recognises the request. Its next call, which answers, knows the new language.
    history += [("assistant", answers[1]), ("user", request)]
    harness.llm.add(chooses("en"))
    harness.llm.add(f"{marker} Sure")
    assert await harness.say(employee, request) == [f"{marker} Sure"]
    assert languages_in_prompt(harness, -2) == ("id", "none")
    assert harness.conversation(-2) == history
    assert languages_in_prompt(harness) == ("id", "en")
    assert harness.conversation()[: len(history)] == history

    thanks = f"{marker} Terima kasih"
    await harness.say(employee, thanks)
    assert languages_in_prompt(harness) == ("id", "en")
    assert harness.conversation() == [*history, ("assistant", f"{marker} Sure"), ("user", thanks)]

    # Fixed messages keep the display language.
    assert await harness.say(employee, "/new") == [t("new.done", Lang.ID)]
    await harness.say(employee, f"{marker} Halo lagi")
    assert languages_in_prompt(harness) == ("id", "none")


async def test_ac21_chosen_language_applies_to_fixed_messages_and_is_kept(harness, active_employee):
    employee = await active_employee(language_code="id")
    question = f"{harness.marker} Halo"

    async def check_fixed_messages_are_english():
        (commands,) = await harness.say(employee, "/help")
        assert commands.startswith(t("help.header", Lang.EN))
        assert t("cmd.lang.desc", Lang.EN) in commands
        harness.llm.add(LLMUnavailable("timeout"))
        assert await harness.say(employee, question) == [t("ai_busy", Lang.EN)]

    assert await harness.say(employee, "/lang") == [t("lang.prompt", Lang.ID)]
    picker = harness.last_message(employee)
    assert list(picker.buttons) == list(LANG_LABELS.values())
    assert await harness.press(employee, picker.buttons["English"]) == []
    assert (picker.text, picker.buttons) == (t("lang.set", Lang.EN), {})
    await check_fixed_messages_are_english()

    assert await harness.say(employee, "/new") == [t("new.done", Lang.EN)]
    await check_fixed_messages_are_english()

    await harness.advance(timedelta(days=1))
    await harness.restart()
    await check_fixed_messages_are_english()

    limit = harness.settings.rate_limit_per_minute
    replies = [reply for _ in range(limit) for reply in await harness.say(employee, "/help")]
    reset_at = harness.clock.current + timedelta(minutes=1)
    assert replies[-1] == t(
        "rate_limited", Lang.EN, limit=limit, window="minute", reset_at=reset_at
    )


# One function per message of AC-20. Each makes the bot send it and returns it with the
# expected text.


async def not_approved(harness, lang):
    stranger = harness.new_user(language_code=TELEGRAM_CODES[lang])
    replies = await harness.say(stranger, "/start")
    return replies, t("not_approved", lang, telegram_id=stranger.id)


async def activated(harness, lang):
    stranger = harness.new_user(language_code=TELEGRAM_CODES[lang])
    harness.markers.append("Lê Thu Hà")
    await harness.say(stranger, "/start")
    before = len(harness.bot.sent)
    await harness.say(harness.admin, f"/approve {stranger.id}; Lê Thu Hà; Kho; {Role.EMPLOYEE}")
    return harness.replies(stranger, before), t("activated", lang, full_name="Lê Thu Hà")


async def employee_of(harness, lang):
    return await harness.active_employee(language_code=TELEGRAM_CODES[lang])


async def blocked(harness, lang):
    employee = await employee_of(harness, lang)
    await harness.say(harness.admin, f"/block {employee.id}")
    return await harness.say(employee, harness.marker), t("blocked", lang)


async def rate_limited(harness, lang):
    employee = await employee_of(harness, lang)
    limit = harness.settings.rate_limit_per_minute
    for _ in range(limit):
        await harness.say(employee, "/help")
    return await harness.say(employee, "/help"), t(
        "rate_limited",
        lang,
        limit=limit,
        window=t("rate_window.minute", lang),
        reset_at=harness.clock.current + timedelta(minutes=1),
    )


async def unsupported(harness, lang):
    employee = await employee_of(harness, lang)
    return await harness.say(employee, harness.marker, kind="voice"), t("unsupported", lang)


async def too_long(harness, lang):
    limit = harness.settings.max_message_chars
    employee = await employee_of(harness, lang)
    text = harness.marker.ljust(limit + 1, "a")
    return await harness.say(employee, text), t("too_long", lang, max=limit)


async def ai_busy(harness, lang):
    employee = await employee_of(harness, lang)
    harness.llm.add(LLMUnavailable("timeout"))
    return await harness.say(employee, harness.marker), t("ai_busy", lang)


async def check_command_list(harness, lang, message, header):
    """Compare the commands in any order; an employee must not see those of admins."""
    employee = await employee_of(harness, lang)
    names = ("start", "help", "new", "lang", "forget", "memory")
    (reply,) = await harness.say(employee, message)
    first, *commands = reply.splitlines()
    expected = [f"/{name} — {t(f'cmd.{name}.desc', lang)}" for name in names]
    return [first, *sorted(commands)], [t(header, lang), *sorted(expected)]


async def command_list(harness, lang):
    return await check_command_list(harness, lang, "/help", "help.header")


async def unknown_command(harness, lang):
    return await check_command_list(harness, lang, f"/abc {harness.marker}", "unknown_command")


async def empty_memory(harness, lang):
    employee = await employee_of(harness, lang)
    return await harness.say(employee, "/memory"), t("memory.empty", lang)


async def memory_list(harness, lang):
    employee = await employee_of(harness, lang)
    content = {code: f"{harness.marker} {code}" for code in Lang}
    op = {"op": "add", "content": content, "source_language": lang, "category": "work"}
    harness.llm.add(json.dumps({"ops": [op]}), purpose="memory")
    await harness.say(employee, f"{harness.marker} Khu vực của tôi")
    assert await harness.run_extractions() == ["done"]
    replies = await harness.say(employee, "/memory")
    assert list(harness.last_message(employee).buttons) == [
        f"{t('memory.btn_delete', lang)} 1",
        t("memory.btn_delete_all", lang),
    ]
    return replies, f"{t('memory.header', lang)}\n1. {content[lang]}"


async def forget_confirmation(harness, lang):
    employee = await employee_of(harness, lang)
    replies = await harness.say(employee, "/forget")
    assert list(harness.last_message(employee).buttons) == [
        t("forget.btn_yes", lang),
        t("forget.btn_no", lang),
    ]
    return replies, t("forget.confirm", lang)


# Written out, because a text in the wrong language would also be in the catalog.
PHRASES = {
    not_approved: ("đang chờ quản trị viên", "is awaiting approval", "menunggu persetujuan"),
    blocked: ("đã bị khoá", "Account blocked", "Akun diblokir"),
    activated: ("đã được kích hoạt", "account is active", "sudah aktif"),
    rate_limited: ("đã chạm giới hạn 10 tin/phút", "10 messages per minute", "10 pesan per menit"),
    unsupported: ("chỉ hỗ trợ tin nhắn văn bản", "only process text", "hanya bisa memproses"),
    too_long: ("Tin nhắn quá dài", "message exceeds 4000", "Pesan Anda melebihi 4000"),
    ai_busy: ("trợ lý đang bận", "assistant is busy", "asisten sedang sibuk"),
    command_list: ("Xem các lệnh", "Show commands", "Tampilkan perintah"),
    unknown_command: ("không nhận ra lệnh", "Unknown command", "Perintah tidak dikenal"),
    empty_memory: ("chưa ghi nhớ gì", "not remembered anything", "belum mengingat apa pun"),
    memory_list: ("đang nhớ về anh/chị", "What I remember", "yang saya ingat"),
    forget_confirmation: ("Xoá toàn bộ ghi nhớ", "Delete everything", "Hapus semua memori"),
}


@pytest.mark.parametrize("lang", Lang)
@pytest.mark.parametrize("scenario", PHRASES, ids=lambda scenario: scenario.__name__)
async def test_ac20_fixed_message_in_display_language(harness, scenario, lang):
    replies, expected = await scenario(harness, lang)
    assert replies == (expected if isinstance(expected, list) else [expected])
    phrase = dict(zip(Lang, PHRASES[scenario], strict=True))[lang]
    assert phrase in "\n".join(replies)
