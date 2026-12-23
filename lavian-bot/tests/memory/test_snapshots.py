"""Snapshots, the memory lock and pending forget targets (AC-10, AC-13, AC-14)."""

import asyncio
from datetime import timedelta
from uuid import UUID

import fakeredis
import pytest
from pydantic import ValidationError
from redis.asyncio.lock import Lock
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from redis.exceptions import WatchError

from lavian.core.guards import UserLock
from lavian.memory.long_term.snapshots import (
    ExtractionSnapshotStore,
    MemoryLockTimeout,
    MemoryWriteLock,
    PendingForgetStore,
)

S1 = UUID(int=1)
S2 = UUID(int=2)
TTL = 3600


def key(employee_id: int, session_id: UUID, turn: int) -> str:
    return f"xt:{employee_id}:{session_id}:{turn}"


@pytest.fixture
def store(fake_redis, settings) -> ExtractionSnapshotStore:
    return ExtractionSnapshotStore(fake_redis, settings)


@pytest.fixture
def lock(fake_redis, settings) -> MemoryWriteLock:
    return MemoryWriteLock(fake_redis, settings)


@pytest.fixture
def pending(fake_redis) -> PendingForgetStore:
    return PendingForgetStore(fake_redis)


def customize_pipelines(monkeypatch, redis, customize) -> list[bool]:
    """Call `customize(pipe)` on every new pipeline; return the `transaction` arguments."""
    original = redis.pipeline
    transactions = []

    def pipeline(transaction=True, **kwargs):
        transactions.append(transaction)
        pipe = original(transaction=transaction, **kwargs)
        customize(pipe)
        return pipe

    monkeypatch.setattr(redis, "pipeline", pipeline)
    return transactions


# --- Snapshots --------------------------------------------------------------------------


async def test_snapshot_put_writes_key_index_and_ttl_in_one_transaction(
    store, fake_redis, monkeypatch
):
    transactions = customize_pipelines(monkeypatch, fake_redis, lambda pipe: None)
    await store.put(1, S1, 1, "u", "a")
    assert transactions == [True]
    assert await fake_redis.smembers("xtidx:1") == {key(1, S1, 1)}
    assert 0 < await fake_redis.ttl(key(1, S1, 1)) <= TTL
    assert TTL < await fake_redis.ttl("xtidx:1") <= TTL + 60


async def test_failure_while_queueing_put_writes_nothing(store, fake_redis, monkeypatch):
    def break_expire(pipe):
        def expire(*args):
            raise ConnectionError

        pipe.expire = expire

    customize_pipelines(monkeypatch, fake_redis, break_expire)
    with pytest.raises(ConnectionError):
        await store.put(1, S1, 1, "u", "a")
    assert await fake_redis.keys() == []


async def test_get_returns_what_was_put(store, frozen_clock):
    user_text = 'Tie\u0302\u0301ng Vie\u0323\u0302t \U0001f600\u200b\n"quoted" \\ \x00'
    await store.put(1, S1, 1, user_text, "trả lời")
    snapshot = await store.get(1, S1, 1)
    assert (snapshot.user_text, snapshot.assistant_text) == (user_text, "trả lời")
    assert snapshot.at == frozen_clock.current
    assert snapshot.at.utcoffset() == timedelta(hours=7)
    for other in [(1, S1, 2), (2, S1, 1), (1, S2, 1)]:
        assert await store.get(*other) is None


async def test_text_that_is_not_valid_unicode_is_stored(store):
    await store.put(1, S1, 1, "a\ud800b", "\udfff")
    snapshot = await store.get(1, S1, 1)
    assert (snapshot.user_text, snapshot.assistant_text) == ("a?b", "?")


async def test_ac18_snapshot_text_is_not_in_repr_or_errors(store, fake_redis):
    await store.put(1, S1, 1, "bí mật", "bí mật")
    assert "bí mật" not in repr(await store.get(1, S1, 1))
    await fake_redis.set(key(1, S1, 1), '{"user_text": "bí mật"}')
    with pytest.raises(ValidationError) as error:
        await store.get(1, S1, 1)
    assert "bí mật" not in str(error.value)


