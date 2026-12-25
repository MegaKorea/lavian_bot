"""Who may use the bot, and private conversations (REQ-001: AC-1 to AC-9, AC-16 to AC-18, AC-29).

Every message starts with ``harness.marker``: the `harness` fixture checks after each test that
neither it nor its beginning or end was logged (AC-18).
"""

import asyncio
import logging
import time
from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from lavian.agent.runner import AgentRunner
from lavian.agent.tools.built_in import BUILT_IN_TOOL_NAMES
from lavian.core.logging import configure_logging
from lavian.i18n.translate import t, welcome_text
from lavian.i18n.types import Lang
from lavian.identity.types import NAME_LIMIT, EmployeeStatus, Role
from lavian.llm.gateway import LLMUnavailable
from lavian.memory.long_term.service import MemoryService
from tests.acceptance.harness import log_marker_scan

pytestmark = pytest.mark.db

VI = Lang.VI
MINUTE = timedelta(minutes=1)
NAME = "Trần Bảo Châu"
NEW_NAME = "Phạm Quỳnh Giao"
EMPLOYEE_COMMANDS = {"/start", "/help", "/new", "/memory", "/forget", "/lang"}
AI_BUSY = t("ai_busy", VI)
BLOCKED = t("blocked", VI)


def not_approved(user, lang=VI):
    return t("not_approved", lang, telegram_id=user.id)


def whois(name, department, role, status=EmployeeStatus.ACTIVE):
    return t(
        "admin.whois.done", VI, name=name, dept=department, role=role.value, status=status.value
    )


def events(log_capture, event, **fields):
    """Return the log records of this event that have these fields."""
    return [
        record
        for record in log_capture.records
        if record["event"] == event and fields.items() <= record.items()
    ]


# Identity and access


async def test_ac1_stranger_gets_fixed_notice_without_ai_or_storage(harness):
    stranger = harness.new_user()
    text = f"{harness.marker} Cho tôi xem doanh thu"
    assert await harness.say(stranger, text) == [not_approved(stranger)]
    # A6: one fixed notice per minute, but /start is always answered.
    assert await harness.say(stranger, text) == []
    assert (await harness.principal(stranger)).status is None
    assert await harness.say(stranger, "/start") == [not_approved(stranger)]
    assert (await harness.principal(stranger)).status == EmployeeStatus.PENDING
    assert await harness.say(stranger, text) == []
    await harness.advance(MINUTE)
    assert await harness.say(stranger, text) == [not_approved(stranger)]

    assert harness.llm.calls == [] and harness.queue.calls == []
    assert harness.marker not in await harness.redis_keys.content()


async def test_ac2_approved_employee_is_greeted_by_name(harness):
    newcomer = harness.new_user("Chau")
    harness.markers.append(NAME)
    assert await harness.say(newcomer, "/start") == [not_approved(newcomer)]
    (request,) = harness.replies(harness.admin)
    assert str(newcomer.id) in request and "Chau" in request

    before = len(harness.bot.sent)
    (confirmation,) = await harness.say(
        harness.admin, f"/approve {newcomer.id}; {NAME}; Kế toán; manager"
    )
    assert NAME in confirmation
    assert harness.replies(newcomer, before) == [t("activated", VI, full_name=NAME)]
    person = await harness.principal(newcomer)
    assert (person.full_name, person.department, person.role, person.status) == (
        NAME,
        "Kế toán",
        Role.MANAGER,
        EmployeeStatus.ACTIVE,
    )

    for answer in (f"{harness.marker} Một", f"{harness.marker} Hai"):
        harness.llm.add(answer)
    first = await harness.say(newcomer, f"{harness.marker} Chào bot")
    assert first == [f"{welcome_text(NAME, VI)}\n\n{harness.marker} Một"]
    assert await harness.say(newcomer, f"{harness.marker} Hỏi tiếp") == [f"{harness.marker} Hai"]
    assert f"full_name: {NAME}" in harness.system_prompt()


