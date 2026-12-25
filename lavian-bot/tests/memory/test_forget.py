"""Forgetting what came right before the request (AC-14, AC-22).

A dictionary replaces the database; tests/db/test_memory_forget.py repeats the deletions on
PostgreSQL.
"""

import asyncio
import json
import re
from pathlib import Path
from uuid import UUID

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.ext.asyncio import async_sessionmaker

from lavian.core import clock
from lavian.i18n.types import Lang
from lavian.llm.fake import FakeLLMGateway
from lavian.memory.long_term import forget as forget_module
from lavian.memory.long_term import service as service_module
from lavian.memory.long_term.extraction import MemoryExtractor
from lavian.memory.long_term.forget import PreviousTurnForgetter, turns_to_forget
from lavian.memory.long_term.service import MemoryService
from lavian.memory.long_term.snapshots import (
    ExtractionSnapshotStore,
    MemoryWriteLock,
    PendingForgetStore,
)
from lavian.memory.long_term.types import (
    ApplyResult,
    LocalizedText,
    MemoryCategory,
    MemoryItem,
    MemoryOp,
    SourceRef,
)
from lavian.memory.short_term import Session, SessionMessage, SessionStore, TurnRef

OWNER = 1
OTHER = 2
S1 = UUID(int=1)
S2 = UUID(int=2)


def text(word: str) -> LocalizedText:
    return LocalizedText(f"Câu {word}.", f"Sentence {word}.", f"Kalimat {word}.")


class FakeRepository:
    """Items as (owner, item) by ID. Switches task inside queries, as a real database would."""

    def __init__(self) -> None:
        self.rows: dict[int, tuple[int, MemoryItem]] = {}
        self.last_id = 0

    async def count(self, owner_id):
        return sum(owner == owner_id for owner, _ in self.rows.values())

    async def list(self, owner_id, offset, limit):
        items = [item for owner, item in self.rows.values() if owner == owner_id][::-1]
        return items[offset : offset + limit], len(items)

    async def add(self, owner_id, content, source_language, category, source):
        await asyncio.sleep(0)
        self.last_id += 1
        item = MemoryItem(
            self.last_id, content, source_language, category, source, updated_at=clock.now()
        )
        self.rows[self.last_id] = (owner_id, item)
        return self.last_id

    async def update(self, owner_id, item_id, content, source_language, category, source):
        await asyncio.sleep(0)
        if item_id not in self.rows or self.rows[item_id][0] != owner_id:
            return False
        item = MemoryItem(
            item_id, content, source_language, category, source, updated_at=clock.now()
        )
        self.rows[item_id] = (owner_id, item)
        return True

    async def delete_by_source(self, owner_id, session_id, turn):
        await asyncio.sleep(0)
        matching = [
            item_id
            for item_id, (owner, item) in self.rows.items()
            if (owner, item.source.session_id, item.source.turn) == (owner_id, session_id, turn)
        ]
        for item_id in matching:
            del self.rows[item_id]
        return len(matching)


