"""Short-lived extraction inputs and pending removal references."""

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import structlog
from pydantic import BaseModel, ConfigDict, Field
from redis.asyncio import Redis
from redis.exceptions import LockNotOwnedError, RedisError, WatchError

from lavian.core import clock
from lavian.core.config import Settings
from lavian.core.guards import UserLock

log = structlog.get_logger()


class Snapshot(BaseModel):
    """What was said in one turn. Kept out of `repr` and errors, which may end up in a log."""

    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)
    user_text: str = Field(repr=False)
    assistant_text: str = Field(repr=False)
    at: datetime


def _text(value: bytes | str) -> str:
    return value.decode() if isinstance(value, bytes) else value


def _encodable(text: str) -> str:
    """Replace lone surrogates, which cannot be encoded as UTF-8."""
    return text.encode("utf-8", "replace").decode("utf-8")


def _key(employee_id: int, session_id: UUID, turn: int) -> str:
    return f"xt:{employee_id}:{session_id}:{turn}"


def _deletion_key(employee_id: int) -> str:
    return f"memdel:{employee_id}"


@dataclass(frozen=True, slots=True)
class DeletionMark:
    """The employee's last deletion of memories at some moment; ``token`` is None without one."""

    token: str | None


class ExtractionSnapshotStore:
    """Snapshots under ``xt:``, listed per employee in ``xtidx:``.

    ``memdel:{employee_id}`` holds a random token, new for every deletion that the employee asked
    for. A turn that began before the deletion finds another token than at its start.
    """

    INDEX_GRACE_SECONDS = 60
    DELETION_GRACE_SECONDS = 60
    MAX_ATTEMPTS = 5

    def __init__(self, redis: Redis, settings: Settings):
        self.redis = redis
        self.ttl = settings.memory_snapshot_ttl_seconds
        # A turn may wait this long for the one before it, and then take this long itself. If the
        # token expired earlier, the turn would not notice the deletion.
        self.deletion_ttl = (
            settings.user_lock_wait_seconds + UserLock.TTL_SECONDS + self.DELETION_GRACE_SECONDS
        )

    async def read_deletion_mark(self, employee_id: int) -> DeletionMark:
        """Return what `put` needs to notice a deletion that happens from now on."""
        token = await self.redis.get(_deletion_key(employee_id))
        return DeletionMark(None if token is None else _text(token))

    async def mark_deletion(self, employee_id: int) -> None:
        """Refuse the snapshots of all turns that have already begun.

        Call this before `delete_all`: a snapshot stored between the two is still deleted, whereas
        one stored after `delete_all` would remain.
        """
        await self.redis.set(
            _deletion_key(employee_id), secrets.token_hex(16), ex=self.deletion_ttl
        )

    async def put(
        self,
        employee_id: int,
        session_id: UUID,
        turn: int,
        user_text: str,
        assistant_text: str,
        *,
        begun: DeletionMark | None = None,
    ) -> bool:
        """Store a snapshot; False if the employee deleted memories since the turn has begun.

        ``begun`` is the mark read at the start of the turn; without it nothing is checked.
        Raises `WatchError`, with nothing stored, if deletions keep interfering.
        """
        data = Snapshot(
            user_text=_encodable(user_text),
            assistant_text=_encodable(assistant_text),
            at=clock.now(),
        )
        key = _key(employee_id, session_id, turn)
        index = f"xtidx:{employee_id}"
        for _ in range(self.MAX_ATTEMPTS):
            async with self.redis.pipeline(transaction=True) as pipe:
                if begun is not None:
                    await pipe.watch(_deletion_key(employee_id))
                    token = await pipe.get(_deletion_key(employee_id))
                    # If there is none, nothing was deleted: the token outlives every turn.
                    if token is not None and _text(token) != begun.token:
                        return False
                    pipe.multi()  # type: ignore[no-untyped-call]
                pipe.set(key, data.model_dump_json(), ex=self.ttl)
                pipe.sadd(index, key)
                pipe.expire(index, self.ttl + self.INDEX_GRACE_SECONDS)
                try:
                    await pipe.execute()
                except WatchError:
                    continue
                return True
        raise WatchError("memories are being deleted too often")

    async def get(self, employee_id: int, session_id: UUID, turn: int) -> Snapshot | None:
        data = await self.redis.get(_key(employee_id, session_id, turn))
        return Snapshot.model_validate_json(data) if data is not None else None

    async def delete(self, employee_id: int, session_id: UUID, turn: int) -> None:
        key = _key(employee_id, session_id, turn)
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.delete(key)
            pipe.srem(f"xtidx:{employee_id}", key)
            await pipe.execute()

    async def delete_all(self, employee_id: int) -> int:
        index = f"xtidx:{employee_id}"
        for attempt in range(self.MAX_ATTEMPTS):
            try:
                async with self.redis.pipeline(transaction=True) as pipe:
                    await pipe.watch(index)
                    members = await pipe.smembers(index)
                    keys = [key for key in members if _text(key).startswith(f"xt:{employee_id}:")]
                    pipe.multi()  # type: ignore[no-untyped-call]
                    if keys:
                        pipe.delete(*keys)
                    pipe.delete(index)
                    result = await pipe.execute()
                    return int(result[0]) if keys else 0
            except WatchError:
                if attempt + 1 == self.MAX_ATTEMPTS:
                    raise
        raise AssertionError("missing snapshot delete attempt")


class PendingForgetStore:
    TTL_SECONDS = 24 * 60 * 60

    def __init__(self, redis: Redis):
        self.redis = redis

    async def add(self, employee_id: int, session_id: UUID, turn: int) -> None:
        key = f"dnr:{employee_id}"
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.sadd(key, f"{session_id}:{turn}")
            pipe.expire(key, self.TTL_SECONDS)
            await pipe.execute()

    async def members(self, employee_id: int) -> list[tuple[UUID, int]]:
        refs = []
        for value in await self.redis.smembers(f"dnr:{employee_id}"):
            try:
                session, turn = _text(value).split(":")
                refs.append((UUID(session), int(turn)))
            except ValueError:
                continue
        return refs

    async def clear(self, employee_id: int) -> None:
        await self.redis.delete(f"dnr:{employee_id}")


class MemoryLockTimeout(TimeoutError):  # noqa: N818 (DESIGN-001)
    """Another operation is writing this employee's memories."""


class MemoryWriteLock:
    """Excludes other writers of one employee's memories while the block runs.

    The lock is not renewed: a block running longer than `TTL_SECONDS` loses it.
    """

    TTL_SECONDS = 30

    def __init__(self, redis: Redis, settings: Settings):
        self.redis = redis
        self.wait = settings.memory_lock_wait_seconds

    @asynccontextmanager
    async def __call__(self, employee_id: int) -> AsyncIterator[None]:
        lock = self.redis.lock(
            f"memlock:{employee_id}",
            timeout=self.TTL_SECONDS,
            blocking_timeout=self.wait,
            thread_local=False,
        )
        if not await lock.acquire():
            raise MemoryLockTimeout
        try:
            yield
        finally:
            try:
                await lock.release()
            except LockNotOwnedError:
                # Expired, and perhaps taken by somebody else. The block has already run, so
                # its own result or error must reach the caller.
                log.warning("memory.lock.expired", employee_id=employee_id)
            except RedisError as error:
                # Likewise. The lock expires on its own.
                log.warning(
                    "memory.lock.release_failed",
                    employee_id=employee_id,
                    error_type=type(error).__name__,
                )
