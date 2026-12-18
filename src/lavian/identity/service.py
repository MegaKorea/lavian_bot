import asyncio
import math
import time
import unicodedata

import structlog
from pydantic import TypeAdapter, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError, WatchError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lavian.core import clock
from lavian.db.engine import session_scope
from lavian.db.models import Employee
from lavian.identity.policy import PermissionPolicy
from lavian.identity.repository import read_profile
from lavian.identity.types import (
    EmployeeStatus,
    InvalidStatusTransition,
    NotFound,
    Permission,
    PermissionDenied,
    Principal,
    Role,
)

log = structlog.get_logger()
_profile = TypeAdapter(Principal)


def clean_text(value: str) -> str:
    spaced = " ".join(value.split())
    visible = "".join(c for c in spaced if unicodedata.category(c) not in {"Cc", "Cf", "Cs"})
    return unicodedata.normalize("NFC", " ".join(visible.split()))


class IdentityService:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], redis: Redis):
        self.sessions = sessions
        self.redis = redis

    async def _read(self, uid: int) -> Principal:
        async with self.sessions() as session:
            return await read_profile(session, uid)

    async def get_principal(self, telegram_user_id: int) -> Principal:
        key = f"idn:{telegram_user_id}"
        result = None
        try:
            async with self.redis.pipeline() as pipe:
                started = time.monotonic()
                await pipe.watch(key)
                raw = await pipe.get(key)
                if raw:
                    try:
                        cached = _profile.validate_json(raw, strict=True)
                        if cached.telegram_user_id == telegram_user_id:
                            return cached
                    except ValidationError:
                        pass
                result = await self._read(telegram_user_id)
                ttl = 60000 - math.ceil((time.monotonic() - started) * 1000)
                if ttl > 0:
                    pipe.multi()  # type: ignore[no-untyped-call]
                    pipe.set(key, _profile.dump_json(result), px=ttl)
                    await pipe.execute()
        except WatchError:
            # A writer invalidated the profile during the SELECT. Never repopulate it.
            pass
        except (RedisError, TimeoutError) as exc:
            log.warning("identity.cache_error", error_type=type(exc).__name__)
        return result or await self._read(telegram_user_id)

    async def _invalidate(self, uid: int) -> None:
        key = f"idn:{uid}"
        for delay in (0, 0.05, 0.2):
            try:
                if delay:
                    await asyncio.sleep(delay)
                async with asyncio.timeout(0.24), self.redis.pipeline() as pipe:
                    # DEL alone does not invalidate WATCH on a missing key.
                    pipe.set(key, "", px=1000)
                    pipe.delete(key)
                    await pipe.execute()
                return
            except (RedisError, TimeoutError) as exc:
                error_type = type(exc).__name__
        log.warning("identity.cache_invalidate_failed", error_type=error_type)

    async def set_full_name(
        self, actor: Principal, telegram_user_id: int, full_name: str
    ) -> Principal:
        if not PermissionPolicy.allows(actor, Permission.MANAGE_EMPLOYEES):
            raise PermissionDenied
        name = clean_text(full_name)
        if not 1 <= len(name) <= 128 or ";" in name:
            raise ValueError("invalid full name")
        async with session_scope(self.sessions) as session:
            # Recheck the actor even if Redis still holds a revoked admin profile.
            # Lock in a stable order when two admins rename each other.
            rows = await session.scalars(
                select(Employee)
                .where(Employee.telegram_user_id.in_([actor.telegram_user_id, telegram_user_id]))
                .order_by(Employee.id)
                .with_for_update(key_share=True)
            )
            users = {e.telegram_user_id: e for e in rows}
            admin = users.get(actor.telegram_user_id)
            if (
                admin is None
                or admin.id != actor.employee_id
                or admin.role != Role.ADMIN
                or admin.status != EmployeeStatus.ACTIVE
            ):
                raise PermissionDenied
            target = users.get(telegram_user_id)
            if target is None:
                raise NotFound
            if target.status not in (EmployeeStatus.ACTIVE, EmployeeStatus.BLOCKED):
                raise InvalidStatusTransition(target.status)
            target.full_name = name
            result = await read_profile(session, telegram_user_id)
        await self._invalidate(telegram_user_id)
        log.info(
            "admin.set_full_name",
            actor_employee_id=actor.employee_id,
            target_employee_id=result.employee_id,
        )
        return result

    async def bootstrap_admins(self, telegram_user_ids: list[int]) -> None:
        for uid in telegram_user_ids:
            values = dict(role=Role.ADMIN, status=EmployeeStatus.ACTIVE, approved_at=clock.now())
            async with session_scope(self.sessions) as session:
                changed = await session.scalar(
                    insert(Employee)
                    .values(telegram_user_id=uid, **values)
                    .on_conflict_do_update(
                        index_elements=[Employee.telegram_user_id],
                        set_={**values, "updated_at": clock.now()},
                        where=Employee.status == EmployeeStatus.PENDING,
                    )
                    .returning(Employee.id)
                )
            if changed is not None:
                await self._invalidate(uid)

    async def register_pending(
        self, telegram_user_id: int, display_name: str | None, language_code: str | None
    ) -> tuple[Principal, bool]:
        code = (language_code or "")[:16]
        if not code.strip() or any(unicodedata.category(c) in {"Cc", "Cf"} for c in code):
            code = ""
        async with session_scope(self.sessions) as session:
            created = (
                await session.scalar(
                    insert(Employee)
                    .values(
                        telegram_user_id=telegram_user_id,
                        telegram_display_name=clean_text(display_name or "")[:128] or None,
                        telegram_language_code=code or None,
                    )
                    .on_conflict_do_nothing(index_elements=[Employee.telegram_user_id])
                    .returning(Employee.id)
                )
                is not None
            )
            changed = created
            if not created and code:
                row = await session.scalar(
                    select(Employee)
                    .where(Employee.telegram_user_id == telegram_user_id)
                    .with_for_update(key_share=True)
                )
                if (
                    row
                    and row.status == EmployeeStatus.PENDING
                    and row.telegram_language_code != code
                ):
                    row.telegram_language_code = code
                    changed = True
            profile = await read_profile(session, telegram_user_id)
        if changed:
            await self._invalidate(telegram_user_id)
        return profile, created
