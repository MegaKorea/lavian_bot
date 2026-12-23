import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pytest
from fakeredis import FakeAsyncRedis
from redis.exceptions import ConnectionError as RedisConnectionError

from lavian.core.config import get_settings
from lavian.core.guards import (
    AnonThrottle,
    ApologyLimiter,
    RateLimiter,
    StartLimiter,
    UpdateDeduper,
    UserBusy,
    UserLock,
)
from tests.conftest import FrozenClock, LogCapture

ANA, BAO = 1, 2
LOCK, WAITING = f"lock:user:{ANA}", f"lockq:{ANA}"


@pytest.fixture(autouse=True)
def _fast_polling(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(UserLock, "POLL_SECONDS", 0.005)


async def _until(condition: Callable[[], Awaitable[object]]) -> None:
    for _ in range(1000):
        if await condition():
            return
        await asyncio.sleep(0.001)
    pytest.fail("condition not met in time")


class Holder:
    """A message that holds the lock until told to finish."""

    def __init__(self, lock: UserLock, employee_id: int = ANA, wait_seconds: float = 2) -> None:
        self._args = (lock, employee_id, wait_seconds)
        self.entered = asyncio.Event()
        self.finish = asyncio.Event()
        self.task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        lock, employee_id, wait_seconds = self._args
        async with lock.acquire(employee_id, wait_seconds):
            self.entered.set()
            await self.finish.wait()


async def _holder_and_waiter(redis: FakeAsyncRedis) -> tuple[UserLock, Holder, Holder]:
    lock = UserLock(redis)
    holder = Holder(lock)
    await holder.entered.wait()
    waiter = Holder(lock)
    await _until(lambda: redis.exists(WAITING))
    return lock, holder, waiter


# RateLimiter


async def test_ac16_minute_limit_blocks_11th_message(
    fake_redis: FakeAsyncRedis, frozen_clock: FrozenClock
) -> None:
    limiter = RateLimiter(fake_redis)
    frozen_clock.set(datetime.fromisoformat("2026-01-01T09:15:42.5+07:00"))
    for _ in range(10):
        decision = await limiter.hit(ANA, "minute")
        assert decision.allowed
        assert not decision.should_notify

    refused = await limiter.hit(ANA, "minute")
    assert not refused.allowed
    assert refused.limit == 10
    assert refused.reset_at.isoformat() == "2026-01-01T09:16:00+07:00"
    assert 0 < await fake_redis.ttl(f"rl:m:{ANA}:202601010915") <= 120

    frozen_clock.set(refused.reset_at)
    assert (await limiter.hit(ANA, "minute")).allowed


async def test_ac16_day_limit_blocks_101st_and_reset_at_is_local_midnight(
    fake_redis: FakeAsyncRedis, frozen_clock: FrozenClock
) -> None:
    limiter = RateLimiter(fake_redis)
    # Still 1 January in UTC, already 2 January in Ho Chi Minh City.
    frozen_clock.set(datetime(2026, 1, 1, 18, tzinfo=UTC))
    for _ in range(100):
        assert (await limiter.hit(ANA, "day")).allowed

    refused = await limiter.hit(ANA, "day")
    assert not refused.allowed
    assert refused.limit == 100
    assert refused.reset_at.isoformat() == "2026-01-03T00:00:00+07:00"
    assert 0 < await fake_redis.ttl(f"rl:d:{ANA}:20260102") <= 48 * 3600

    frozen_clock.set(refused.reset_at - timedelta(seconds=1))
    assert not (await limiter.hit(ANA, "day")).allowed
    frozen_clock.set(refused.reset_at)
    assert (await limiter.hit(ANA, "day")).allowed


async def test_ac16_concurrent_messages_cannot_exceed_limit(
    fake_redis: FakeAsyncRedis, frozen_clock: FrozenClock
) -> None:
    limiter = RateLimiter(fake_redis)
    decisions = await asyncio.gather(*(limiter.hit(ANA, "minute") for _ in range(25)))
    assert sum(decision.allowed for decision in decisions) == 10
    assert sum(decision.should_notify for decision in decisions) == 1


async def test_ac16_other_employee_not_affected(
    fake_redis: FakeAsyncRedis, frozen_clock: FrozenClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "1")
    monkeypatch.setenv("RATE_LIMIT_PER_DAY", "1")
    get_settings.cache_clear()
    limiter = RateLimiter(fake_redis)
    for kind in ("minute", "day"):
        assert (await limiter.hit(ANA, kind)).allowed
        assert not (await limiter.hit(ANA, kind)).allowed
        assert (await limiter.hit(BAO, kind)).allowed


async def test_ac16_notify_once_per_window(
    fake_redis: FakeAsyncRedis, frozen_clock: FrozenClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "1")
    monkeypatch.setenv("RATE_LIMIT_PER_DAY", "1")
    get_settings.cache_clear()
    limiter = RateLimiter(fake_redis)

    async def notices(kind: str, employee_id: int = ANA) -> list[bool]:
        return [
            (await limiter.hit(employee_id, kind)).should_notify  # type: ignore[arg-type]
            for _ in range(4)
        ]

    assert await notices("minute") == [False, True, False, False]
    # The day quota and other employees have their own notice.
    assert await notices("day") == [False, True, False, False]
    assert await notices("minute", BAO) == [False, True, False, False]
    frozen_clock.advance(timedelta(minutes=1))
    assert await notices("minute") == [False, True, False, False]


async def test_ac16_notify_every_time_when_notify_once_disabled(
    fake_redis: FakeAsyncRedis, frozen_clock: FrozenClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "1")
    monkeypatch.setenv("RATE_LIMIT_NOTIFY_ONCE", "false")
    get_settings.cache_clear()
    limiter = RateLimiter(fake_redis)
    notices = [(await limiter.hit(ANA, "minute")).should_notify for _ in range(4)]
    assert notices == [False, True, True, True]


# UpdateDeduper


async def test_dedupe_second_delivery_rejected(fake_redis: FakeAsyncRedis) -> None:
    deduper = UpdateDeduper(fake_redis)
    results = await asyncio.gather(*(deduper.first_time(10) for _ in range(5)))
    assert sorted(results) == [False, False, False, False, True]
    assert await deduper.first_time(11)
    assert 0 < await fake_redis.ttl("tg:upd:10") <= 86400


# UserLock


@pytest.mark.usefixtures("settings")
async def test_user_lock_serializes_same_user(fake_redis: FakeAsyncRedis) -> None:
    lock = UserLock(fake_redis)
    events: list[str] = []

    async def process(name: str) -> None:
        async with lock.acquire(ANA):
            events.append(f"{name} start")
            await asyncio.sleep(0.02)
            events.append(f"{name} end")

    await asyncio.gather(process("first"), process("second"))
    assert events == ["first start", "first end", "second start", "second end"]
    assert await fake_redis.keys() == []


async def test_user_lock_second_waiter_gets_busy_immediately(fake_redis: FakeAsyncRedis) -> None:
    lock, holder, waiter = await _holder_and_waiter(fake_redis)
    async with asyncio.timeout(0.5):
        with pytest.raises(UserBusy):
            async with lock.acquire(ANA, 30):
                pytest.fail("must not run")

    # The refused message must not have freed the waiter's place.
    with pytest.raises(UserBusy):
        async with lock.acquire(ANA, 30):
            pytest.fail("must not run")
    assert not waiter.entered.is_set()

    holder.finish.set()
    await waiter.entered.wait()
    assert await fake_redis.exists(WAITING) == 0
    waiter.finish.set()
    await waiter.task


async def test_user_lock_allows_one_waiter_under_concurrency(fake_redis: FakeAsyncRedis) -> None:
    lock = UserLock(fake_redis)
    running = processed = 0

    async def process() -> None:
        nonlocal running, processed
        async with lock.acquire(ANA, 2):
            running += 1
            assert running == 1
            await asyncio.sleep(0.05)
            running -= 1
            processed += 1

    results = await asyncio.gather(*(process() for _ in range(20)), return_exceptions=True)
    assert processed == 2
    assert sum(isinstance(result, UserBusy) for result in results) == 18
    assert await fake_redis.keys() == []


async def test_user_lock_newcomer_cannot_overtake_waiter(
    fake_redis: FakeAsyncRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(UserLock, "POLL_SECONDS", 0.1)
    lock, holder, waiter = await _holder_and_waiter(fake_redis)
    holder.finish.set()
    await holder.task
    # The lock is free, but the waiter only notices at its next poll.
    assert await fake_redis.exists(LOCK) == 0
    with pytest.raises(UserBusy):
        async with lock.acquire(ANA, 2):
            pytest.fail("must not run")
    waiter.finish.set()
    await waiter.task
    assert waiter.entered.is_set()


async def test_user_lock_wait_timeout_raises_busy(
    fake_redis: FakeAsyncRedis, settings: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = UserLock(fake_redis)
    async with lock.acquire(ANA):
        with pytest.raises(UserBusy):
            async with lock.acquire(ANA, 0.03):
                pytest.fail("must not run")
        assert await fake_redis.exists(WAITING) == 0
        assert await fake_redis.exists(LOCK) == 1

        # Without an explicit value the setting applies.
        monkeypatch.setattr(settings, "user_lock_wait_seconds", 0.03)
        async with asyncio.timeout(1):
            with pytest.raises(UserBusy):
                async with lock.acquire(ANA):
                    pytest.fail("must not run")


async def test_user_lock_waiter_counter_released_on_error(
    fake_redis: FakeAsyncRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = UserLock(fake_redis)
    async with lock.acquire(ANA, 2):
        enter = lock._enter

        async def answer_lost(**kwargs: object) -> None:
            await enter(**kwargs)  # type: ignore[arg-type]
            raise RedisConnectionError

        monkeypatch.setattr(lock, "_enter", answer_lost)
        with pytest.raises(RedisConnectionError):
            async with lock.acquire(ANA, 2):
                pytest.fail("must not run")
        assert await fake_redis.exists(WAITING) == 0
        assert await fake_redis.exists(LOCK) == 1


async def test_user_lock_waiter_counter_released_on_cancel(fake_redis: FakeAsyncRedis) -> None:
    _, holder, waiter = await _holder_and_waiter(fake_redis)
    waiter.task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter.task
    assert await fake_redis.keys() == [LOCK]
    holder.finish.set()
    await holder.task


@pytest.mark.parametrize("cancels", [1, 2])
async def test_user_lock_released_when_holder_is_cancelled(
    fake_redis: FakeAsyncRedis, cancels: int
) -> None:
    holder = Holder(UserLock(fake_redis))
    await holder.entered.wait()
    for _ in range(cancels):
        holder.task.cancel()
        await asyncio.sleep(0)  # the second one interrupts the release
    with pytest.raises(asyncio.CancelledError):
        await holder.task

    async def released() -> bool:
        return await fake_redis.keys() == []

    await _until(released)


async def test_user_lock_released_when_block_fails(fake_redis: FakeAsyncRedis) -> None:
    with pytest.raises(ValueError, match="boom"):
        async with UserLock(fake_redis).acquire(ANA, 2):
            raise ValueError("boom")
    assert await fake_redis.keys() == []


async def test_user_lock_release_keeps_lock_of_next_holder(fake_redis: FakeAsyncRedis) -> None:
    lock = UserLock(fake_redis)
    async with lock.acquire(ANA, 2):
        # The first block outlives its TTL; others take both keys.
        await fake_redis.set(LOCK, "next-holder")
        await fake_redis.set(WAITING, "next-waiter")
    assert await fake_redis.get(LOCK) == "next-holder"
    assert await fake_redis.get(WAITING) == "next-waiter"


async def test_user_lock_recovers_after_crash(fake_redis: FakeAsyncRedis) -> None:
    lock, holder, waiter = await _holder_and_waiter(fake_redis)
    for key in (LOCK, WAITING):
        assert 0 < await fake_redis.ttl(key) <= 60
    holder.finish.set()
    waiter.finish.set()
    await asyncio.gather(holder.task, waiter.task)

    # Keys left by a dead process, close to their expiry.
    await fake_redis.set(LOCK, "dead-holder", px=40)
    await fake_redis.set(WAITING, "dead-waiter", px=20)
    with pytest.raises(UserBusy):
        async with lock.acquire(ANA, 2):
            pytest.fail("must not run")
    await asyncio.sleep(0.03)
    async with lock.acquire(ANA, 2):
        assert await fake_redis.get(LOCK) != "dead-holder"
    assert await fake_redis.keys() == []


async def test_user_lock_wait_may_exceed_slot_ttl(fake_redis: FakeAsyncRedis) -> None:
    _, holder, waiter = await _holder_and_waiter(fake_redis)
    await fake_redis.expire(WAITING, 5)

    async def renewed() -> bool:
        return int(await fake_redis.ttl(WAITING)) > 5

    await _until(renewed)
    holder.finish.set()
    waiter.finish.set()
    await asyncio.gather(holder.task, waiter.task)


async def test_user_lock_failed_release_does_not_hide_result(
    fake_redis: FakeAsyncRedis, monkeypatch: pytest.MonkeyPatch, log_capture: LogCapture
) -> None:
    lock = UserLock(fake_redis)

    async def fail(**_: object) -> None:
        raise RedisConnectionError

    monkeypatch.setattr(lock, "_leave", fail)
    with pytest.raises(ValueError, match="boom"):
        async with lock.acquire(ANA, 2):
            raise ValueError("boom")
    (record,) = log_capture.records
    assert record["event"] == "user_lock.release_failed"
    assert record["employee_id"] == ANA
    assert record["error_type"] == "ConnectionError"


async def test_user_lock_does_not_block_other_users(fake_redis: FakeAsyncRedis) -> None:
    lock = UserLock(fake_redis)
    async with lock.acquire(ANA, 0), lock.acquire(BAO, 0):
        assert await fake_redis.exists(LOCK, f"lock:user:{BAO}") == 2


# AnonThrottle and StartLimiter


@pytest.mark.usefixtures("settings")
async def test_anon_throttle_once_per_window(fake_redis: FakeAsyncRedis) -> None:
    throttle = AnonThrottle(fake_redis)
    assert await throttle.allow(501)
    assert not await throttle.allow(501)
    assert await throttle.allow(502)
    assert 0 < await fake_redis.ttl("anon:501") <= 60
    await fake_redis.delete("anon:501")  # the window is over
    assert await throttle.allow(501)


@pytest.mark.usefixtures("fake_env")
async def test_anon_throttle_disabled_when_zero(
    fake_redis: FakeAsyncRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FIXED_REPLY_THROTTLE_SECONDS", "0")
    throttle = AnonThrottle(fake_redis)
    assert [await throttle.allow(501) for _ in range(3)] == [True, True, True]


async def test_start_limiter_allows_5_per_minute_per_telegram_id(
    fake_redis: FakeAsyncRedis, frozen_clock: FrozenClock
) -> None:
    limiter = StartLimiter(fake_redis)
    assert [await limiter.allow(501) for _ in range(7)] == [True] * 5 + [False] * 2
    assert 0 < await fake_redis.ttl("rl:s:501:202601010000") <= 120
    frozen_clock.advance(timedelta(minutes=1))
    assert await limiter.allow(501)


async def test_start_limiter_other_telegram_id_not_affected(
    fake_redis: FakeAsyncRedis, frozen_clock: FrozenClock
) -> None:
    limiter = StartLimiter(fake_redis)
    for _ in range(6):
        await limiter.allow(501)
    assert not await limiter.allow(501)
    assert await limiter.allow(502)


# ApologyLimiter


def test_ac17_apologies_are_limited_per_user_and_minute(frozen_clock: FrozenClock) -> None:
    settings = get_settings().model_copy(update={"rate_limit_per_minute": 2})
    limiter = ApologyLimiter(settings)
    assert [limiter.allow(ANA) for _ in range(4)] == [True, True, False, False]
    assert limiter.allow(BAO)
    frozen_clock.advance(timedelta(seconds=59))
    assert not limiter.allow(ANA)
    frozen_clock.advance(timedelta(seconds=1))
    assert [limiter.allow(ANA) for _ in range(3)] == [True, True, False]


def test_ac17_apology_counters_do_not_pile_up(frozen_clock: FrozenClock) -> None:
    limiter = ApologyLimiter(get_settings())
    for user in range(1000):
        limiter.allow(user)
    frozen_clock.advance(timedelta(minutes=1))
    limiter.allow(ANA)
    assert len(limiter._counts) == 1