class Env:
    """A forgetter with its collaborators."""

    def __init__(self, settings, redis) -> None:
        self.redis = redis
        self.sessions = SessionStore(redis, settings)
        self.snapshots = ExtractionSnapshotStore(redis, settings)
        # Without an engine: any real query would fail.
        self.memory = MemoryService(async_sessionmaker(), settings)
        self.lock = MemoryWriteLock(redis, settings)
        self.lock.wait = 0.15
        self.pending = PendingForgetStore(redis)
        self.forgetter = PreviousTurnForgetter(
            self.sessions, self.snapshots, self.memory, self.lock, self.pending
        )

    async def forget(self, turn: int, session_id: UUID = S1) -> str:
        return await self.forgetter.forget(OWNER, [TurnRef(session_id, turn)])

    async def request(self) -> str:
        """Store a request to forget and carry it out."""
        session = await self.sessions.append(OWNER, "user", "đừng nhớ")
        return await self.forgetter.forget(OWNER, turns_to_forget(session, session.previous))

    async def turns(self) -> list[int]:
        """Return the turns of the current session."""
        messages = (await self.sessions.load(OWNER)).messages
        return sorted({message.turn for message in messages})

    async def remember(self, word: str, turn: int, session_id=S1, owner=OWNER) -> int:
        op = MemoryOp(op="add", content=text(word), category=MemoryCategory.WORK)
        source = SourceRef(session_id, turn, clock.now())
        assert await self.memory.apply_ops(owner, [op], source) == ApplyResult(added=1)
        return (await self.memory.relevant_for(owner, "", 1))[0].id

    async def merge(self, item_id: int, word: str, turn: int) -> None:
        op = MemoryOp(op="update", id=item_id, content=text(word), category=MemoryCategory.WORK)
        source = SourceRef(S1, turn, clock.now())
        assert await self.memory.apply_ops(OWNER, [op], source) == ApplyResult(updated=1)

    async def items(self, owner=OWNER) -> list[str]:
        """Return the remembered words, oldest first."""
        items, _ = await self.memory.list(owner, limit=100)
        return [item.content.vi.removeprefix("Câu ").removesuffix(".") for item in items][::-1]

    async def snapshot_keys(self, owner=OWNER) -> set[str]:
        return set(await self.redis.keys(f"xt:{owner}:*"))


@pytest.fixture
def env(settings, fake_redis, monkeypatch) -> Env:
    repository = FakeRepository()
    monkeypatch.setattr(service_module, "MemoryRepository", lambda session: repository)
    return Env(settings, fake_redis)


# --- Which turns ------------------------------------------------------------------------


def session_of(turns: dict[int, bool]) -> Session:
    """Build a session from its turns and whether each was answered. The last is the request."""
    return Session(
        session_id=S1,
        turn=max(turns),
        messages=[
            SessionMessage(role=role, content="", ts=clock.now(), turn=turn)
            for turn, answered in turns.items()
            for role in (("user", "assistant") if answered else ("user",))
        ],
    )


@pytest.mark.parametrize(
    ("turns", "expected"),
    [
        ({1: True, 2: True, 3: False}, [2]),
        ({1: True, 2: True, 3: False, 4: False}, [2, 3]),
        ({1: True, 2: True, 3: False, 4: False, 5: False}, [2, 3, 4]),
        # Nothing before the first turn, even if no turn was ever answered.
        ({1: False, 2: False}, [1]),
        ({1: False, 2: False, 3: False}, [1, 2]),
        # The first missing turn counts, and nothing before it does.
        ({1: True, 3: False, 4: False}, [2, 3]),
        ({1: False, 2: False, 4: False, 5: False}, [3, 4]),
        ({1: True, 2: True, 4: False}, [3]),
        ({1: True, 2: False, 4: False}, [3]),
        ({2: False}, [1]),
        # Turns 1 to 3 made room for later ones.
        ({4: False, 5: False, 6: False}, [3, 4, 5]),
    ],
    ids=str,
)
def test_ac14_turns_back_to_the_latest_answered_or_missing_one(settings, turns, expected):
    session = session_of(turns)
    previous = TurnRef(S1, session.turn - 1)
    assert turns_to_forget(session, previous) == [(S1, turn) for turn in expected]


@pytest.mark.parametrize("turn", [1, 2, 3])
def test_ac14_only_the_previous_turn_of_an_earlier_session(settings, turn):
    """Its messages are gone; the turns of the new session have the same numbers."""
    session = session_of({1: False, 2: False, 3: False})
    assert turns_to_forget(session, TurnRef(S2, turn)) == [(S2, turn)]


def test_nothing_to_forget_without_a_previous_turn(settings):
    assert turns_to_forget(session_of({1: False}), None) == []


async def talk(env, *answered: bool) -> UUID:
    """Store one turn for each value; those with an answer are remembered."""
    for number, has_answer in enumerate(answered, 1):
        session = await env.sessions.append(OWNER, "user", f"hỏi {number}")
        if has_answer:
            await env.sessions.append(OWNER, "assistant", f"đáp {number}")
            await env.remember(f"lượt {number}", number, session_id=session.session_id)
    return session.session_id