async def test_ac13_snapshot_index_outlives_newest_snapshot(store, fake_redis, advance_redis):
    await store.put(1, S1, 1, "u", "a")
    advance_redis(50 * 60)
    await store.put(1, S1, 2, "u", "a")
    assert await fake_redis.ttl("xtidx:1") > await fake_redis.ttl(key(1, S1, 2)) > TTL - 10
    advance_redis(20 * 60)
    assert await store.get(1, S1, 1) is None
    assert await store.get(1, S1, 2) is not None
    # Turn 1 is still listed but no longer exists: only deleted snapshots are counted.
    assert await fake_redis.scard("xtidx:1") == 2
    assert await store.delete_all(1) == 1
    assert await fake_redis.keys() == []


async def test_every_put_refreshes_the_index(store, fake_redis, advance_redis):
    for turn in (1, 2, 3):
        await store.put(1, S1, turn, "u", "a")
        assert TTL + 50 < await fake_redis.ttl("xtidx:1") <= TTL + 60
        assert set(await fake_redis.keys("xt:*")) == await fake_redis.smembers("xtidx:1")
        advance_redis(600)


async def test_snapshot_ttl_comes_from_settings(fake_redis, settings, advance_redis):
    settings.memory_snapshot_ttl_seconds = 120
    store = ExtractionSnapshotStore(fake_redis, settings)
    await store.put(1, S1, 1, "u", "a")
    assert 110 < await fake_redis.ttl(key(1, S1, 1)) <= 120
    assert 170 < await fake_redis.ttl("xtidx:1") <= 180
    advance_redis(121)
    assert await store.get(1, S1, 1) is None


async def test_delete_removes_index_entry(store, fake_redis, monkeypatch):
    for snapshot in [(1, S1, 1), (1, S1, 2), (1, S2, 1), (2, S1, 1)]:
        await store.put(*snapshot, "u", "a")
    transactions = customize_pipelines(monkeypatch, fake_redis, lambda pipe: None)
    await store.delete(1, S1, 1)
    assert transactions == [True]
    await store.delete(1, S1, 1)
    await store.delete(3, S1, 9)
    assert await fake_redis.smembers("xtidx:1") == {key(1, S1, 2), key(1, S2, 1)}
    assert await fake_redis.smembers("xtidx:2") == {key(2, S1, 1)}
    assert set(await fake_redis.keys("xt:*")) == {key(1, S1, 2), key(1, S2, 1), key(2, S1, 1)}


@pytest.mark.parametrize("decode_responses", [True, False])
async def test_ac13_delete_all_only_touches_the_employee(settings, decode_responses):
    # The application's client returns bytes.
    redis = fakeredis.FakeAsyncRedis(
        server=fakeredis.FakeServer(), decode_responses=decode_responses
    )
    store = ExtractionSnapshotStore(redis, settings)
    for snapshot in [(1, S1, 1), (1, S1, 2), (1, S2, 1), (2, S1, 1), (2, S1, 2), (11, S1, 1)]:
        await store.put(*snapshot, "u", "a")
    assert await store.delete_all(1) == 3
    assert await store.delete_all(1) == 0
    assert await store.delete_all(99) == 0
    assert not await redis.exists("xtidx:1")
    for kept in [(2, S1, 1), (2, S1, 2), (11, S1, 1)]:
        assert await store.get(*kept) is not None
    await redis.aclose()


async def test_ac13_delete_all_ignores_foreign_index_members(store, fake_redis):
    foreign = [key(2, S1, 1), "sess:1", "memlock:1"]
    for name in foreign:
        await fake_redis.set(name, "x")
    await fake_redis.sadd("xtidx:1", *foreign)
    assert await store.delete_all(1) == 0
    assert sorted(await fake_redis.keys()) == sorted(foreign)