async def test_ac3_blocked_employee_is_refused_at_once(harness, active_employee):
    employee = await active_employee()
    question = f"{harness.marker} Câu hỏi"
    assert len(await harness.say(employee, question)) == 1
    calls = len(harness.llm.calls)

    assert await harness.say(harness.admin, f"/block {employee.id}") == [
        t("admin.block.done", VI, telegram_id=employee.id)
    ]
    assert await harness.say(employee, question) == [BLOCKED]
    # A6: the notice is sent once per minute, for commands too.
    assert await harness.say(employee, question) == []
    assert await harness.say(employee, "/start") == []
    await harness.advance(MINUTE)
    assert await harness.say(employee, "/start") == [BLOCKED]
    assert len(harness.llm.calls) == calls
    assert harness.marker not in str(
        await harness.container.sessions.load((await harness.principal(employee)).employee_id)
    )


@pytest.mark.parametrize("role", Role)
async def test_ac4_whois_returns_current_profile(harness, active_employee, role):
    employee = await active_employee(NAME, department="Kho vận", role=role)
    query = f"/whois {employee.id}"
    assert await harness.say(harness.admin, query) == [whois(NAME, "Kho vận", role)]

    new_role = Role.EMPLOYEE if role == Role.DIRECTOR else Role.DIRECTOR
    await harness.say(harness.admin, f"/setrole {employee.id} {new_role}")
    await harness.say(harness.admin, f"/setdept {employee.id}; Nhân sự")
    assert await harness.say(harness.admin, query) == [whois(NAME, "Nhân sự", new_role)]
    person = await harness.principal(employee)
    assert (person.full_name, person.department, person.role) == (NAME, "Nhân sự", new_role)


# Conversation


@pytest.mark.parametrize(
    "question",
    ["Lãi kép là gì?", "What is compound interest?", "Apa itu bunga majemuk?"],
    ids=list(Lang),
)
async def test_ac5_question_is_answered_after_typing(
    harness, active_employee, log_capture, question
):
    employee = await active_employee()
    question = f"{harness.marker} {question}"
    typing = []
    started = time.perf_counter()
    harness.bot.actions.side_effect = lambda **action: typing.append(
        (action["chat_id"], time.perf_counter() - started, len(harness.llm.calls))
    )
    harness.llm.add(f"{harness.marker} Trả lời", delay=0.05)
    assert await harness.say(employee, question) == [f"{harness.marker} Trả lời"]

    chat_id, seconds, model_calls = typing[0]
    assert chat_id == employee.id and seconds <= 3 and model_calls == 0
    (record,) = events(log_capture, "chat.reply")
    assert record["first_action_ms"] <= 3000
    assert harness.conversation() == [("user", question)]
    assert "reply in the language that makes up most of the current message" in " ".join(
        harness.system_prompt().split()
    )


async def test_ac6_follow_up_is_sent_with_the_conversation(harness, active_employee):
    employee = await active_employee()
    question = f"{harness.marker} Công thức tính lãi kép là gì?"
    answer = f"{harness.marker} A = P(1 + r)^n"
    follow_up = f"{harness.marker} Cho ví dụ với 100 triệu"
    harness.llm.add(answer)
    await harness.say(employee, question)
    await harness.say(employee, follow_up)
    assert harness.conversation() == [
        ("user", question),
        ("assistant", answer),
        ("user", follow_up),
    ]


async def test_ac7_new_and_silence_end_the_conversation(harness, active_employee):
    assert harness.settings.session_idle_timeout_minutes == 30
    employee = await active_employee()

    async def ask(word):
        await harness.say(employee, f"{harness.marker} {word}")
        return [text.split()[1] for role, text in harness.conversation() if role == "user"]

    assert await ask("Một") == ["Một"]
    assert await harness.say(employee, "/new") == [t("new.done", VI)]
    assert await ask("Hai") == ["Hai"]
    await harness.advance(29 * MINUTE)
    # Still the same conversation, whose timeout now starts again.
    assert await ask("Ba") == ["Hai", "Ba"]
    await harness.advance(29 * MINUTE)
    assert await ask("Bốn") == ["Hai", "Ba", "Bốn"]
    await harness.advance(30 * MINUTE)
    assert await ask("Năm") == ["Năm"]