@pytest.mark.parametrize(
    ("answered", "removed", "items_left", "turns_left"),
    [
        ((True, True), None, ["lượt 1"], [1, 3]),
        ((True, True, False), None, ["lượt 1"], [1, 4]),
        ((True, True, False), 2, ["lượt 1"], [1, 4]),
        ((True, True, True), 3, ["lượt 1", "lượt 2"], [1, 2, 4]),
        ((False, False), None, [], [3]),
    ],
    ids=[
        "answered",
        "unanswered",
        "unanswered_after_a_missing_one",
        "missing",
        "never_answered",
    ],
)
async def test_ac14_items_of_unanswered_and_missing_turns_deleted(
    env, answered, removed, items_left, turns_left
):
    """A turn can be missing from the session although it is still remembered."""
    session_id = await talk(env, *answered)
    if removed:
        assert await env.sessions.remove_turn(OWNER, session_id, removed)
    assert await env.request() == "ack"
    assert await env.items() == items_left
    assert await env.turns() == turns_left
    assert await env.pending.members(OWNER) == []


async def test_ac14_repeated_request_forgets_no_other_answered_turn(env):
    """The first request succeeded, but the answer to it failed."""
    await talk(env, True, True)
    for turns_left in ([1, 3], [1, 4], [1, 5]):
        assert await env.request() == "ack"
        assert await env.turns() == turns_left
        assert await env.items() == ["lượt 1"]


# --- Deleting ---------------------------------------------------------------------------


async def test_ac14_forget_deletes_previous_turn_snapshot_and_items(env):
    await env.remember("lượt 1", 1)
    await env.remember("lượt 2 a", 2)
    await env.remember("lượt 2 b", 2)
    await env.remember("phiên khác", 2, session_id=S2)
    await env.remember("người khác", 2, owner=OTHER)
    await env.snapshots.put(OWNER, S1, 2, "u", "a")
    assert await env.forget(turn=2) == "ack"
    assert await env.items() == ["lượt 1", "phiên khác"]
    assert await env.items(OTHER) == ["người khác"]
    assert await env.snapshot_keys() == set()
    assert await env.pending.members(OWNER) == []
    assert not await env.redis.exists(f"memlock:{OWNER}")


async def test_ac14_forget_after_previous_turn_update_deletes_merged_item(env):
    item_id = await env.remember("cũ", 1)
    await env.merge(item_id, "gộp", 2)
    assert await env.forget(turn=2) == "ack"
    assert await env.items() == []


async def test_ac14_forget_cancels_all_pending_snapshots(env):
    for session_id, turn in [(S1, 1), (S1, 2), (S2, 7)]:
        await env.snapshots.put(OWNER, session_id, turn, "u", "a")
    await env.snapshots.put(OTHER, S1, 2, "u", "a")
    assert await env.forget(turn=2) == "ack"
    assert await env.snapshot_keys() == set()
    assert len(await env.snapshot_keys(OTHER)) == 1


async def test_ac14_forget_removes_previous_turn_from_session_keeps_current_and_reply_language(
    env,
):
    for number in (1, 2):
        await env.sessions.append(OWNER, "user", f"hỏi {number}")
        await env.sessions.append(OWNER, "assistant", f"đáp {number}")
    await env.sessions.set_reply_language(OWNER, Lang.ID)
    before = await env.sessions.append(OWNER, "user", "đừng nhớ")
    assert await env.forgetter.forget(OWNER, [before.previous]) == "ack"
    after = await env.sessions.load(OWNER)
    assert [message.content for message in after.messages] == ["hỏi 1", "đáp 1", "đừng nhớ"]
    assert (after.session_id, after.turn) == (before.session_id, 3)
    assert after.reply_language is Lang.ID


