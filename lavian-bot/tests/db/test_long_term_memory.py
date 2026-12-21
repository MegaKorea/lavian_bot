"""Queries of long-term memory on the migrated schema (AC-10 to AC-14, AC-23)."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from lavian.core import clock
from lavian.db.models import Employee, EmployeeStatus
from lavian.i18n.types import Lang
from lavian.memory.long_term.repository import MemoryRepository
from lavian.memory.long_term.service import MemoryService
from lavian.memory.long_term.types import (
    ApplyResult,
    LocalizedText,
    MemoryCategory,
    MemoryOp,
    SourceRef,
)

pytestmark = pytest.mark.db

SESSION = UUID("00000000-0000-0000-0000-000000000001")
RETENTION = timedelta(days=90)


def _text(word: str) -> LocalizedText:
    return LocalizedText(f"Câu {word}.", f"Sentence {word}.", f"Kalimat {word}.")


def _add(word: str, source_language: Lang | None = Lang.VI) -> MemoryOp:
    return MemoryOp(
        op="add",
        content=_text(word),
        source_language=source_language,
        category=MemoryCategory.WORK,
    )


def _update(item_id: int, word: str) -> MemoryOp:
    return MemoryOp(
        op="update",
        id=item_id,
        content=_text(word),
        source_language=Lang.ID,
        category=MemoryCategory.PROJECT,
    )


def _delete(item_id: int) -> MemoryOp:
    return MemoryOp(op="delete", id=item_id, category=MemoryCategory.WORK)


@pytest.fixture
def memory(db_session_factory, settings, frozen_clock) -> MemoryService:
    return MemoryService(db_session_factory, settings)


@pytest.fixture
def new_employee(db_session_factory):
    telegram_ids = iter(range(1, 100))

    async def create(status=EmployeeStatus.ACTIVE, blocked_at=None) -> int:
        async with db_session_factory.begin() as session:
            employee = Employee(
                telegram_user_id=next(telegram_ids), status=status, blocked_at=blocked_at
            )
            session.add(employee)
            await session.flush()
            return employee.id

    return create


@pytest.fixture
async def owner(new_employee) -> int:
    return await new_employee()


@pytest.fixture
async def other(new_employee) -> int:
    return await new_employee()


@pytest.fixture
def turn(frozen_clock):
    """Source of a turn of one session; later turns happened later."""
    start = clock.now()
    return lambda number, session=SESSION: SourceRef(
        session, number, start + timedelta(minutes=number)
    )


async def _add_one(memory: MemoryService, owner_id: int, source: SourceRef, word="một") -> int:
    assert await memory.apply_ops(owner_id, [_add(word)], source) == ApplyResult(added=1)
    [item] = await memory.relevant_for(owner_id, "", 1)
    return item.id


async def _words(memory: MemoryService, owner_id: int) -> list[str]:
    items, _ = await memory.list(owner_id, limit=100)
    return [item.content.vi.removeprefix("Câu ").removesuffix(".") for item in items]


async def test_ac23_item_is_stored_with_all_versions_and_source(memory, owner, turn):
    source = turn(1)
    await memory.apply_ops(owner, [_add("một", Lang.ID), _add("hai", None)], source)
    items, total = await memory.list(owner)
    assert total == 2
    # Newest first: the second operation of the same moment has the higher ID.
    assert [(item.content, item.source_language) for item in items] == [
        (_text("hai"), None),
        (_text("một"), Lang.ID),
    ]
    for item in items:
        assert item.category == MemoryCategory.WORK
        assert item.source == source
        assert item.updated_at == clock.now()


async def test_ac10_relevant_for_returns_owner_items_newest_first(
    memory, owner, other, turn, frozen_clock
):
    for word in ("một", "hai", "ba"):
        await _add_one(memory, owner, turn(1), word)
        frozen_clock.advance(timedelta(minutes=1))
        await _add_one(memory, other, turn(1), "khác")
    items = await memory.relevant_for(owner, "query", 2)
    assert [item.content for item in items] == [_text("ba"), _text("hai")]
    # An updated item is the newest again.
    [oldest] = (await memory.list(owner, offset=2))[0]
    await memory.apply_ops(owner, [_update(oldest.id, "mới")], turn(2))
    assert await _words(memory, owner) == ["mới", "ba", "hai"]


async def test_ac11_list_never_returns_other_owner_items(
    memory, owner, other, turn, db_session_factory
):
    foreign_id = await _add_one(memory, owner, turn(1))
    assert await memory.list(other) == ([], 0)
    assert await memory.relevant_for(other, "một", 10) == []
    own_id = await _add_one(memory, other, turn(1), "hai")
    assert await _words(memory, other) == ["hai"]
    async with db_session_factory() as session:
        repository = MemoryRepository(session)
        assert await repository.count(other) == 1
        found = await repository.get_many(other, [foreign_id, own_id, 2**63])
        assert [item.id for item in found] == [own_id]


async def test_ac11_delete_other_owner_item_returns_false(memory, owner, other, turn):
    item_id = await _add_one(memory, owner, turn(1))
    assert not await memory.delete(other, item_id)
    assert await memory.delete_all(other) == 0
    assert await memory.delete_by_source(other, SESSION, 1) == 0
    assert await _words(memory, owner) == ["một"]


async def test_ac11_apply_ops_cannot_update_foreign_id(memory, owner, other, turn):
    item_id = await _add_one(memory, owner, turn(1))
    before = await memory.list(owner)
    ops = [_update(item_id, "lạ"), _delete(item_id)]
    assert await memory.apply_ops(other, ops, turn(2)) == ApplyResult()
    assert await memory.list(owner) == before
    assert await memory.list(other) == ([], 0)


async def test_ac12_list_paginates_10_per_page(memory, owner, turn):
    await memory.apply_ops(owner, [_add(str(number)) for number in range(25)], turn(1))
    pages = [await memory.list(owner, offset=offset) for offset in (0, 10, 20, 30)]
    assert [(len(items), total) for items, total in pages] == [(10, 25), (10, 25), (5, 25), (0, 25)]
    words = [item.content.en for items, _ in pages for item in items]
    assert words == [_text(str(number)).en for number in reversed(range(25))]


async def test_ac13_delete_one_removes_from_list(memory, owner, turn):
    item_id = await _add_one(memory, owner, turn(1), "một")
    await _add_one(memory, owner, turn(2), "hai")
    assert await memory.delete(owner, item_id)
    assert await _words(memory, owner) == ["hai"]
    assert not await memory.delete(owner, item_id)


async def test_ac13_delete_all(memory, owner, other, turn):
    await memory.apply_ops(owner, [_add("một"), _add("hai")], turn(1))
    await _add_one(memory, other, turn(1), "khác")
    assert await memory.delete_all(owner) == 2
    assert await memory.list(owner) == ([], 0)
    assert await memory.delete_all(owner) == 0
    assert await _words(memory, other) == ["khác"]


async def test_ac14_update_retags_source_to_new_turn(memory, owner, turn, frozen_clock):
    item_id = await _add_one(memory, owner, turn(1))
    frozen_clock.advance(timedelta(minutes=5))
    source = turn(1, uuid4())
    # Equally old turns count as newer; so does a later turn of another session.
    for newer in (source, turn(2)):
        result = await memory.apply_ops(owner, [_update(item_id, "hai")], newer)
        assert result == ApplyResult(updated=1)
        [item] = await memory.relevant_for(owner, "", 10)
        assert item.id == item_id
        assert item.source == newer
    assert item.content == _text("hai")
    assert item.source_language == Lang.ID
    assert item.category == MemoryCategory.PROJECT
    assert item.updated_at == clock.now()


async def test_ac14_delete_by_source_removes_item_merged_by_update(memory, owner, turn):
    item_id = await _add_one(memory, owner, turn(1))
    await memory.apply_ops(owner, [_update(item_id, "gộp")], turn(2))
    await _add_one(memory, owner, turn(2, uuid4()), "phiên khác")
    assert await memory.delete_by_source(owner, SESSION, 1) == 0
    assert await memory.delete_by_source(owner, SESSION, 2) == 1
    assert await _words(memory, owner) == ["phiên khác"]


async def test_ac14_out_of_order_update_keeps_newest_source(memory, owner, turn, frozen_clock):
    item_id = await _add_one(memory, owner, turn(1))
    newest = await memory.apply_ops(owner, [_update(item_id, "mới")], turn(3))
    assert newest == ApplyResult(updated=1)
    before = await memory.list(owner)
    frozen_clock.advance(timedelta(minutes=5))
    # The late operation is dropped whole, and the others of its turn still apply.
    late = await memory.apply_ops(owner, [_update(item_id, "cũ"), _add("khác")], turn(2))
    assert late == ApplyResult(added=1)
    items, _ = await memory.list(owner)
    assert items[1:] == before[0]
    assert items[1].source == turn(3)


async def test_out_of_order_delete_keeps_content_of_later_turn(memory, owner, turn):
    item_id = await _add_one(memory, owner, turn(1))
    await memory.apply_ops(owner, [_update(item_id, "mới")], turn(3))
    assert await memory.apply_ops(owner, [_delete(item_id)], turn(2)) == ApplyResult()
    assert await _words(memory, owner) == ["mới"]
    # The turn that wrote the item may delete it.
    assert await memory.apply_ops(owner, [_delete(item_id)], turn(3)) == ApplyResult(deleted=1)
    assert await memory.list(owner) == ([], 0)


async def test_apply_ops_update_of_deleted_item_dropped_not_added(memory, owner, turn):
    item_id = await _add_one(memory, owner, turn(1))
    await memory.delete(owner, item_id)
    ops = [_update(item_id, "hai"), _delete(item_id), _update(2**63, "ba")]
    assert await memory.apply_ops(owner, ops, turn(2)) == ApplyResult()
    assert await memory.list(owner) == ([], 0)


async def test_apply_ops_undoes_everything_when_an_operation_fails(
    memory, owner, turn, monkeypatch
):
    item_id = await _add_one(memory, owner, turn(1))
    before = await memory.list(owner)

    async def fail(*args, **kwargs):
        raise RuntimeError("database error")

    monkeypatch.setattr(MemoryRepository, "delete", fail)
    ops = [_add("hai"), _update(item_id, "ba"), _delete(item_id)]
    with pytest.raises(RuntimeError, match="database error"):
        await memory.apply_ops(owner, ops, turn(2))
    assert await memory.list(owner) == before


async def test_respects_max_items(memory, settings, db_session_factory, owner, other, turn):
    settings.memory_max_items = 2
    limited = MemoryService(db_session_factory, settings)
    ops = [_add("một"), _add("hai"), _add("ba")]
    assert await limited.apply_ops(owner, ops, turn(1)) == ApplyResult(added=2)
    assert await limited.apply_ops(owner, [_add("bốn")], turn(2)) == ApplyResult()
    assert await _words(limited, owner) == ["hai", "một"]
    # The limit is per owner.
    assert await limited.apply_ops(other, [_add("khác")], turn(2)) == ApplyResult(added=1)


async def test_purge_only_blocked_over_90_days(memory, new_employee, turn):
    second = timedelta(seconds=1)
    limit = clock.now() - RETENTION
    ages = {
        "over": limit - second,
        "exact": limit,
        "under": limit + second,
        "unknown": None,
    }
    owners = {
        name: await new_employee(EmployeeStatus.BLOCKED, blocked_at)
        for name, blocked_at in ages.items()
    }
    for owner_id in owners.values():
        await memory.apply_ops(owner_id, [_add("một"), _add("hai")], turn(1))
    assert await memory.purge_blocked(RETENTION) == 2
    totals = {name: (await memory.list(owner_id))[1] for name, owner_id in owners.items()}
    assert totals == {"over": 0, "exact": 2, "under": 2, "unknown": 2}
    assert await memory.purge_blocked(RETENTION) == 0


async def test_purge_skips_unblocked_employee_with_old_blocked_history(memory, new_employee, turn):
    owner_id = await new_employee(EmployeeStatus.ACTIVE, clock.now() - 2 * RETENTION)
    await _add_one(memory, owner_id, turn(1))
    assert await memory.purge_blocked(RETENTION) == 0
    assert await _words(memory, owner_id) == ["một"]
