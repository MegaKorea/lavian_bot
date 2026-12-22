"""`/memory` and `/forget` with PostgreSQL behind them (AC-11, AC-12, AC-13)."""

import pytest

from lavian.db.models import Employee, EmployeeStatus
from lavian.i18n.translate import t
from lavian.i18n.types import Lang
from lavian.memory.long_term.service import MemoryService
from tests.bot.fakes import USER
from tests.bot.test_chat import OTHER
from tests.bot.test_memory import SESSION, MemoryChat
from tests.db.test_chat_handler import remember

pytestmark = pytest.mark.db


@pytest.fixture
async def chat(settings, fake_redis, db_session_factory):
    async with db_session_factory.begin() as session:
        session.add_all(
            Employee(id=uid, telegram_user_id=user.id, status=EmployeeStatus.ACTIVE)
            for uid, user in ((7, USER), (8, OTHER))
        )
    harness = MemoryChat(settings, fake_redis)
    harness.memory = harness.container.memory = MemoryService(db_session_factory, settings)
    async with harness.app:
        yield harness
    await harness.container.close()


async def test_ac13_deleted_items_are_gone_and_others_kept(chat):
    for word in ("a", "b", "c"):
        await remember(chat.memory, 7, word, SESSION)
    await remember(chat.memory, 8, "other", SESSION)
    ((others,), _) = await chat.memory.list(8)

    shown = await chat.open("/memory")
    gone = [t("memory.item_gone", Lang.VI)]
    assert await chat.press(shown, f"mem:del:{others.id}") == gone
    assert await chat.press(shown, f"mem:del:{10**19 - 1}") == gone
    await chat.press(shown, chat.buttons(shown)["Xoá 1"])
    assert (await chat.memory.list(7))[1] == 2

    assert await chat.confirm(await chat.open("/forget")) == [t("forget.done", Lang.VI)]
    assert (await chat.memory.list(7))[1] == 0
    assert (await chat.memory.list(8))[1] == 1