async def test_ac8_prompt_forbids_inventing_internal_figures(harness, active_employee):
    employee = await active_employee()
    answer = f"{harness.marker} Tôi chưa truy cập được nguồn dữ liệu này."
    harness.llm.add(answer)
    assert await harness.say(employee, f"{harness.marker} Doanh thu tháng 5?") == [answer]
    prompt = " ".join(harness.system_prompt().split())
    assert "[LV-R5]" in prompt
    assert "You are not connected to any internal document, business data" in prompt
    assert "say clearly that you do not have access to that source yet" in prompt
    assert "Never invent or estimate company figures" in prompt
    # The model is offered nothing that could look like a source of company data.
    assert tuple(tool.name for tool in harness.chat_calls[-1].tools) == BUILT_IN_TOOL_NAMES


async def test_ac9_unsupported_input_is_refused_politely(harness, active_employee, log_capture):
    employee = await active_employee()
    for kind in ("sticker", "photo", "document", "voice"):
        replies = await harness.say(employee, harness.marker, kind=kind)
        assert replies == [t("unsupported", VI)], kind

    limit = harness.settings.max_message_chars
    assert limit == 4000
    longest = harness.marker.ljust(limit, "a")
    assert await harness.say(employee, longest + "a") == [t("too_long", VI, max=limit)]
    assert harness.llm.calls == []
    assert len(await harness.say(employee, longest)) == 1
    assert harness.conversation() == [("user", longest)]
    assert not [record for record in log_capture.records if record["level"] == "error"]


# Limits and failures


async def test_ac16_minute_quota(harness, active_employee):
    limit = harness.settings.rate_limit_per_minute
    assert limit == 10
    employee, colleague = await active_employee(), await active_employee()
    question = f"{harness.marker} Câu hỏi"
    for _ in range(limit):
        assert harness.marker in (await harness.say(employee, question))[0]
    reset_at = harness.clock.current + MINUTE
    assert await harness.say(employee, question) == [
        t("rate_limited", VI, limit=limit, window="phút", reset_at=reset_at)
    ]
    # A6: only one notice in each window.
    assert await harness.say(employee, question) == []
    assert len(harness.llm.calls) == limit
    assert harness.marker in (await harness.say(colleague, question))[0]
    await harness.advance(MINUTE)
    assert harness.marker in (await harness.say(employee, question))[0]


async def test_ac16_day_quota(harness, active_employee):
    per_minute, limit = (
        harness.settings.rate_limit_per_minute,
        harness.settings.rate_limit_per_day,
    )
    assert limit == 100
    employee, colleague = await active_employee(), await active_employee()
    question = f"{harness.marker} Câu hỏi"
    for number in range(limit):
        if number and number % per_minute == 0:
            await harness.advance(MINUTE)
        assert harness.marker in (await harness.say(employee, question))[0]
    await harness.advance(MINUTE)
    midnight = harness.clock.current.replace(hour=0, minute=0) + timedelta(days=1)
    assert await harness.say(employee, question) == [
        t("rate_limited", VI, limit=limit, window="ngày", reset_at=midnight)
    ]
    assert await harness.say(employee, question) == []
    assert len(harness.llm.calls) == limit
    assert harness.marker in (await harness.say(colleague, question))[0]
    await harness.advance(midnight - harness.clock.current)
    assert harness.marker in (await harness.say(employee, question))[0]


