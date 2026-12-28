import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fakeredis import FakeAsyncRedis
from redis.asyncio.client import Pipeline
from redis.exceptions import WatchError

from lavian.core.config import Settings
from lavian.i18n.types import Lang
from lavian.memory import short_term
from lavian.memory.short_term import Session, SessionMessage, SessionStore, TurnRef
from tests.conftest import FrozenClock, LogCapture

ALICE = 1
BOB = 2
KEY = "sess:1"
MARKER = "sessnew:1"
LAST_TURN = "lastturn:1"
TTL = 30 * 60
EXTENDED_TTL = TTL + 35


@pytest.fixture
def store(fake_redis: FakeAsyncRedis, settings: Settings) -> SessionStore:
    return SessionStore(fake_redis, settings)


async def chat(store: SessionStore, *questions: str, employee_id: int = ALICE) -> Session:
    """Append each question followed by its answer."""
    for question in questions:
        await store.append(employee_id, "user", question)
        await store.append(employee_id, "assistant", f"re: {question}")
    return await store.load(employee_id)


async def expire(redis: FakeAsyncRedis, key: str = KEY) -> None:
    await redis.pexpire(key, 1)
    await asyncio.sleep(0.02)


def contents(session: Session) -> list[str]:
    return [message.content for message in session.messages]


async def test_ac6_append_and_load_keeps_order(
    store: SessionStore, frozen_clock: FrozenClock
) -> None:
    first = await store.append(ALICE, "user", "Cho tôi 3 tên dự án")
    frozen_clock.advance(timedelta(seconds=5))
    await store.append(ALICE, "assistant", "A, B, C")
    last = await store.append(ALICE, "user", "cái thứ hai nghĩa là gì?")

    session = await store.load(ALICE)
    assert session == last.model_copy(update={"previous": None})
    assert session.session_id == first.session_id
    assert session.turn == 2
    assert [(m.role, m.content, m.turn) for m in session.messages] == [
        ("user", "Cho tôi 3 tên dự án", 1),
        ("assistant", "A, B, C", 1),
        ("user", "cái thứ hai nghĩa là gì?", 2),
    ]
    assert session.messages[1].ts - session.messages[0].ts == timedelta(seconds=5)


async def test_stored_format_matches_design(
    store: SessionStore, fake_redis: FakeAsyncRedis, frozen_clock: FrozenClock
) -> None:
    session = await store.append(ALICE, "user", "chào")
    await store.set_reply_language(ALICE, Lang.ID)
    raw = await fake_redis.get(KEY)
    assert raw is not None
    assert json.loads(raw) == {
        "session_id": str(session.session_id),
        "turn": 1,
        "reply_language": "id",
        "messages": [
            {"role": "user", "content": "chào", "ts": "2026-01-01T00:00:00+07:00", "turn": 1}
        ],
    }


def test_document_ids_are_stored_only_when_there_are_any() -> None:
    message = SessionMessage(
        role="assistant", content="vâng", ts=datetime(2026, 1, 1, tzinfo=UTC), turn=1
    )
    assert "document_ids" not in message.model_dump_json()
    assert SessionMessage.model_validate_json(message.model_dump_json()) == message
    based_on_documents = message.model_copy(update={"document_ids": (3, 1)})
    stored = based_on_documents.model_dump_json()
    assert SessionMessage.model_validate_json(stored) == based_on_documents