async def test_ac14_forget_turn_of_an_ended_session_keeps_the_current_one(env):
    old = await env.sessions.append(OWNER, "user", "cũ")
    await env.remember("cũ", 1, session_id=old.session_id)
    await env.sessions.reset(OWNER)
    current = await env.sessions.append(OWNER, "user", "đừng nhớ")
    await env.remember("mới", 1, session_id=current.session_id)
    assert current.previous == (old.session_id, 1)
    assert await env.forgetter.forget(OWNER, [current.previous]) == "ack"
    assert await env.items() == ["mới"]
    session = await env.sessions.load(OWNER)
    assert [message.content for message in session.messages] == ["đừng nhớ"]


async def test_forget_without_previous_turn_only_clears_pending(env):
    session = await env.sessions.append(OWNER, "user", "đừng nhớ")
    await env.remember("giữ", 1, session_id=S2)
    await env.remember("treo", 4, session_id=S2)
    await env.pending.add(OWNER, S2, 4)
    await env.snapshots.put(OWNER, S2, 5, "u", "a")
    assert await env.forgetter.forget(OWNER, []) == "ack"
    assert await env.items() == ["giữ"]
    assert await env.pending.members(OWNER) == []
    assert await env.snapshot_keys() == set()
    assert await env.sessions.load(OWNER) == session


# --- Busy memory ------------------------------------------------------------------------


async def test_ac14_lock_timeout_fails_closed(env, log_capture):
    session = await env.sessions.append(OWNER, "user", "bí mật")
    await env.sessions.append(OWNER, "user", "đừng nhớ")
    await env.remember("lượt 1", 1, session_id=session.session_id)
    await env.snapshots.put(OWNER, session.session_id, 1, "bí mật", "a")
    async with env.lock(OWNER):
        assert await env.forget(1, session.session_id) == "retry"
    assert await env.items() == ["lượt 1"]
    assert await env.pending.members(OWNER) == [(session.session_id, 1)]
    assert await env.snapshot_keys() == set()
    messages = (await env.sessions.load(OWNER)).messages
    assert [message.content for message in messages] == ["đừng nhớ"]
    [record] = log_capture.records
    assert record["event"] == "memory.forget_prev.lock_timeout"
    assert record["employee_id"] == OWNER
    assert "dropped_fields" not in record
    assert "bí mật" not in log_capture.text


async def test_ac14_lock_timeout_records_every_turn(env):
    session_id = await talk(env, True, True, False)
    async with env.lock(OWNER):
        assert await env.request() == "retry"
    assert set(await env.pending.members(OWNER)) == {(session_id, 2), (session_id, 3)}
    assert await env.items() == ["lượt 1", "lượt 2"]
    assert await env.turns() == [1, 4]
    assert await env.request() == "ack"
    assert await env.items() == ["lượt 1"]


async def test_lock_timeout_without_previous_turn_records_no_target(env):
    async with env.lock(OWNER):
        assert await env.forgetter.forget(OWNER, []) == "retry"
    assert await env.pending.members(OWNER) == []


@pytest.mark.parametrize("released", [True, False])
async def test_ac14_lock_timeout_then_resend_never_false_ack(env, released):
    await env.remember("lượt 1", 1)
    async with env.lock(OWNER):
        assert await env.forget(turn=1) == "retry"
        if not released:
            assert await env.forget(turn=2) == "retry"
            assert await env.items() == ["lượt 1"]
            assert set(await env.pending.members(OWNER)) == {(S1, 1), (S1, 2)}
            return
    assert await env.forget(turn=2) == "ack"
    assert await env.items() == []
    assert not await env.redis.exists(f"dnr:{OWNER}")


async def test_ac14_failed_snapshot_deletion_after_timeout_still_returns_retry(
    env, monkeypatch, log_capture
):
    async def fail(employee_id):
        raise RedisConnectionError("bí mật")

    monkeypatch.setattr(env.snapshots, "delete_all", fail)
    async with env.lock(OWNER):
        assert await env.forget(turn=1) == "retry"
    assert await env.pending.members(OWNER) == [(S1, 1)]
    assert [record["event"] for record in log_capture.records] == [
        "memory.forget_prev.lock_timeout",
        "memory.forget_prev.snapshots_kept",
    ]
    assert log_capture.records[1]["error_type"] == "ConnectionError"
    assert "bí mật" not in log_capture.text


