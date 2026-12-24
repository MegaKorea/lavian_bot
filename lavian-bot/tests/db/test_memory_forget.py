"""Forgetting what came right before the request, against PostgreSQL (AC-14)."""

from uuid import UUID

import pytest

from lavian.core import clock
from lavian.db.models import Employee, EmployeeStatus
from lavian.memory.long_term.forget import PreviousTurnForgetter
from lavian.memory.long_term.service import MemoryService
from lavian.memory.long_term.snapshots import (
    ExtractionSnapshotStore,
    MemoryWriteLock,
    PendingForgetStore,
)
from lavian.memory.long_term.types import LocalizedText, MemoryCategory, MemoryOp, SourceRef
from lavian.memory.short_term import SessionStore, TurnRef

pytestmark = pytest.mark.db

SESSION = UUID(int=1)


def _text(word: str) -> LocalizedText:
    return LocalizedText(f"Câu {word}.", f"Sentence {word}.", f"Kalimat {word}.")


@pytest.fixture
def memory(db_session_factory, settings) -> MemoryService:
    return MemoryService(db_session_factory, settings)


@pytest.fixture
def snapshots(fake_redis, settings) -> ExtractionSnapshotStore:
    return ExtractionSnapshotStore(fake_redis, settings)


@pytest.fixture
def lock(fake_redis, settings) -> MemoryWriteLock:
    lock = MemoryWriteLock(fake_redis, settings)
    lock.wait = 0.15
    return lock


@pytest.fixture
def pending(fake_redis) -> PendingForgetStore:
    return PendingForgetStore(fake_redis)


@pytest.fixture
def forgetter(fake_redis, settings, snapshots, memory, lock, pending) -> PreviousTurnForgetter:
    sessions = SessionStore(fake_redis, settings)
    return PreviousTurnForgetter(sessions, snapshots, memory, lock, pending)


@pytest.fixture
async def owner(db_session_factory) -> int:
    async with db_session_factory.begin() as session:
        employee = Employee(telegram_user_id=1, status=EmployeeStatus.ACTIVE)
        session.add(employee)
        await session.flush()
        return employee.id


async def _apply(memory, owner, word, turn, item_id=None, session=SESSION) -> None:
    op = MemoryOp(
        op="add" if item_id is None else "update",
        id=item_id,
        content=_text(word),
        category=MemoryCategory.WORK,
    )
    result = await memory.apply_ops(owner, [op], SourceRef(session, turn, clock.now()))
    assert result.added + result.updated == 1


async def _contents(memory, owner) -> list[LocalizedText]:
    items, _ = await memory.list(owner)
    return [item.content for item in items]


async def test_ac14_forget_deletes_previous_turn_snapshot_and_items(
    forgetter, memory, snapshots, owner
):
    await _apply(memory, owner, "một", 1)
    await _apply(memory, owner, "hai", 2)
    await snapshots.put(owner, SESSION, 2, "u", "a")
    assert await forgetter.forget(owner, [TurnRef(SESSION, 2)]) == "ack"
    assert await _contents(memory, owner) == [_text("một")]
    assert await snapshots.get(owner, SESSION, 2) is None


async def test_ac14_forget_deletes_the_items_of_every_given_turn(forgetter, memory, owner):
    for turn, word in enumerate(("một", "hai", "ba"), 1):
        await _apply(memory, owner, word, turn)
    turns = [TurnRef(SESSION, 2), TurnRef(SESSION, 3)]
    assert await forgetter.forget(owner, turns) == "ack"
    assert await _contents(memory, owner) == [_text("một")]


async def test_ac14_forget_after_previous_turn_update_deletes_merged_item(forgetter, memory, owner):
    await _apply(memory, owner, "cũ", 1)
    [item] = await memory.relevant_for(owner, "", 1)
    await _apply(memory, owner, "gộp", 2, item.id)
    assert await forgetter.forget(owner, [TurnRef(SESSION, 2)]) == "ack"
    assert await _contents(memory, owner) == []


async def test_ac14_lock_timeout_then_resend_never_false_ack(
    forgetter, memory, lock, pending, owner
):
    await _apply(memory, owner, "một", 1)
    async with lock(owner):
        for turn in (1, 2):
            assert await forgetter.forget(owner, [TurnRef(SESSION, turn)]) == "retry"
            assert await _contents(memory, owner) == [_text("một")]
            assert (SESSION, 1) in await pending.members(owner)
    assert await forgetter.forget(owner, [TurnRef(SESSION, 3)]) == "ack"
    assert await _contents(memory, owner) == []
    assert await pending.members(owner) == []


async def test_ac14_only_the_named_session_is_affected(forgetter, memory, owner):
    """After `/new`, the turns of both sessions have the same numbers."""
    other = UUID(int=2)
    await _apply(memory, owner, "cũ", 1)
    await _apply(memory, owner, "mới", 1, session=other)
    assert await forgetter.forget(owner, [TurnRef(SESSION, 1)]) == "ack"
    assert await _contents(memory, owner) == [_text("mới")]
    assert await forgetter.forget(owner, []) == "ack"
    assert await _contents(memory, owner) == [_text("mới")]
