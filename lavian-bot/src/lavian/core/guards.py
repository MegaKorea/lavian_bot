"""Redis guards: quotas, duplicate updates, per-employee ordering, reply throttling.

`ApologyLimiter` alone counts in memory, as it is needed when Redis is down. Limits are read from
the settings on every call; the current time comes from `clock`.
"""

import asyncio
import secrets
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from enum import IntEnum
from typing import Final, Literal

import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError

from lavian.core import clock
from lavian.core.config import Settings, get_settings

_MINUTE_FORMAT: Final = "%Y%m%d%H%M"
_DAY_FORMAT: Final = "%Y%m%d"
_MINUTE_TTL: Final = 120
_DAY_TTL: Final = 48 * 3600
_UPDATE_TTL: Final = 24 * 3600

_log = structlog.get_logger(__name__)


async def _count(redis: Redis, key: str, ttl_seconds: int) -> int:
    """Count one hit; MULTI/EXEC so that a counter never stays without an expiry."""
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incr(key)
        pipe.expire(key, ttl_seconds)
        count, _ = await pipe.execute()
    return int(count)


@dataclass(frozen=True)
class RateDecision:
    """Outcome of one hit. ``should_notify`` is only ever True for a refused hit."""

    allowed: bool
    limit: int
    reset_at: datetime
    should_notify: bool


class RateLimiter:
    """Messages per employee and fixed window (minute or day of ``TIMEZONE``), AC-16."""

    def __init__(self, redis: Redis, settings: Settings | None = None) -> None:
        self._settings = settings
        self._redis = redis

    async def hit(
        self, employee_id: int, kind: Literal["minute", "day", "documents"]
    ) -> RateDecision:
        """Count one message and tell whether it is within the quota."""
        settings = self._settings or get_settings()
        now = clock.now()
        if kind != "day":
            limit, ttl = settings.rate_limit_per_minute, _MINUTE_TTL
            window = now.strftime(_MINUTE_FORMAT)
            prefix = "m"
            if kind == "documents":
                limit = settings.document_actions_per_minute
                prefix = "a"
            key = f"rl:{prefix}:{employee_id}:{window}"
            reset_at = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
        else:
            limit, ttl = settings.rate_limit_per_day, _DAY_TTL
            window = now.strftime(_DAY_FORMAT)
            key = f"rl:d:{employee_id}:{window}"
            reset_at = datetime.combine(now.date() + timedelta(days=1), time.min, now.tzinfo)

        allowed = await _count(self._redis, key, ttl) <= limit
        should_notify = not allowed
        if should_notify and settings.rate_limit_notify_once:
            # Minute and day windows have different lengths, so their keys never collide.
            if kind == "documents":
                window = "a:" + window
            notice = f"rl:n:{employee_id}:{window}"
            should_notify = bool(await self._redis.set(notice, "1", nx=True, ex=ttl))
        return RateDecision(allowed, limit, reset_at, should_notify)


class StartLimiter:
    """Caps ``/start`` per Telegram ID and minute for people who are not ACTIVE."""

    def __init__(self, redis: Redis, settings: Settings | None = None) -> None:
        self._settings = settings
        self._redis = redis

    async def allow(self, telegram_user_id: int) -> bool:
        key = f"rl:s:{telegram_user_id}:{clock.now().strftime(_MINUTE_FORMAT)}"
        count = await _count(self._redis, key, _MINUTE_TTL)
        return count <= (self._settings or get_settings()).start_rate_limit_per_minute


class ApologyLimiter:
    """Caps the apologies for failed updates per Telegram ID and minute (AC-17).

    The other quotas fail together with Redis, so without this a user could make the bot answer
    without limit. Every process counts for itself, and only the current minute is kept.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings
        self._minute = ""
        self._counts: Counter[int] = Counter()

    def allow(self, telegram_user_id: int) -> bool:
        """Count one apology and tell whether it may be sent."""
        minute = clock.now().strftime(_MINUTE_FORMAT)
        if minute != self._minute:
            self._minute = minute
            self._counts.clear()
        self._counts[telegram_user_id] += 1
        limit = (self._settings or get_settings()).rate_limit_per_minute
        return self._counts[telegram_user_id] <= limit


class UpdateDeduper:
    """Recognises Telegram updates that are delivered more than once."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def first_time(self, update_id: int) -> bool:
        return bool(await self._redis.set(f"tg:upd:{update_id}", "1", nx=True, ex=_UPDATE_TTL))