async def test_ac16_start_of_a_stranger_is_limited(harness, log_capture):
    limit = harness.settings.start_rate_limit_per_minute
    assert limit == 5
    stranger, other = harness.new_user(), harness.new_user()
    for _ in range(limit):
        assert await harness.say(stranger, "/start") == [not_approved(stranger)]
    assert await harness.say(stranger, "/start") == []
    assert events(
        log_capture,
        "update.rejected",
        reason="start_rate_limited",
        telegram_user_id=stranger.id,
    )
    assert await harness.say(other, "/start") == [not_approved(other)]
    await harness.advance(MINUTE)
    assert await harness.say(stranger, "/start") == [not_approved(stranger)]


@pytest.mark.parametrize("failure", ["timeout", "provider_error", "no_answer"])
async def test_ac17_ai_failure_keeps_the_message(harness, active_employee, failure):
    assert harness.settings.llm_timeout_seconds == 30
    employee = await active_employee()
    profile = await harness.principal(employee)
    question = f"{harness.marker} Câu bị lỗi"
    earliest = 0
    if failure == "no_answer":
        # The gateway's own timeout failed as well, so the handler has to give up.
        earliest = harness.settings.llm_timeout_seconds = 1
        harness.llm.add("too late", delay=60)
    else:
        harness.llm.add(LLMUnavailable(failure))
    # Keep the real memory query but open its transaction before timing the AI.
    # A remote connection checkout can consume the whole one-second test deadline.
    runner = harness.container.agent_runner
    async with harness.container.engine.begin() as connection:
        memory = MemoryService(async_sessionmaker(connection), harness.settings)
        await memory.relevant_for(profile.employee_id, question, harness.settings.memory_max_items)
        harness.container.agent_runner = AgentRunner(harness.llm, memory, harness.settings)
        started = time.perf_counter()
        async with asyncio.timeout(10):
            assert await harness.say(employee, question) == [AI_BUSY]
        assert earliest * 0.9 <= time.perf_counter() - started <= earliest + 3
        assert len(harness.chat_calls) == 1
    harness.container.agent_runner = runner
    harness.settings.llm_timeout_seconds = 30
    retry = f"{harness.marker} Thử lại"
    assert harness.marker in (await harness.say(employee, retry))[0]
    assert harness.conversation() == [("user", question), ("user", retry)]


@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
async def test_ac18_log_has_ids_and_events_but_no_content(
    harness, active_employee, log_capture, level
):
    """The checks of the `harness` fixture after every other test cover their flows as well.

    Here the messages also end with the marker, as a log may hold only their last characters.
    """
    configure_logging(level)
    marker = harness.marker
    stranger, employee = harness.new_user(f"{marker} Tên"), await active_employee()
    await harness.say(stranger, f"{marker} Xin vào {marker}")
    await harness.say(stranger, "/start")
    await harness.say(harness.admin, "/pending")
    await harness.say(harness.admin, f"/approve {stranger.id}; {marker} Tên; {marker} Phòng; admin")
    await harness.say(harness.admin, f"/setdept {stranger.id}; {marker} Bộ phận")
    await harness.say(harness.admin, f"/block {stranger.id}")
    await harness.say(stranger, f"{marker} Bị khoá {marker}")

    await harness.say(employee, f"{marker} Câu hỏi {marker}")
    await harness.say(employee, f"/unknown {marker}")
    await harness.say(employee, marker, kind="photo")
    await harness.say(employee, marker * 400)
    harness.llm.add(LLMUnavailable("provider_error"))
    await harness.say(employee, f"{marker} AI lỗi {marker}")

    async def fail(*_, **__):
        raise RuntimeError(f"{marker} error that quotes {marker}")

    harness.container.sessions.append = fail
    assert await harness.say(employee, f"{marker} Lỗi trong chat {marker}") == [AI_BUSY]
    harness.container.sessions.reset = fail
    assert await harness.say(employee, "/new") == [AI_BUSY]

    employee_id = (await harness.principal(employee)).employee_id
    assert events(log_capture, "chat.reply", employee_id=employee_id)
    assert events(log_capture, "chat.failed", employee_id=employee_id, error_type="RuntimeError")
    assert events(log_capture, "handler.error", telegram_user_id=employee.id)
    reasons = {record.get("reason") for record in events(log_capture, "update.rejected")}
    assert {"not_approved", "blocked", "unsupported", "too_long"} <= reasons
    assert events(log_capture, "update.rejected", telegram_user_id=stranger.id)
    # `harness` scans again after the test; here a failure names this flow.
    log_marker_scan(log_capture, harness.markers)
    logging.getLogger("lavian").debug("probe")
    assert bool(events(log_capture, "lib.lavian", level="debug")) == (level == "DEBUG")