@pytest.fixture
async def put_during_delete_all(settings, monkeypatch):
    """Store in which a snapshot is written after each of the first reads of the index."""
    server = fakeredis.FakeServer()
    redis = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
    other = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
    writer = ExtractionSnapshotStore(other, settings)
    await writer.put(1, S1, 1, "u", "a")

    def create(races: int):
        reads = []

        def race(pipe):
            read = pipe.smembers

            async def smembers(name):
                members = await read(name)
                reads.append(name)
                if len(reads) <= races:
                    await writer.put(1, S1, 1 + len(reads), "u", "a")
                return members

            pipe.smembers = smembers

        customize_pipelines(monkeypatch, redis, race)
        return ExtractionSnapshotStore(redis, settings), other, reads

    yield create
    await redis.aclose()
    await other.aclose()


async def test_ac13_delete_all_retries_when_put_races(put_during_delete_all):
    store, redis, reads = put_during_delete_all(races=1)
    assert await store.delete_all(1) == 2
    assert len(reads) == 2
    assert await redis.keys() == []


async def test_ac13_delete_all_raises_when_put_always_races(put_during_delete_all):
    store, redis, reads = put_during_delete_all(races=100)
    with pytest.raises(WatchError):
        await store.delete_all(1)
    assert len(reads) == 5
    assert await redis.exists(key(1, S1, 1))


# --- Deletion mark ----------------------------------------------------------------------


@pytest.fixture(params=[True, False], ids=["str", "bytes"])
async def two_stores(settings, request):
    """Two clients of one Redis; the application's client returns bytes."""
    server = fakeredis.FakeServer()
    clients = [
        fakeredis.FakeAsyncRedis(server=server, decode_responses=request.param) for _ in range(2)
    ]
    yield [ExtractionSnapshotStore(client, settings) for client in clients]
    for client in clients:
        await client.aclose()


@pytest.mark.parametrize("deleted_before", [False, True])
async def test_ac13_put_is_refused_only_after_a_newer_deletion(two_stores, deleted_before):
    store, other = two_stores
    if deleted_before:
        await other.mark_deletion(1)
    begun = await store.read_deletion_mark(1)
    assert (begun.token is not None) == deleted_before
    await other.mark_deletion(2)
    assert await store.put(1, S1, 1, "u", "a", begun=begun) is True
    await other.mark_deletion(1)
    assert await store.put(1, S1, 2, "u", "a", begun=begun) is False
    assert await store.get(1, S1, 1) is not None and await store.get(1, S1, 2) is None
    assert await store.redis.scard("xtidx:1") == 1
    assert await store.put(1, S1, 3, "u", "a", begun=await store.read_deletion_mark(1)) is True
    assert await store.put(1, S1, 4, "u", "a") is True, "no mark, no check"


async def test_ac13_token_that_expired_during_the_turn_does_not_refuse(
    store, fake_redis, advance_redis
):
    await store.mark_deletion(1)
    begun = await store.read_deletion_mark(1)
    advance_redis(store.deletion_ttl + 1)
    assert await fake_redis.get("memdel:1") is None
    assert await store.put(1, S1, 1, "u", "a", begun=begun) is True


async def test_ac13_deletion_mark_outlives_the_longest_turn(settings, fake_redis, advance_redis):
    settings.user_lock_wait_seconds = 500
    store = ExtractionSnapshotStore(fake_redis, settings)
    begun = await store.read_deletion_mark(1)
    await store.mark_deletion(1)
    advance_redis(500 + UserLock.TTL_SECONDS + 5)
    assert await store.put(1, S1, 1, "u", "a", begun=begun) is False