async def test_append_stores_the_documents_of_a_reply(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    await store.append(ALICE, "user", "phép năm?")
    updated = await store.append(ALICE, "assistant", "14 ngày", document_ids=(3, 8))
    await store.append(ALICE, "user", "cảm ơn")
    await store.append(ALICE, "assistant", "vâng")
    session = await store.load(ALICE)
    assert updated.messages == session.messages[:2]
    assert [message.document_ids for message in session.messages] == [(), (3, 8), (), ()]
    raw = await fake_redis.get(KEY)
    assert raw is not None
    stored = json.loads(raw)["messages"]
    assert [message.get("document_ids") for message in stored] == [None, [3, 8], None, None]


async def test_session_stored_without_document_ids_is_still_read(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    """As written by the version before company documents."""
    message = {"content": "chào", "ts": "2026-01-01T00:00:00+07:00", "turn": 1}
    stored = {
        "session_id": str(uuid4()),
        "turn": 1,
        "reply_language": None,
        "messages": [message | {"role": role} for role in ("user", "assistant")],
    }
    await fake_redis.set(KEY, json.dumps(stored))
    session = await store.load(ALICE)
    assert contents(session) == ["chào", "chào"]
    assert [message.document_ids for message in session.messages] == [(), ()]


async def test_ac7_session_expires_after_idle_timeout(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    old = await store.append(ALICE, "user", "một")
    assert await fake_redis.ttl(KEY) == TTL

    for role in ("user", "assistant"):
        await fake_redis.expire(KEY, 5)
        await store.append(ALICE, role, "tiếp")
        assert await fake_redis.ttl(KEY) == TTL

    await expire(fake_redis)
    new = await store.append(ALICE, "user", "hai")
    assert new.session_id != old.session_id
    assert (new.turn, contents(new)) == (1, ["hai"])


async def test_idle_timeout_follows_setting(fake_redis: FakeAsyncRedis, settings: Settings) -> None:
    settings = settings.model_copy(update={"session_idle_timeout_minutes": 2})
    await SessionStore(fake_redis, settings).append(ALICE, "user", "chào")
    assert await fake_redis.ttl(KEY) == 120


async def test_ac7_reset_starts_new_session_id(
    store: SessionStore, fake_redis: FakeAsyncRedis, log_capture: LogCapture
) -> None:
    old = await chat(store, "bí mật")
    await store.reset(ALICE)
    assert not await fake_redis.exists(KEY)

    new = await store.append(ALICE, "user", "chào")
    assert new.session_id != old.session_id
    assert (new.turn, contents(new)) == (1, ["chào"])

    await store.reset(BOB)  # no session: not an error
    assert [(r["event"], r["employee_id"]) for r in log_capture.records] == [
        ("session.reset", ALICE),
        ("session.reset", BOB),
    ]
    assert "bí mật" not in log_capture.text


async def test_load_neither_creates_nor_prolongs_a_session(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    session = await store.load(ALICE)
    assert (session.turn, session.messages, session.reply_language) == (0, [], None)
    assert not await fake_redis.exists(KEY)

    await store.append(ALICE, "user", "chào")
    await fake_redis.expire(KEY, 100)
    await store.load(ALICE)
    assert await fake_redis.ttl(KEY) == 100


async def test_reply_after_session_ended_is_not_stored(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    """A reply finishing after /forget or a block must not bring the content back (A4)."""
    await store.append(ALICE, "user", "hỏi")
    await store.reset(ALICE)
    session = await store.append(ALICE, "assistant", "đáp")
    assert (session.turn, session.messages) == (0, [])
    assert not await fake_redis.exists(KEY)


async def test_trims_to_max_messages(store: SessionStore) -> None:
    session = await chat(store, *(f"q{n}" for n in range(1, 13)))
    assert len(session.messages) == 20
    assert contents(session)[:2] == ["q3", "re: q3"]
    assert contents(session)[-1] == "re: q12"
    assert session.turn == 12

    # The 21st message drops the whole oldest turn, not only its user message.
    session = await store.append(ALICE, "user", "q13")
    assert len(session.messages) == 19
    assert contents(session)[:2] == ["q4", "re: q4"]


@pytest.mark.parametrize(
    ("limit", "expected"),
    [
        (1, ["c", "re: c"]),  # the latest turn is never split, even over the limit
        (2, ["c", "re: c"]),
        (3, ["c", "re: c"]),
        (4, ["b", "re: b", "c", "re: c"]),
    ],
)
async def test_trim_never_splits_a_turn(
    fake_redis: FakeAsyncRedis, settings: Settings, limit: int, expected: list[str]
) -> None:
    settings = settings.model_copy(update={"session_max_messages": limit})
    session = await chat(SessionStore(fake_redis, settings), "a", "b", "c")
    assert contents(session) == expected


async def test_ac17_user_message_persisted_without_assistant_reply(store: SessionStore) -> None:
    await store.append(ALICE, "user", "câu hỏi khi AI lỗi")
    assert contents(await store.load(ALICE)) == ["câu hỏi khi AI lỗi"]

    session = await store.append(ALICE, "user", "thử lại")
    assert [(m.content, m.turn) for m in session.messages] == [
        ("câu hỏi khi AI lỗi", 1),
        ("thử lại", 2),
    ]


async def test_sessions_isolated_per_employee(store: SessionStore) -> None:
    alice = await chat(store, "của Alice")
    bob = await chat(store, "của Bob", employee_id=BOB)
    assert alice.session_id != bob.session_id

    await store.set_reply_language(ALICE, Lang.EN)
    await store.remove_turn(ALICE, alice.session_id, 1)
    assert await store.load(BOB) == bob
    await store.reset(ALICE)
    assert await store.load(BOB) == bob


async def test_ac14_remove_turn_drops_user_and_assistant_of_that_turn_only(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    await chat(store, "một", "hai")
    before = await store.append(ALICE, "user", "ba, AI lỗi")
    await fake_redis.expire(KEY, 100)

    session_id = before.session_id
    assert await store.remove_turn(ALICE, session_id, 2) == 2
    session = await store.load(ALICE)
    assert contents(session) == ["một", "re: một", "ba, AI lỗi"]
    assert (session.session_id, session.turn) == (before.session_id, 3)

    assert await store.remove_turn(ALICE, session_id, 3) == 1
    assert await store.remove_turn(ALICE, session_id, 3) == 0
    assert await store.remove_turn(ALICE, session_id, 1) == 2
    assert await fake_redis.ttl(KEY) == 100

    # An emptied session is still the same session.
    session = await store.append(ALICE, "user", "bốn")
    assert (session.session_id, session.turn) == (before.session_id, 4)
    assert [(m.content, m.turn) for m in session.messages] == [("bốn", 4)]


async def test_remove_turns_drops_all_of_them_at_once(
    store: SessionStore, fake_redis: FakeAsyncRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = await chat(store, "một", "hai", "ba", "bốn")
    await store.set_reply_language(ALICE, Lang.EN)
    await fake_redis.expire(KEY, 100)
    execute, writes = Pipeline.execute, []

    async def counted(self: Any, *args: Any, **kwargs: Any) -> Any:
        writes.append(self)
        return await execute(self, *args, **kwargs)

    monkeypatch.setattr(Pipeline, "execute", counted)
    assert await store.remove_turns(ALICE, before.session_id, {2, 4, 9}) == 4
    assert len(writes) == 1
    session = await store.load(ALICE)
    assert contents(session) == ["một", "re: một", "ba", "re: ba"]
    assert (session.session_id, session.turn) == (before.session_id, 4)
    assert session.reply_language is Lang.EN
    assert await fake_redis.ttl(KEY) == 100


async def test_remove_turns_without_anything_to_remove(store: SessionStore) -> None:
    session = await chat(store, "một")
    assert await store.remove_turns(ALICE, session.session_id, ()) == 0
    assert await store.remove_turns(ALICE, session.session_id, {2}) == 0
    assert await store.remove_turns(ALICE, uuid4(), {1}) == 0
    assert await store.load(ALICE) == session


async def test_session_without_turns_leaves_the_original_alone(store: SessionStore) -> None:
    await chat(store, "một", "hai")
    session = await store.append(ALICE, "user", "ba")
    left = session.without_turns({1})
    assert contents(left) == ["hai", "re: hai", "ba"]
    assert (left.session_id, left.turn, left.previous) == (session.session_id, 3, session.previous)
    assert len(session.messages) == 5


async def test_remove_turn_without_session(store: SessionStore, fake_redis: FakeAsyncRedis) -> None:
    assert await store.remove_turn(ALICE, uuid4(), 1) == 0
    assert not await fake_redis.exists(KEY)


async def test_ac14_remove_turn_of_another_session_changes_nothing(store: SessionStore) -> None:
    old = await chat(store, "cũ")
    await store.reset(ALICE)
    current = await chat(store, "mới")
    assert old.turn == current.turn
    assert await store.remove_turn(ALICE, old.session_id, 1) == 0
    assert await store.load(ALICE) == current


async def test_ac19_reply_language_persists_within_session_and_cleared_by_reset_or_expiry(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    before = await chat(store, "answer in English")
    await fake_redis.expire(KEY, 100)
    updated = await store.set_reply_language(ALICE, Lang.EN)
    assert updated == before.model_copy(update={"reply_language": Lang.EN})
    assert await store.load(ALICE) == updated
    assert await fake_redis.ttl(KEY) == 100
    assert (await chat(store, "tiếp")).reply_language is Lang.EN

    await store.reset(ALICE)
    assert (await store.append(ALICE, "user", "mới")).reply_language is None

    await store.set_reply_language(ALICE, Lang.ID)
    await expire(fake_redis)
    assert (await store.append(ALICE, "user", "mới")).reply_language is None


async def test_ac19_new_reply_language_overrides_previous(store: SessionStore) -> None:
    await store.append(ALICE, "user", "answer in English")
    await store.set_reply_language(ALICE, Lang.EN)
    await store.set_reply_language(ALICE, Lang.ID)
    assert (await store.load(ALICE)).reply_language is Lang.ID


async def test_set_reply_language_without_session_stores_nothing(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    session = await store.set_reply_language(ALICE, Lang.EN)
    assert session.reply_language is Lang.EN  # still usable for the current reply
    assert not await fake_redis.exists(KEY)


async def test_remove_turn_keeps_reply_language(store: SessionStore) -> None:
    session_id = (await chat(store, "answer in English")).session_id
    await store.set_reply_language(ALICE, Lang.EN)
    await store.remove_turn(ALICE, session_id, 1)
    session = await store.load(ALICE)
    assert (session.messages, session.reply_language) == ([], Lang.EN)


@pytest.fixture
def conflicts(monkeypatch: pytest.MonkeyPatch) -> list[WatchError]:
    """Let other writers run between each read and write; collects the resulting conflicts.

    fakeredis never waits, so without this `asyncio.gather` would run the writers in turn.
    """
    found: list[WatchError] = []
    execute = Pipeline.execute

    async def execute_later(self: Any, *args: Any, **kwargs: Any) -> Any:
        await asyncio.sleep(0)
        try:
            return await execute(self, *args, **kwargs)
        except WatchError as error:
            found.append(error)
            raise

    monkeypatch.setattr(Pipeline, "execute", execute_later)
    return found


async def test_concurrent_appends_lose_nothing(
    store: SessionStore, conflicts: list[WatchError]
) -> None:
    await asyncio.gather(*(store.append(ALICE, "user", f"m{n}") for n in range(10)))

    session = await store.load(ALICE)
    assert sorted(contents(session)) == [f"m{n}" for n in range(10)]
    assert [m.turn for m in session.messages] == list(range(1, 11))
    assert session.turn == 10
    assert conflicts


async def test_concurrent_different_writes_are_all_applied(
    store: SessionStore, conflicts: list[WatchError]
) -> None:
    session_id = (await chat(store, "một", "hai")).session_id
    assert not conflicts
    _, removed, _, _ = await asyncio.gather(
        store.append(ALICE, "user", "ba"),
        store.remove_turn(ALICE, session_id, 1),
        store.set_reply_language(ALICE, Lang.ID),
        store.append(ALICE, "user", "bốn"),
    )
    session = await store.load(ALICE)
    assert conflicts
    assert removed == 2
    assert contents(session)[:2] == ["hai", "re: hai"]
    assert sorted(contents(session)[2:]) == ["ba", "bốn"]
    assert (session.turn, session.reply_language) == (4, Lang.ID)


async def test_write_retries_are_bounded(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts = 0

    async def always_conflict(self: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal attempts
        attempts += 1
        raise WatchError("Watched variable changed.")

    monkeypatch.setattr(Pipeline, "execute", always_conflict)
    monkeypatch.setattr(short_term, "MAX_RETRY_DELAY_SECONDS", 0)
    with pytest.raises(WatchError) as error:
        await store.append(ALICE, "user", "bí mật")
    assert attempts == short_term.MAX_WRITE_ATTEMPTS
    assert "bí mật" not in str(error.value)


async def test_session_expiring_during_update_is_not_revived_without_expiry(
    store: SessionStore, fake_redis: FakeAsyncRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    await store.append(ALICE, "user", "chào")
    await fake_redis.pexpire(KEY, 200)
    multi: Any = Pipeline.multi
    read_before_expiry = False

    def multi_after_expiry(self: Any) -> None:
        nonlocal read_before_expiry
        read_before_expiry = True
        time.sleep(0.25)
        multi(self)

    monkeypatch.setattr(Pipeline, "multi", multi_after_expiry)
    await store.set_reply_language(ALICE, Lang.EN)
    assert read_before_expiry
    assert not await fake_redis.exists(KEY)


async def test_ac7_message_older_than_the_reset_changes_nothing(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    await store.append(ALICE, "user", "cũ", message_id=8)
    await store.reset(ALICE, message_id=10)
    late = await store.append(ALICE, "user", "muộn", message_id=9)
    assert (late.superseded, late.turn, contents(late)) == (True, 1, ["muộn"])
    assert not await fake_redis.exists(KEY)

    current = await store.append(ALICE, "user", "mới", message_id=11)
    assert (current.superseded, current.turn, contents(current)) == (False, 1, ["mới"])
    assert current.session_id != late.session_id
    raw = await fake_redis.get(KEY)
    assert (await store.append(ALICE, "user", "muộn", message_id=9)).superseded
    assert (await store.append(ALICE, "assistant", "đáp muộn", message_id=9)).superseded
    language = await store.set_reply_language(ALICE, Lang.EN, message_id=9)
    assert (language.superseded, language.reply_language) == (True, Lang.EN)
    assert await fake_redis.get(KEY) == raw
    assert "superseded" not in str(raw)


async def test_ac7_marker_is_per_employee_and_optional(store: SessionStore) -> None:
    await store.reset(ALICE, message_id=10)
    assert not (await store.append(BOB, "user", "chào", message_id=1)).superseded
    assert not (await store.append(ALICE, "user", "chào")).superseded


async def test_ac7_older_reset_neither_lowers_the_marker_nor_ends_the_session(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    await store.reset(ALICE, message_id=10)
    session = await store.append(ALICE, "user", "mới", message_id=11)
    await store.reset(ALICE, message_id=5)
    assert await store.load(ALICE) == session
    assert (await store.append(ALICE, "user", "muộn", message_id=9)).superseded

    # A block has no message; it ends the session and leaves the marker.
    await store.reset(ALICE)
    assert not await fake_redis.exists(KEY)
    assert await fake_redis.get(MARKER) == "10"


async def test_ac7_marker_outlives_the_longest_wait(
    fake_redis: FakeAsyncRedis, settings: Settings
) -> None:
    settings = settings.model_copy(
        update={"session_idle_timeout_minutes": 1, "user_lock_wait_seconds": 100}
    )
    store = SessionStore(fake_redis, settings)
    await store.reset(ALICE, message_id=10)
    assert await fake_redis.ttl(MARKER) == 160
    await expire(fake_redis, MARKER)
    assert not (await store.append(ALICE, "user", "chào", message_id=9)).superseded


async def test_ac7_reset_between_read_and_write_of_an_older_message(
    store: SessionStore, fake_redis: FakeAsyncRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a session, only the marker shows that a reset came in between."""
    execute = Pipeline.execute
    interrupted = False

    async def execute_after_reset(self: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            await store.reset(ALICE, message_id=10)
        return await execute(self, *args, **kwargs)

    monkeypatch.setattr(Pipeline, "execute", execute_after_reset)
    assert (await store.append(ALICE, "user", "muộn", message_id=9)).superseded
    assert interrupted
    assert not await fake_redis.exists(KEY)


async def test_ac7_concurrent_resets_keep_the_highest_marker(
    store: SessionStore, fake_redis: FakeAsyncRedis, conflicts: list[WatchError]
) -> None:
    await asyncio.gather(*(store.reset(ALICE, message_id=n) for n in (3, 9, 5)))
    assert conflicts
    assert await fake_redis.get(MARKER) == "9"


# The latest turn


async def test_ac14_forgotten_turn_does_not_return_with_a_concurrent_message(
    store: SessionStore, fake_redis: FakeAsyncRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Forgetting changes only the session, not the marker or the latest turn."""
    session = await store.append(ALICE, "user", "bí mật")
    execute = Pipeline.execute
    interrupted = False

    async def execute_after_forgetting(self: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            assert await store.remove_turn(ALICE, session.session_id, 1) == 1
        return await execute(self, *args, **kwargs)

    monkeypatch.setattr(Pipeline, "execute", execute_after_forgetting)
    updated = await store.append(ALICE, "user", "câu mới")
    assert interrupted
    assert [message.content for message in updated.messages] == ["câu mới"]
    assert "bí mật" not in str(await fake_redis.get(KEY))


async def test_ac14_append_tells_the_turn_before(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    assert await store.last_turn(ALICE) is None
    first = await store.append(ALICE, "user", "một")
    assert (first.previous, first.previous_uncertain) == (None, False)
    assert await fake_redis.get(LAST_TURN) == f"{first.session_id}:1"

    reply = await store.append(ALICE, "assistant", "đáp")
    assert reply.previous is None
    assert await store.last_turn(ALICE) == TurnRef(first.session_id, 1)

    second = await store.append(ALICE, "user", "hai")
    assert (second.previous, second.previous_uncertain) == ((first.session_id, 1), False)
    assert await store.last_turn(ALICE) == (first.session_id, 2)
    assert await store.last_turn(BOB) is None
    assert (await store.append(BOB, "user", "chào")).previous is None
    # Only the caller of `append` learns about it.
    assert (await store.load(ALICE)).previous is None
    assert "previous" not in str(await fake_redis.get(KEY))


@pytest.mark.parametrize("message_id", [None, 10])
async def test_ac14_last_turn_outlives_a_reset(store: SessionStore, message_id: int | None) -> None:
    old = await chat(store, "một", "hai")
    await store.reset(ALICE, message_id=message_id)
    assert await store.last_turn(ALICE) == (old.session_id, 2)
    new = await store.append(ALICE, "user", "ba", message_id=11)
    assert (new.turn, new.previous) == (1, (old.session_id, 2))


async def test_ac14_superseded_turns_are_followed_too(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    old = await store.append(ALICE, "user", "cũ", message_id=5)
    await store.reset(ALICE, message_id=10)
    first = await store.append(ALICE, "user", "muộn", message_id=8)
    assert (first.superseded, first.previous) == (True, (old.session_id, 1))
    # This is the id that the snapshot of the turn gets.
    assert await fake_redis.get(LAST_TURN) == f"{first.session_id}:1"
    assert await fake_redis.ttl(LAST_TURN) == EXTENDED_TTL
    # The answer to it is not stored, and opens no turn.
    await store.append(ALICE, "assistant", "đáp", message_id=8)
    second = await store.append(ALICE, "user", "muộn nữa", message_id=9)
    assert (second.superseded, second.previous) == (True, (first.session_id, 1))
    current = await store.append(ALICE, "user", "mới", message_id=11)
    assert current.previous == (second.session_id, 1)
    assert not any(s.previous_uncertain for s in (old, first, second, current))


async def test_ac14_late_turn_does_not_replace_one_of_the_new_session(store: SessionStore) -> None:
    await store.append(ALICE, "user", "cũ", message_id=5)
    await store.reset(ALICE, message_id=10)
    current = await store.append(ALICE, "user", "mới", message_id=11)
    late = await store.append(ALICE, "user", "muộn", message_id=9)
    assert (late.superseded, late.previous, late.previous_uncertain) == (True, None, True)
    assert await store.last_turn(ALICE) == (current.session_id, 1)


async def test_ac14_concurrent_turns_each_follow_another(
    store: SessionStore, conflicts: list[WatchError]
) -> None:
    sessions = await asyncio.gather(*(store.append(ALICE, "user", f"m{n}") for n in range(10)))
    assert conflicts
    # An attempt that stored no message must not have replaced the latest turn either.
    session_id = sessions[0].session_id
    followed = {session.turn: session.previous for session in sessions}
    assert followed == {1: None} | {turn: (session_id, turn - 1) for turn in range(2, 11)}
    assert await store.last_turn(ALICE) == (session_id, 10)


async def test_ac14_concurrent_superseded_turns_each_follow_another(
    store: SessionStore, conflicts: list[WatchError]
) -> None:
    await store.reset(ALICE, message_id=100)
    sessions = await asyncio.gather(
        *(store.append(ALICE, "user", f"m{n}", message_id=n) for n in range(5))
    )
    assert conflicts
    opened = {TurnRef(session.session_id, 1) for session in sessions}
    last = await store.last_turn(ALICE)
    assert {session.previous for session in sessions} == (opened - {last}) | {None}


LoseConfirmations = Callable[..., list[int]]


@pytest.fixture
def lose_confirmations(monkeypatch: pytest.MonkeyPatch) -> LoseConfirmations:
    """Let the next transactions succeed but report a conflict.

    redis-py does so if the connection breaks after EXEC was sent. ``then`` runs before the retry.
    """

    def lose(times: int = 1, then: Callable[[], Awaitable[object]] | None = None) -> list[int]:
        execute = Pipeline.execute
        lost: list[int] = []

        async def execute_and_lose(self: Any, *args: Any, **kwargs: Any) -> Any:
            result = await execute(self, *args, **kwargs)
            if len(lost) < times:
                lost.append(1)
                if then:
                    await then()
                raise WatchError
            return result

        monkeypatch.setattr(Pipeline, "execute", execute_and_lose)
        return lost

    return lose


@pytest.mark.parametrize("superseded", [False, True])
@pytest.mark.parametrize("times", [1, 3])
async def test_ac14_lost_confirmation_does_not_hide_the_turn_before(
    store: SessionStore, lose_confirmations: LoseConfirmations, superseded: bool, times: int
) -> None:
    first = await store.append(ALICE, "user", "một", message_id=1)
    if superseded:
        await store.reset(ALICE, message_id=10)
    lost = lose_confirmations(times)
    session = await store.append(ALICE, "user", "hai", message_id=2)
    # Without a stored session, every attempt is confirmed or lost anew.
    assert len(lost) == (times if superseded else 1)
    assert (session.superseded, session.previous_uncertain) == (superseded, False)
    assert session.previous == (first.session_id, 1)
    assert await store.last_turn(ALICE) == (session.session_id, session.turn)
    stored = await store.load(ALICE)
    assert contents(stored) == ([] if superseded else ["một", "hai"])
    if not superseded:
        assert session == stored.model_copy(update={"previous": session.previous})


@pytest.mark.parametrize("message_id", [None, 10])
async def test_ac14_session_ending_after_a_lost_confirmation(
    store: SessionStore, lose_confirmations: LoseConfirmations, message_id: int | None
) -> None:
    first = await store.append(ALICE, "user", "một", message_id=1)
    assert first.turn == 1
    lost = lose_confirmations(then=lambda: store.reset(ALICE, message_id=message_id))
    session = await store.append(ALICE, "user", "hai", message_id=2)
    assert lost
    assert (session.superseded, session.turn) == (message_id is not None, 1)
    assert (session.previous, session.previous_uncertain) == ((first.session_id, 1), False)
    assert await store.last_turn(ALICE) == (session.session_id, 1)


@pytest.mark.parametrize("raw", [None, "bi-mat"])
async def test_ac14_live_session_without_a_readable_last_turn(
    store: SessionStore, fake_redis: FakeAsyncRedis, raw: str | None
) -> None:
    """A session from before the key existed still tells its own latest turn."""

    async def lose_last_turn() -> None:
        await fake_redis.delete(LAST_TURN)
        if raw is not None:
            await fake_redis.set(LAST_TURN, raw)

    old = await chat(store, "một", "hai")
    await lose_last_turn()
    assert await store.last_turn(ALICE) == (old.session_id, 2)
    session = await store.append(ALICE, "user", "ba", message_id=11)
    assert (session.previous, session.previous_uncertain) == ((old.session_id, 2), False)
    assert await store.last_turn(ALICE) == (old.session_id, 3)

    # The turns of the current session are newer than a message from before the reset.
    await fake_redis.set(MARKER, 10)
    await lose_last_turn()
    late = await store.append(ALICE, "user", "muộn", message_id=9)
    assert (late.superseded, late.previous, late.previous_uncertain) == (True, None, True)
    assert await store.last_turn(ALICE) == (old.session_id, 3)


async def test_ac14_last_turn_lives_as_long_as_a_message_can_wait(
    fake_redis: FakeAsyncRedis, settings: Settings
) -> None:
    settings = settings.model_copy(
        update={"session_idle_timeout_minutes": 1, "user_lock_wait_seconds": 100}
    )
    store = SessionStore(fake_redis, settings)
    for role in ("user", "assistant"):
        await fake_redis.expire(LAST_TURN, 5)
        session = await store.append(ALICE, role, "chào")
        assert await fake_redis.ttl(LAST_TURN) == 160
    # The session has ended by itself, a message that was waiting then comes.
    await expire(fake_redis)
    assert (await store.append(ALICE, "user", "tiếp")).previous == (session.session_id, 1)
    await expire(fake_redis)
    await expire(fake_redis, LAST_TURN)
    assert (await store.append(ALICE, "user", "tiếp")).previous is None


async def test_last_turn_is_not_prolonged_without_the_session(
    store: SessionStore, fake_redis: FakeAsyncRedis
) -> None:
    session = await chat(store, "một", "hai")
    await fake_redis.expire(LAST_TURN, 100)
    await store.load(ALICE)
    await store.last_turn(ALICE)
    await store.set_reply_language(ALICE, Lang.EN)
    await store.remove_turn(ALICE, session.session_id, 1)
    await store.reset(ALICE, message_id=10)
    await store.append(ALICE, "assistant", "đáp muộn")
    assert await fake_redis.ttl(LAST_TURN) == 100


@pytest.mark.parametrize(
    "raw",
    ["", "bi-mat", "bi-mat:1", str(uuid4()), f"{uuid4()}:", f"{uuid4()}:bi-mat", ":1", "a:b:1"],
)
@pytest.mark.parametrize("superseded", [False, True])
async def test_unreadable_last_turn_counts_as_none(
    store: SessionStore,
    fake_redis: FakeAsyncRedis,
    log_capture: LogCapture,
    raw: str,
    superseded: bool,
) -> None:
    await fake_redis.set(MARKER, 10)
    await fake_redis.set(LAST_TURN, raw)
    assert await store.last_turn(ALICE) is None
    message_id = 9 if superseded else 11
    session = await store.append(ALICE, "user", "chào", message_id=message_id)
    assert (session.superseded, session.previous) == (superseded, None)
    assert await store.last_turn(ALICE) == (session.session_id, 1)
    assert [(r["event"], r["employee_id"]) for r in log_capture.records] == [
        ("session.last_turn_corrupt", ALICE)
    ] * 2
    assert "bi-mat" not in log_capture.text


SECRET = "noi-dung-bi-mat"
OLD_MESSAGE = {"role": "user", "content": SECRET, "ts": "2026-01-01T00:00:00+07:00"}


@pytest.mark.parametrize(
    "raw",
    [
        "",
        f'{{"messages": ["{SECRET}',  # truncated
        f'"{SECRET}"',
        "null",
        "[]",
        json.dumps({"session_id": SECRET, "turn": 1, "messages": []}),
        # Messages without turn numbers, as an older version might have stored them.
        json.dumps({"session_id": str(uuid4()), "turn": 1, "messages": [OLD_MESSAGE]}),
        json.dumps({"session_id": str(uuid4()), "turn": 1, "reply_language": SECRET}),
    ],
)
async def test_unreadable_session_is_replaced_without_leaking(
    store: SessionStore, fake_redis: FakeAsyncRedis, log_capture: LogCapture, raw: str
) -> None:
    await fake_redis.set(KEY, raw, ex=100)
    assert (await store.load(ALICE)).messages == []
    assert await store.remove_turn(ALICE, uuid4(), 1) == 0
    assert (await store.set_reply_language(ALICE, Lang.EN)).messages == []
    assert (await store.append(ALICE, "assistant", "đáp")).messages == []

    session = await store.append(ALICE, "user", "chào")
    assert (session.turn, contents(session)) == (1, ["chào"])
    assert await store.load(ALICE) == session
    assert await fake_redis.ttl(KEY) == TTL

    assert {(r["event"], r["employee_id"]) for r in log_capture.records} == {
        ("session.corrupt", ALICE)
    }
    assert SECRET not in log_capture.text


async def test_text_that_is_not_valid_unicode_is_stored(store: SessionStore) -> None:
    await store.append(ALICE, "user", "chào \ud83d!")
    assert contents(await store.load(ALICE)) == ["chào ?!"]


async def test_repr_does_not_show_content(store: SessionStore) -> None:
    assert "bí mật" not in repr(await store.append(ALICE, "user", "bí mật"))


async def test_works_with_client_returning_bytes(settings: Settings) -> None:
    async with FakeAsyncRedis() as redis:
        store = SessionStore(redis, settings)
        session = await chat(store, "chào")
        assert contents(await store.load(ALICE)) == ["chào", "re: chào"]
        assert await store.last_turn(ALICE) == (session.session_id, 1)
        assert (await store.append(ALICE, "user", "tiếp")).previous == (session.session_id, 1)
        # Bytes that are no text either.
        await redis.set(LAST_TURN, b"\xff:1")
        assert await store.last_turn(ALICE) == (session.session_id, 2)