# Changing names


async def test_ac29_first_admin_sets_their_own_name(harness):
    admin = harness.admin
    harness.markers.append(NEW_NAME)
    assert await harness.say(admin, "/start") == ["Chào anh/chị!"]
    assert (await harness.say(admin, f"/whois {admin.id}"))[0].startswith("Họ tên: —")
    assert await harness.say(admin, f"/setname {admin.id}; {NEW_NAME}") == [
        t("admin.setname.done", VI, telegram_id=admin.id, full_name=NEW_NAME)
    ]
    assert (await harness.say(admin, f"/whois {admin.id}"))[0].startswith(f"Họ tên: {NEW_NAME}")
    assert await harness.say(admin, "/start") == [welcome_text(NEW_NAME, VI)]


@pytest.mark.parametrize("status", [EmployeeStatus.ACTIVE, EmployeeStatus.BLOCKED])
async def test_ac29_admin_renames_employee(harness, active_employee, status):
    employee = await active_employee(NAME)
    harness.markers.append(NEW_NAME)
    if status == EmployeeStatus.BLOCKED:
        await harness.say(harness.admin, f"/block {employee.id}")
    await harness.say(harness.admin, f"/setname {employee.id};  {NEW_NAME} ")
    assert await harness.say(harness.admin, f"/whois {employee.id}") == [
        whois(NEW_NAME, "Kinh doanh", Role.EMPLOYEE, status)
    ]
    if status == EmployeeStatus.BLOCKED:
        await harness.say(harness.admin, f"/unblock {employee.id}")
    assert await harness.say(employee, "/start") == [welcome_text(NEW_NAME, VI)]
    await harness.say(employee, f"{harness.marker} Tôi tên gì?")
    assert f"full_name: {NEW_NAME}" in harness.system_prompt()


async def test_ac29_employee_cannot_rename_anyone(harness, active_employee):
    harness.markers.append(NEW_NAME)
    employee, colleague = await active_employee(NAME), await active_employee(NAME)
    for target in (employee, colleague):
        (reply,) = await harness.say(employee, f"/setname {target.id}; {NEW_NAME}")
        header, *commands = reply.splitlines()
        assert header == t("unknown_command", VI)
        assert {line.split()[0] for line in commands} == EMPLOYEE_COMMANDS
        assert (await harness.identity.get_principal(target.id, fresh=True)).full_name == NAME


@pytest.mark.parametrize(
    "arguments",
    ["", "{id}", f"{{id}} {NEW_NAME}", f"abc; {NEW_NAME}", "{id};  ", "{id}; " + "Ạ" * 129],
    ids=["nothing", "only-id", "no-semicolon", "bad-id", "blank-name", "129-characters"],
)
async def test_ac29_invalid_name_changes_nothing(harness, active_employee, arguments):
    assert NAME_LIMIT == 128
    harness.markers += [NEW_NAME, "Ạ" * 10]
    employee = await active_employee(NAME)
    command = f"/setname {arguments.format(id=employee.id)}".strip()
    assert await harness.say(harness.admin, command) == [t("admin.setname.usage", VI)]
    assert (await harness.identity.get_principal(employee.id, fresh=True)).full_name == NAME