async def test_checked_put_writes_key_index_and_ttl_in_one_transaction(
    store, fake_redis, monkeypatch
):
    begun, executed = await store.read_deletion_mark(1), []

    def record(pipe):
        execute = pipe.execute

        async def recorded():
            executed.append([command[0][0] for command in pipe.command_stack])
            return await execute()

        pipe.execute = recorded

    customize_pipelines(monkeypatch, fake_redis, record)
    assert await store.put(1, S1, 1, "u", "a", begun=begun)
    assert executed == [["SET", "SADD", "EXPIRE"]]
    assert await fake_redis.smembers("xtidx:1") == {key(1, S1, 1)}
    assert TTL < await fake_redis.ttl("xtidx:1") <= TTL + 60


def act_before_execute(monkeypatch, store, action):
    """Run `action` between the check of each put and its write; return a list of the calls."""
    calls = []

    def customize(pipe):
        execute = pipe.execute

        async def late():
            calls.append(None)
            await action()
            return await execute()

        pipe.execute = late

    customize_pipelines(monkeypatch, store.redis, customize)
    return calls


async def test_ac13_deletion_between_check_and_write_stores_nothing(two_stores, monkeypatch):
    store, other = two_stores
    begun = await store.read_deletion_mark(1)

    async def delete():
        await other.mark_deletion(1)
        await other.delete_all(1)

    calls = act_before_execute(monkeypatch, store, delete)
    assert await store.put(1, S1, 1, "u", "a", begun=begun) is False
    assert len(calls) == 1
    assert await store.get(1, S1, 1) is None and not await store.redis.exists("xtidx:1")


async def test_ac13_put_that_always_conflicts_stores_nothing(two_stores, monkeypatch):
    store, other = two_stores
    await other.mark_deletion(1)
    begun = await store.read_deletion_mark(1)

    async def rewrite_the_same_token():
        await other.redis.set("memdel:1", begun.token)

    calls = act_before_execute(monkeypatch, store, rewrite_the_same_token)
    with pytest.raises(WatchError):
        await store.put(1, S1, 1, "u", "a", begun=begun)
    assert len(calls) == store.MAX_ATTEMPTS
    assert await store.get(1, S1, 1) is None and not await store.redis.exists("xtidx:1")


async def test_ac14_delete_all_alone_does_not_refuse_later_snapshots(store):
    begun = await store.read_deletion_mark(1)
    await store.delete_all(1)
    assert await store.put(1, S1, 1, "u", "a", begun=begun) is True


# --- Lock -------------------------------------------------------------------------------


async def test_lock_timeout_raises_and_body_not_run(lock, fake_redis):
    lock.wait = 0.15
    async with lock(1):
        token = await fake_redis.get("memlock:1")
        with pytest.raises(MemoryLockTimeout):
            async with lock(1):
                pytest.fail("entered a busy lock")
        assert token and await fake_redis.get("memlock:1") == token


def test_lock_wait_comes_from_settings(lock, settings):
    assert lock.wait == settings.memory_lock_wait_seconds == 10


async def test_lock_is_released_after_the_body_also_when_it_fails(lock, fake_redis):
    async with lock(1):
        pass
    assert not await fake_redis.exists("memlock:1")
    with pytest.raises(LookupError):
        async with lock(1):
            raise LookupError
    assert not await fake_redis.exists("memlock:1")


async def test_lock_is_released_when_the_body_is_cancelled(lock, fake_redis):
    entered = asyncio.Event()

    async def hold():
        async with lock(1):
            entered.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(hold())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not await fake_redis.exists("memlock:1")


async def test_lock_released_only_by_owner_token(lock, fake_redis, log_capture):
    first = lock(1)
    await first.__aenter__()
    await fake_redis.delete("memlock:1")  # its lifetime is over
    async with lock(1):
        token = await fake_redis.get("memlock:1")
        await first.__aexit__(None, None, None)
        assert await fake_redis.get("memlock:1") == token
    [record] = log_capture.records
    assert (record["event"], record["employee_id"]) == ("memory.lock.expired", 1)


async def test_error_of_the_body_survives_an_expired_lock(lock, fake_redis):
    with pytest.raises(LookupError):
        async with lock(1):
            await fake_redis.delete("memlock:1")
            raise LookupError


