"""The harness itself, without PostgreSQL: a mistake in it could hide a failing acceptance test."""

import logging
from datetime import timedelta
from uuid import uuid4

import pytest
import structlog

from tests.acceptance.harness import (
    MARKER_END,
    MARKER_START,
    RedisNamespace,
    log_marker_scan,
    new_marker,
)

PREFIX = 1234567890123
OWN_ID = PREFIX * 100_000 + 7
OTHER_ID = (PREFIX + 1) * 100_000 + 7


@pytest.fixture
async def redis(open_redis):
    client = open_redis()
    own = RedisNamespace(client, PREFIX)
    yield client
    await own.delete()
    await RedisNamespace(client, PREFIX + 1).delete()
    await client.aclose()


def log_with_structlog(marker):
    structlog.get_logger().info("test.event", reason=marker)


def log_with_stdlib(marker):
    logging.getLogger("uvicorn.error").warning("message %s", marker)


@pytest.mark.parametrize("log", [log_with_structlog, log_with_stdlib])
def test_ac18_scan_finds_markers_of_both_logging_systems(log, log_capture):
    marker = new_marker()
    log_marker_scan(log_capture, [marker])
    log(marker)
    log_marker_scan(log_capture, [new_marker()])
    with pytest.raises(AssertionError, match=marker):
        log_marker_scan(log_capture, [new_marker(), marker])


@pytest.mark.parametrize("part", [slice(8), slice(-8, None)], ids=["start", "end"])
def test_ac18_scan_finds_a_message_cut_off_at_either_end(part, log_capture):
    marker = new_marker()
    log_with_structlog(f"{marker} Câu hỏi {marker}"[part])
    with pytest.raises(AssertionError):
        log_marker_scan(log_capture, [marker, MARKER_START, MARKER_END])


async def test_namespace_covers_every_kind_of_key(redis):
    own = RedisNamespace(redis, PREFIX)
    keys = [f"sess:{OWN_ID}", f"rl:m:{OWN_ID}:202601010000", f"xt:{OWN_ID}:{uuid4()}:1"]
    for key in keys:
        await redis.set(key, f"value of {key}")
    await redis.sadd(f"xtidx:{OWN_ID}", "member")
    assert len(await own.keys()) == 4
    content = await own.content()
    assert "member" in content and all(f"value of {key}" in content for key in keys)


async def test_only_own_keys_are_deleted_or_expired(redis):
    own = RedisNamespace(redis, PREFIX)
    others = [f"sess:{OTHER_ID}", f"unrelated:{uuid4()}"]
    try:
        for key in (f"sess:{OWN_ID}", *others):
            await redis.set(key, "value", ex=60)
        await own.advance(timedelta(minutes=2))
        assert await own.keys() == []
        await redis.set(f"sess:{OWN_ID}", "value")
        await own.delete()
        assert await own.keys() == []
        assert [await redis.get(key) for key in others] == [b"value"] * 2
        assert min([await redis.ttl(key) for key in others]) > 50
    finally:
        await redis.delete(*others)


async def test_advance_shortens_the_remaining_time(redis):
    own = RedisNamespace(redis, PREFIX)
    await redis.set(f"sess:{OWN_ID}", "value", ex=1800)
    await redis.set(f"anon:{OWN_ID}", "1", ex=60)
    await redis.set(f"kept:{OWN_ID}", "1")
    await own.advance(timedelta(seconds=60))
    assert 1730 < await redis.ttl(f"sess:{OWN_ID}") <= 1740
    assert not await redis.exists(f"anon:{OWN_ID}")
    assert await redis.ttl(f"kept:{OWN_ID}") == -1
