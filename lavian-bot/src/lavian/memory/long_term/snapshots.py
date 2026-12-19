"""Short-lived extraction inputs and pending removal references."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from redis.asyncio import Redis
from redis.exceptions import WatchError

from lavian.core import clock
from lavian.core.config import Settings


class Snapshot(BaseModel):
    model_config = ConfigDict(frozen=True)
    user_text: str
    assistant_text: str
    at: datetime


def _text(value: bytes | str) -> str:
    return value.decode() if isinstance(value, bytes) else value


def _key(employee_id: int, session_id: UUID, turn: int) -> str:
    return f"xt:{employee_id}:{session_id}:{turn}"


class ExtractionSnapshotStore:
    INDEX_GRACE_SECONDS = 60
    MAX_ATTEMPTS = 5

    def __init__(self, redis: Redis, settings: Settings):
        self.redis = redis
        self.ttl = settings.memory_snapshot_ttl_seconds

    async def put(
        self, employee_id: int, session_id: UUID, turn: int, user_text: str, assistant_text: str
    ) -> None:
        data = Snapshot(user_text=user_text, assistant_text=assistant_text, at=clock.now())
        key = _key(employee_id, session_id, turn)
        index = f"xtidx:{employee_id}"
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.set(key, data.model_dump_json(), ex=self.ttl)
            pipe.sadd(index, key)
            pipe.expire(index, self.ttl + self.INDEX_GRACE_SECONDS)
            await pipe.execute()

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
            await lock.release()
