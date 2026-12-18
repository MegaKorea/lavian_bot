"""The shared test harness itself."""

import asyncio

import fakeredis
import pytest
from redis.exceptions import WatchError


async def test_fake_redis_supports_needed_commands(fake_redis: fakeredis.FakeAsyncRedis) -> None:
    await fake_redis.set("k", "v", ex=5)
    assert await fake_redis.get("k") == "v"
    assert 0 < await fake_redis.ttl("k") <= 5
    assert await fake_redis.incr("n") == 1
    async with fake_redis.pipeline(transaction=True) as pipe:
        assert await pipe.sadd("s", "a").expire("s", 10).execute() == [1, True]


async def test_fake_redis_watch_detects_concurrent_write(
    fake_redis: fakeredis.FakeAsyncRedis,
) -> None:
    async with fake_redis.pipeline(transaction=True) as pipe:
        await pipe.watch("k")
        await fake_redis.set("k", "other")
        pipe.multi()
        pipe.set("k", "mine")
        with pytest.raises(WatchError):
            await pipe.execute()
    assert await fake_redis.get("k") == "other"


async def test_fake_redis_runs_lua(fake_redis: fakeredis.FakeAsyncRedis) -> None:
    """Needed for locks released by a compare-and-delete script."""
    script = (
        "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) end "
        "return 0"
    )
    await fake_redis.set("lock", "mine")
    assert await fake_redis.eval(script, 1, "lock", "other") == 0
    assert await fake_redis.get("lock") == "mine"
    assert await fake_redis.eval(script, 1, "lock", "mine") == 1
    assert await fake_redis.get("lock") is None


@pytest.mark.parametrize("run", [1, 2])
async def test_fake_redis_starts_empty(fake_redis: fakeredis.FakeAsyncRedis, run: int) -> None:
    assert await fake_redis.keys() == []
    await fake_redis.set("k", run)


async def test_async_tests_need_no_decorator() -> None:
    assert asyncio.get_running_loop().is_running()


def test_markers_registered(pytestconfig: pytest.Config) -> None:
    names = {line.partition(":")[0] for line in pytestconfig.getini("markers")}
    assert {"db", "llm_eval"} <= names