# --- Errors -----------------------------------------------------------------------------


@pytest.mark.parametrize("failing", ["first", "second"])
async def test_ac14_error_while_deleting_is_raised_and_resend_deletes_the_rest(
    env, monkeypatch, failing
):
    await env.remember("treo", 1)
    await env.remember("lượt 3", 3)
    await env.pending.add(OWNER, S1, 1)
    delete_by_source = env.memory.delete_by_source
    calls = 0

    async def fail(*args):
        nonlocal calls
        calls += 1
        if calls == ("first", "second").index(failing) + 1:
            raise OSError
        return await delete_by_source(*args)

    with monkeypatch.context() as patch:
        patch.setattr(env.memory, "delete_by_source", fail)
        with pytest.raises(OSError):
            await env.forget(turn=3)
    assert set(await env.pending.members(OWNER)) == {(S1, 1), (S1, 3)}
    assert not await env.redis.exists(f"memlock:{OWNER}")
    assert await env.forget(turn=4) == "ack"
    assert await env.items() == []


async def test_ac14_next_request_finds_the_turns_that_a_failure_left_in_the_session(
    env, monkeypatch
):
    session_id = await talk(env, True, True, False)
    remove_turn = env.sessions.remove_turn

    async def fail_at_turn_3(employee_id, session_id, turn):
        if turn == 3:
            raise RedisConnectionError
        return await remove_turn(employee_id, session_id, turn)

    with monkeypatch.context() as patch:
        patch.setattr(env.sessions, "remove_turn", fail_at_turn_3)
        with pytest.raises(RedisConnectionError):
            await env.request()
    assert await env.turns() == [1, 3, 4]
    assert set(await env.pending.members(OWNER)) == {(session_id, 2), (session_id, 3)}
    assert await env.request() == "ack"
    assert await env.turns() == [1, 5]
    assert await env.items() == ["lượt 1"]


async def test_ac14_cancelled_while_waiting_for_the_lock_keeps_the_target(env):
    env.lock.wait = 5
    await env.remember("lượt 1", 1)
    async with env.lock(OWNER):
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(env.forget(turn=1), 0.1)
    assert await env.forget(turn=2) == "ack"
    assert await env.items() == []


# --- The turn could not be recorded -----------------------------------------------------


@pytest.fixture
def fail_records(env, monkeypatch):
    """Make the next `times` records of a turn fail."""

    def fail(times: int) -> None:
        original = env.pending.add
        failures = iter(range(times))

        async def add(*args):
            if next(failures, None) is not None:
                raise RedisConnectionError("bí mật")
            await original(*args)

        monkeypatch.setattr(env.pending, "add", add)

    return fail


async def test_ac14_failed_record_does_not_stop_the_forget(env, fail_records, log_capture):
    session = await env.sessions.append(OWNER, "user", "nhớ nhé")
    await env.sessions.append(OWNER, "user", "đừng nhớ")
    await env.remember("lượt 1", 1, session_id=session.session_id)
    await env.snapshots.put(OWNER, session.session_id, 1, "u", "a")
    fail_records(times=1)
    assert await env.forget(1, session.session_id) == "ack"
    assert await env.items() == []
    assert await env.snapshot_keys() == set()
    messages = (await env.sessions.load(OWNER)).messages
    assert [message.content for message in messages] == ["đừng nhớ"]
    [record] = log_capture.records
    assert record["event"] == "memory.forget_prev.not_recorded"
    assert (record["employee_id"], record["error_type"]) == (OWNER, "ConnectionError")
    assert "bí mật" not in log_capture.text