@pytest.fixture(params=[RedisConnectionError, RedisTimeoutError])
def failing_release(request, monkeypatch) -> type[Exception]:
    """Redis is lost while the block runs, so that the lock cannot be released."""

    async def fail(lock):
        raise request.param("redis://:brSECRET@localhost")

    monkeypatch.setattr(Lock, "release", fail)
    return request.param


async def test_lock_release_failure_keeps_the_result(
    lock, fake_redis, failing_release, log_capture
):
    async def work():
        async with lock(1):
            return "result"

    assert await work() == "result"
    [record] = log_capture.records
    assert (record["event"], record["employee_id"]) == ("memory.lock.release_failed", 1)
    assert (record["error_type"], record["level"]) == (failing_release.__name__, "warning")
    assert "SECRET" not in log_capture.text
    # Left to expire.
    assert 0 < await fake_redis.ttl("memlock:1") <= lock.TTL_SECONDS


async def test_lock_release_failure_keeps_the_error(lock, failing_release, log_capture):
    with pytest.raises(LookupError):
        async with lock(1):
            raise LookupError
    assert [record["event"] for record in log_capture.records] == ["memory.lock.release_failed"]


async def test_lock_release_failure_keeps_the_cancellation(lock, failing_release, log_capture):
    entered = asyncio.Event()

    async def hold():
        async with lock(1):
            entered.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(hold())
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert task.cancelled()
    assert [record["event"] for record in log_capture.records] == ["memory.lock.release_failed"]


async def test_lock_release_failure_does_not_hide_a_timeout(lock, failing_release):
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.05), lock(1):
            await asyncio.Event().wait()


async def test_redis_lost_before_the_body_is_an_error(settings):
    server = fakeredis.FakeServer()
    redis = fakeredis.FakeAsyncRedis(server=server)
    server.connected = False
    with pytest.raises(RedisConnectionError):
        async with MemoryWriteLock(redis, settings)(1):
            pytest.fail("entered without the lock")
    await redis.aclose()


async def test_waiter_enters_after_the_release(lock):
    lock.wait = 2
    entered = asyncio.Event()

    async def hold():
        async with lock(1):
            entered.set()
            await asyncio.sleep(0.15)

    holder = asyncio.create_task(hold())
    await entered.wait()
    async with lock(1):
        assert holder.done() or await holder is None


async def test_lock_admits_one_body_at_a_time(lock):
    inside = 0
    most = 0

    async def work():
        nonlocal inside, most
        async with lock(1):
            inside += 1
            most = max(most, inside)
            for _ in range(5):
                await asyncio.sleep(0)
            inside -= 1

    await asyncio.gather(*(work() for _ in range(10)))
    assert most == 1


async def test_lock_is_per_employee_and_expires(lock, fake_redis):
    async with lock(1), lock(2):
        assert set(await fake_redis.keys()) == {"memlock:1", "memlock:2"}
        assert 0 < await fake_redis.ttl("memlock:1") <= 30


# --- Pending forget targets -------------------------------------------------------------


async def test_pending_forget_store_ids_only_ttl_and_clear(pending, fake_redis, advance_redis):
    await pending.add(1, S1, 3)
    assert await fake_redis.ttl("dnr:1") == 86400
    advance_redis(3600)
    await pending.add(1, S1, 3)
    await pending.add(1, S1, 4)
    assert await fake_redis.ttl("dnr:1") == 86400
    assert await fake_redis.smembers("dnr:1") == {f"{S1}:3", f"{S1}:4"}
    await pending.add(2, S2, 1)
    await pending.clear(1)
    await pending.clear(1)
    await pending.clear(99)
    assert await pending.members(1) == []
    assert await pending.members(2) == [(S2, 1)]


async def test_malformed_pending_targets_are_skipped(pending, fake_redis):
    await pending.add(1, S1, 3)
    await fake_redis.sadd("dnr:1", "malformed", "x:1", f"{S1}:abc", f"{S1}:1:2", "")
    assert await pending.members(1) == [(S1, 3)]
