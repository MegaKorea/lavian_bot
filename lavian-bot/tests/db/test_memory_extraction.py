"""Extraction against PostgreSQL, also from several connections at once (AC-10, AC-14)."""

import asyncio
import json
from datetime import timedelta
from uuid import UUID

import pytest
from alembic import command

from lavian.core import clock
from lavian.db.engine import create_engine, create_session_factory
from lavian.db.models import Employee, EmployeeStatus
from lavian.llm.fake import FakeLLMGateway
from lavian.memory.long_term.extraction import MemoryExtractor
from lavian.memory.long_term.service import MemoryService
from lavian.memory.long_term.snapshots import ExtractionSnapshotStore, MemoryWriteLock
from lavian.memory.long_term.types import (
    ApplyResult,
    LocalizedText,
    MemoryCategory,
    MemoryOp,
    SourceRef,
)

pytestmark = pytest.mark.db

SESSION = UUID(int=1)


def _text(word: str) -> LocalizedText:
    return LocalizedText(f"Câu {word}.", f"Sentence {word}.", f"Kalimat {word}.")


def _answer(op: str, word: str, **fields) -> str:
    content = _text(word).to_json()
    ops = [{"op": op, "content": content, "source_language": "vi", "category": "work"} | fields]
    return json.dumps({"ops": ops})


@pytest.fixture
def migrated(alembic_config, empty_database):
    # Synchronous: Alembic's env.py calls `asyncio.run`.
    command.upgrade(alembic_config, "head")
    return empty_database


@pytest.fixture
async def session_factory(migrated, settings):
    """Sessions that really commit, each on its own connection, in a database of this test."""
    engine = create_engine(migrated)
    yield create_session_factory(engine)
    await engine.dispose()


@pytest.fixture
async def owner(session_factory) -> int:
    async with session_factory.begin() as session:
        employee = Employee(telegram_user_id=1, status=EmployeeStatus.ACTIVE)
        session.add(employee)
        await session.flush()
        return employee.id


@pytest.fixture
def create_extractor(session_factory, settings, fake_redis):
    def create(answer: str):
        memory = MemoryService(session_factory, settings)
        snapshots = ExtractionSnapshotStore(fake_redis, settings)
        llm = FakeLLMGateway(handler=lambda call: answer)
        lock = MemoryWriteLock(fake_redis, settings)
        return MemoryExtractor(llm, memory, snapshots, lock), memory, snapshots

    return create


async def _add_item(memory: MemoryService, owner: int) -> int:
    add = MemoryOp(op="add", content=_text("cũ"), category=MemoryCategory.WORK)
    source = SourceRef(UUID(int=2), 1, clock.now())
    assert await memory.apply_ops(owner, [add], source) == ApplyResult(added=1)
    [item] = await memory.relevant_for(owner, "", 1)
    return item.id


async def test_ac10_update_instead_of_duplicate(create_extractor, owner, frozen_clock):
    _, memory, _ = create_extractor("")
    item_id = await _add_item(memory, owner)
    extractor, _, snapshots = create_extractor(_answer("update", "mới", id=item_id))
    frozen_clock.advance(timedelta(minutes=1))
    await snapshots.put(owner, SESSION, 3, "u", "a")
    assert await extractor.extract(owner, SESSION, 3) == "done"
    [item], total = await memory.list(owner)
    assert (item.id, item.content, total) == (item_id, _text("mới"), 1)
    assert item.source == SourceRef(SESSION, 3, frozen_clock.current)


async def test_concurrent_adds_respect_the_item_limit(create_extractor, settings, owner):
    settings.memory_max_items = 3
    extractor, memory, snapshots = create_extractor(_answer("add", "mới"))
    await _add_item(memory, owner)
    await _add_item(memory, owner)
    turns = range(1, 6)
    for turn in turns:
        await snapshots.put(owner, SESSION, turn, "u", "a")
    outcomes = await asyncio.gather(*(extractor.extract(owner, SESSION, turn) for turn in turns))
    assert outcomes == ["done"] * 5
    _, total = await memory.list(owner)
    assert total == 3


async def test_concurrent_updates_keep_the_latest_turn(create_extractor, owner, frozen_clock):
    _, memory, _ = create_extractor("")
    item_id = await _add_item(memory, owner)
    extractor, _, snapshots = create_extractor(_answer("update", "mới", id=item_id))
    turns = (1, 2, 3)
    for turn in turns:
        frozen_clock.advance(timedelta(minutes=1))
        await snapshots.put(owner, SESSION, turn, "u", "a")
    # Started newest first, so that the older turns arrive late.
    outcomes = await asyncio.gather(
        *(extractor.extract(owner, SESSION, turn) for turn in reversed(turns))
    )
    assert outcomes == ["done"] * 3
    [item], _ = await memory.list(owner)
    assert (item.content, item.source.turn) == (_text("mới"), 3)
