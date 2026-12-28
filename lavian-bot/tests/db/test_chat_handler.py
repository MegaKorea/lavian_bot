"""The chat handler with PostgreSQL behind it (AC-2, AC-10, AC-11, AC-14; REQ-002 AC-16, AC-17)."""

import asyncio

import pytest
from sqlalchemy import delete, update

from lavian.core import clock
from lavian.db.models import (
    Department,
    Document,
    DocumentFormat,
    DocumentScope,
    DocumentStatus,
    Employee,
    EmployeeStatus,
    Role,
)
from lavian.i18n.translate import t, welcome_text
from lavian.i18n.types import Lang
from lavian.knowledge.access import DocumentAccess
from lavian.memory.long_term.forget import PreviousTurnForgetter
from lavian.memory.long_term.service import MemoryService
from lavian.memory.long_term.types import LocalizedText, MemoryCategory, MemoryOp, SourceRef
from tests.agent.factories import forgets
from tests.agent.test_citations import passage
from tests.bot.fakes import USER
from tests.bot.test_chat import DB_ERROR, HINT, OTHER, Chat
from tests.bot.test_chat_documents import ANSWER_TEXT, QUESTION, SUMMARIZE, SUMMARY, DocumentChat

pytestmark = pytest.mark.db

FORGET = "đừng nhớ điều này nhé"


@pytest.fixture
async def chat(settings, fake_redis):
    harness = Chat(settings, fake_redis)
    async with harness.app:
        yield harness
    await harness.container.close()


@pytest.fixture
async def memory(chat, db_session_factory, settings):
    """Give the harness the real memory service and existing employees 7 and 8."""
    async with db_session_factory.begin() as session:
        session.add_all(
            Employee(id=uid, telegram_user_id=user.id, status=EmployeeStatus.ACTIVE)
            for uid, user in ((7, USER), (8, OTHER))
        )
    chat.memory = MemoryService(db_session_factory, settings)
    services = chat.container
    services.previous_turn_forgetter = PreviousTurnForgetter(
        services.sessions,
        services.snapshots,
        chat.memory,
        services.memory_lock,
        services.pending_forget,
    )
    chat.use_tools(None)
    return chat.memory


async def remember(memory, owner, word, session_id, turn=1):
    op = MemoryOp(
        op="add",
        id=None,
        content=LocalizedText(f"Câu {word}.", f"Sentence {word}.", f"Kalimat {word}."),
        category=MemoryCategory.WORK,
    )
    result = await memory.apply_ops(owner, [op], SourceRef(session_id, turn, clock.now()))
    assert result.added == 1


async def test_ac2_new_employee_is_greeted_once(chat, identity):
    await identity.bootstrap_admins([USER.id])
    chat.container.identity = identity
    hold = chat.llm.hold()
    first, second = chat.start("một"), chat.start("hai")
    await asyncio.sleep(0.3)
    hold.set()
    await asyncio.gather(first, second)
    await chat.say("ba")
    greeting = welcome_text(None, Lang.VI)
    assert [text.startswith(greeting) for text in chat.bot.texts].count(True) == 1
    assert (await identity.get_principal(USER.id)).welcomed


async def test_ac14_forget_through_the_handler(chat, memory):
    await chat.say("một")
    session_id = (await chat.session()).session_id
    await remember(memory, 7, "một", session_id)

    async def fail(*_):
        raise DB_ERROR

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(memory, "delete_by_source", fail)
        (reply,) = await chat.say(FORGET)
    assert reply == f"{t('ai_busy', Lang.VI)}\n\n{t('dont_remember_retry', Lang.VI)}"
    assert (await memory.list(7))[1] == 1
    # The failed target is still recorded, so the next request deletes it before the ACK.
    (reply,) = await chat.say(FORGET)
    assert reply.endswith(t("dont_remember_ack", Lang.VI))
    assert (await memory.list(7))[1] == 0