async def test_ac14_turn_without_a_record_is_deleted_too(env, fail_records):
    await talk(env, True, True, False)
    fail_records(times=1)
    assert await env.request() == "ack"
    assert await env.items() == ["lượt 1"]


async def test_ac14_failed_record_is_repeated_on_lock_timeout(env, fail_records):
    await env.remember("lượt 1", 1)
    fail_records(times=1)
    async with env.lock(OWNER):
        assert await env.forget(turn=1) == "retry"
    assert await env.pending.members(OWNER) == [(S1, 1)]
    assert await env.forget(turn=2) == "ack"
    assert await env.items() == []


async def test_ac14_only_the_failed_record_is_repeated(env, fail_records):
    session_id = await talk(env, True, True, False)
    fail_records(times=1)
    async with env.lock(OWNER):
        assert await env.request() == "retry"
    assert set(await env.pending.members(OWNER)) == {(session_id, 2), (session_id, 3)}


async def test_ac14_lock_timeout_without_a_record_is_raised(env, fail_records):
    await env.remember("lượt 1", 1)
    await env.snapshots.put(OWNER, S1, 1, "u", "a")
    fail_records(times=2)
    async with env.lock(OWNER):
        with pytest.raises(RedisConnectionError):
            await env.forget(turn=1)
    assert await env.items() == ["lượt 1"]
    assert await env.snapshot_keys() == set()


@pytest.mark.parametrize("failed_records", [1, 2])
@pytest.mark.parametrize("failing", ["remove_turn", "delete_by_source"])
async def test_ac14_failed_record_is_repeated_after_another_error(
    env, monkeypatch, fail_records, failing, failed_records
):
    async def fail(*args):
        raise OSError

    await env.remember("lượt 1", 1)
    fail_records(times=failed_records)
    target = env.sessions if failing == "remove_turn" else env.memory
    with monkeypatch.context() as patch:
        patch.setattr(target, failing, fail)
        # The original error, even if recording fails again.
        with pytest.raises(OSError) as error:
            await env.forget(turn=1)
    assert error.type is OSError
    assert await env.items() == ["lượt 1"]
    recorded = await env.pending.members(OWNER)
    assert recorded == ([(S1, 1)] if failed_records == 1 else [])
    if recorded:
        assert await env.forget(turn=2) == "ack"
        assert await env.items() == []


# --- Extraction at the same time --------------------------------------------------------


@pytest.mark.parametrize("forget_during", ["model call", "write"])
async def test_ac14_running_extraction_cannot_bring_the_turn_back(env, monkeypatch, forget_during):
    env.lock.wait = 2
    started = asyncio.Event()
    resume = asyncio.Event()

    async def pause():
        started.set()
        await resume.wait()

    op = {"op": "add", "content": text("lượt 1").to_json(), "category": "work"}
    llm = FakeLLMGateway(handler=lambda call: json.dumps({"ops": [op]}))
    target, name = (llm, "complete") if forget_during == "model call" else (env.memory, "apply_ops")
    original = getattr(target, name)

    async def paused(*args, **kwargs):
        await pause()
        return await original(*args, **kwargs)

    monkeypatch.setattr(target, name, paused)
    await env.snapshots.put(OWNER, S1, 1, "u", "a")
    extractor = MemoryExtractor(llm, env.memory, env.snapshots, env.lock)
    extraction = asyncio.create_task(extractor.extract(OWNER, S1, 1))
    await started.wait()
    forgetting = asyncio.create_task(env.forget(turn=1))
    if forget_during == "model call":
        assert await forgetting == "ack"
        resume.set()
        assert await extraction == "cancelled"
    else:
        await asyncio.sleep(0.05)
        assert not forgetting.done()  # the extraction holds the lock
        resume.set()
        assert await extraction == "done"
        assert await forgetting == "ack"
    assert await env.items() == []


def test_forget_does_not_depend_on_telegram():
    source = Path(forget_module.__file__).read_text("utf-8")
    assert not re.search(r"(?m)^\s*(import|from)\s+(telegram|lavian\.bot)\b", source)