class AnonThrottle:
    """Limits fixed replies to strangers and blocked people (A6a)."""

    def __init__(self, redis: Redis, settings: Settings | None = None) -> None:
        self._settings = settings
        self._redis = redis

    async def allow(self, telegram_user_id: int) -> bool:
        window_seconds = (self._settings or get_settings()).fixed_reply_throttle_seconds
        if window_seconds == 0:
            return True
        key = f"anon:{telegram_user_id}"
        return bool(await self._redis.set(key, "1", nx=True, ex=window_seconds))


class UserBusy(Exception):  # noqa: N818 (name fixed by DESIGN-001)
    """Another message of this employee is already waiting, or the wait took too long."""


class _Turn(IntEnum):
    """Return values of ``_ENTER_SCRIPT``."""

    BUSY = 0
    ACQUIRED = 1
    WAITING = 2


# KEYS: lock, waiting slot. ARGV: token, TTL.
# One atomic step, so a new message can neither become a second waiter nor overtake the
# waiting one. Repeating it with the same token is harmless (polling, redis-py retries).
_ENTER_SCRIPT: Final = """
local waiter = redis.call('GET', KEYS[2])
if waiter and waiter ~= ARGV[1] then return 0 end
local holder = redis.call('GET', KEYS[1])
if not holder or holder == ARGV[1] then
  redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
  redis.call('DEL', KEYS[2])
  return 1
end
redis.call('SET', KEYS[2], ARGV[1], 'EX', ARGV[2])
return 2
"""

# KEYS: lock, waiting slot. ARGV: token. Deletes only what belongs to the token.
_LEAVE_SCRIPT: Final = """
for _, key in ipairs(KEYS) do
  if redis.call('GET', key) == ARGV[1] then redis.call('DEL', key) end
end
return 0
"""


class UserLock:
    """Processes the messages of one employee one after another (A7).

    The waiting slot ``lockq:`` holds the waiter's token rather than a number: its existence
    means "one waiting", and nobody can release a slot that has passed to someone else.

    The lock is not renewed: a block running longer than ``TTL_SECONDS`` loses it.
    """

    TTL_SECONDS: Final = 60
    POLL_SECONDS: Final = 0.1

    def __init__(self, redis: Redis, settings: Settings | None = None) -> None:
        self._settings = settings
        self._redis = redis
        self._enter = redis.register_script(_ENTER_SCRIPT)
        self._leave = redis.register_script(_LEAVE_SCRIPT)

    @asynccontextmanager
    async def acquire(
        self, employee_id: int, wait_seconds: float | None = None
    ) -> AsyncIterator[None]:
        """Hold the employee's lock for the block, waiting ``USER_LOCK_WAIT_SECONDS`` at most.

        Raises `UserBusy` without running the block if a message is already waiting or the
        wait is over.
        """
        if wait_seconds is None:
            wait_seconds = (self._settings or get_settings()).user_lock_wait_seconds
        keys = [f"lock:user:{employee_id}", f"lockq:{employee_id}"]
        token = secrets.token_hex(16)
        try:
            await self._wait_for_turn(keys, token, wait_seconds)
            yield
        finally:
            # Also after a failed or cancelled wait: Redis may have run the script even
            # though its answer never arrived. Shielded against a second cancellation.
            await asyncio.shield(self._release(employee_id, keys, token))

    async def _wait_for_turn(self, keys: list[str], token: str, wait_seconds: float) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + wait_seconds
        while True:
            turn = await self._enter(keys=keys, args=[token, self.TTL_SECONDS])
            if turn == _Turn.ACQUIRED:
                return
            remaining = deadline - loop.time()
            if turn == _Turn.BUSY or remaining <= 0:
                raise UserBusy
            await asyncio.sleep(min(self.POLL_SECONDS, remaining))

    async def _release(self, employee_id: int, keys: list[str], token: str) -> None:
        try:
            await self._leave(keys=keys, args=[token])
        except RedisError as exc:
            # The keys expire on their own; do not hide the outcome of the block.
            _log.warning(
                "user_lock.release_failed",
                employee_id=employee_id,
                error_type=type(exc).__name__,
            )