async def test_ac14_model_request_through_the_handler(chat, memory):
    for turn, word in enumerate(("một", "hai"), 1):
        await chat.say(word)
        await remember(memory, 7, word, (await chat.session()).session_id, turn)
    chat.llm.add(forgets())
    (reply,) = await chat.say(HINT)
    assert reply.endswith(t("dont_remember_ack", Lang.VI))
    items, _ = await memory.list(7)
    assert [item.content.vi for item in items] == ["Câu một."]
    # The answer was written without the deleted item, which the request still showed.
    assert "Câu hai." in chat.prompt(-2)
    assert "Câu một." in chat.prompt() and "Câu hai." not in chat.prompt()


@pytest.mark.parametrize("over_quota", [False, True])
async def test_ac14_forget_after_new_through_the_handler(chat, memory, settings, over_quota):
    await chat.say("một")
    old_session = (await chat.session()).session_id
    await remember(memory, 7, "một", old_session)
    await chat.say("/new")
    if over_quota:
        settings.rate_limit_per_day = 1
    (reply,) = await chat.say(FORGET)
    assert reply.endswith(t("dont_remember_ack", Lang.VI))
    assert len(chat.llm.calls) == (1 if over_quota else 2)
    assert (await memory.list(7))[1] == 0


async def test_ac11_prompt_holds_only_the_memories_of_the_sender(chat, memory):
    session_id = (await chat.session()).session_id
    await remember(memory, 7, "MineMarker", session_id)
    await remember(memory, 8, "OtherMarker", session_id)
    await chat.say("một")
    assert "MineMarker" in chat.prompt() and "OtherMarker" not in chat.prompt()


@pytest.fixture
async def document_chat(settings, fake_redis, db_session_factory):
    """A chat with documents where only the rights come from PostgreSQL; the search is a fake."""
    async with db_session_factory.begin() as session:
        sales, hr = Department(name="Kinh doanh"), Department(name="Nhân sự")
        session.add_all([sales, hr])
        await session.flush()
        session.add(
            Employee(
                id=7,
                telegram_user_id=USER.id,
                status=EmployeeStatus.ACTIVE,
                department_id=sales.id,
            )
        )
    harness = DocumentChat(settings, fake_redis)
    harness.container.document_access = DocumentAccess(db_session_factory)
    harness.sales, harness.hr = sales.id, hr.id
    async with harness.app:
        yield harness
    await harness.container.close()


def ready_document(department_id):
    return Document(
        title="Quy định",
        file_format=DocumentFormat.PDF,
        scope=DocumentScope.DEPARTMENTS,
        department_ids=[department_id],
        status=DocumentStatus.READY,
        responsible_id=7,
    )


@pytest.mark.parametrize("change", ["none", "deleted", "replaced", "narrowed", "moved"])
async def test_ac17_conversation_follows_the_document(document_chat, db_session_factory, change):
    chat = document_chat
    async with db_session_factory.begin() as session:
        document = ready_document(chat.sales)
        session.add(document)
        await session.flush()
        document_id = document.id
    await chat.say_general("chào", "Chào anh An")
    await chat.ask(QUESTION, passage(1, document_id))
    await chat.say_general(SUMMARIZE, SUMMARY)

    async with db_session_factory.begin() as session:
        this_document = Document.id == document_id
        if change in ("deleted", "replaced"):
            await session.execute(delete(Document).where(this_document))
        if change == "replaced":
            session.add(ready_document(chat.sales))
        elif change == "narrowed":
            values = {
                "scope": DocumentScope.ROLES,
                "department_ids": [],
                "roles": [Role.DIRECTOR],
            }
            await session.execute(update(Document).where(this_document).values(**values))
        elif change == "moved":
            await session.execute(
                update(Employee).where(Employee.id == 7).values(department_id=chat.hr)
            )
    await chat.say_general("cảm ơn", "Không có gì")

    based_on_document = [QUESTION, ANSWER_TEXT, SUMMARIZE, SUMMARY]
    kept = based_on_document if change == "none" else []
    expected = ["chào", "Chào anh An", *kept, "cảm ơn"]
    assert [message.content for message in chat.llm.calls[-1].messages[1:]] == expected
    assert await chat.contents() == [*expected, "Không có gì"]
