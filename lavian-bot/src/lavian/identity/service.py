import asyncio
import json
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import fields
from typing import Literal

import structlog
from pydantic import TypeAdapter, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError, WatchError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from lavian.core import clock
from lavian.db.engine import session_scope
from lavian.i18n.types import Lang
from lavian.identity import repository as repo
from lavian.identity.policy import PermissionPolicy
from lavian.identity.types import (
    DEPARTMENT_LIMIT,
    NAME_LIMIT,
    EmployeeStatus,
    InvalidStatusTransition,
    LastAdminError,
    PendingAccount,
    Permission,
    PermissionDenied,
    Principal,
    Role,
    display_name_or_none,
    language_code_or_none,
)
from lavian.identity.types import clean_text as clean_text

log = structlog.get_logger()
_profile = TypeAdapter(Principal)
_PROFILE_KEYS = {field.name for field in fields(Principal)}


PENDING_LIST_LIMIT = 50
CACHE_TTL_MS = 60_000
# Leave room for a cloud round trip on the first attempt. Delays and deadlines
# together must stay below the one-second invalidation budget (TASK-001-06).
INVALIDATION_ATTEMPTS = ((0, 0.42), (0.05, 0.15), (0.2, 0.15))

type Action = Literal["approve", "block", "unblock", "set_role", "set_department", "set_full_name"]


def _decode_profile(raw: str | bytes, telegram_user_id: int) -> Principal | None:
    """Return the cached profile, or None when the entry must be treated as a miss."""
    try:
        profile = _profile.validate_json(raw, strict=True)
    except ValidationError:
        return None
    # Principal has defaults, so validation alone accepts an entry with missing keys.
    if json.loads(raw).keys() != _PROFILE_KEYS or profile.telegram_user_id != telegram_user_id:
        return None
    return profile


def _required(value: str | None, limit: int) -> str:
    text = clean_text(value or "")
    if not 1 <= len(text) <= limit:
        raise ValueError("invalid profile field")
    return text


def _require_admin(actor: Principal) -> None:
    if not PermissionPolicy.allows(actor, Permission.MANAGE_EMPLOYEES):
        raise PermissionDenied


def _validate_transition(action: Action, status: EmployeeStatus) -> None:
    required = {
        "approve": EmployeeStatus.PENDING,
        "block": EmployeeStatus.ACTIVE,
        "unblock": EmployeeStatus.BLOCKED,
    }.get(action)
    if (required and status != required) or (not required and status == EmployeeStatus.PENDING):
        raise InvalidStatusTransition(status)


class IdentityService:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        redis: Redis,
        on_status_changed: Callable[[int], Awaitable[None]] | None = None,
    ):
        self.on_status_changed = on_status_changed
        self.sessions = sessions
        self.redis = redis

    async def _read(self, uid: int) -> Principal:
        async with self.sessions() as session:
            return await repo.read_profile(session, uid)

    async def get_principal(self, telegram_user_id: int, *, fresh: bool = False) -> Principal:
        if fresh:
            return await self._read(telegram_user_id)
        key = f"idn:{telegram_user_id}"
        result = None
        reading_db = False
        try:
            async with self.redis.pipeline() as pipe:
                started = time.monotonic()
                await pipe.watch(key)
                raw = await pipe.get(key)
                if raw and (cached := _decode_profile(raw, telegram_user_id)):
                    return cached
                reading_db = True
                result = await self._read(telegram_user_id)
                reading_db = False
                ttl = CACHE_TTL_MS - math.ceil((time.monotonic() - started) * 1000)
                if ttl > 0:
                    pipe.multi()  # type: ignore[no-untyped-call]
                    pipe.set(key, _profile.dump_json(result), px=ttl)
                    await pipe.execute()
        except WatchError:
            # A writer invalidated the profile during the SELECT. Never repopulate it.
            pass
        except (RedisError, TimeoutError) as exc:
            if reading_db:
                # A database timeout is not a cache failure: report it without a second read.
                raise
            log.warning("identity.cache_error", error_type=type(exc).__name__)
        return result or await self._read(telegram_user_id)

    async def _invalidate(self, uid: int) -> None:
        key = f"idn:{uid}"
        for delay, timeout in INVALIDATION_ATTEMPTS:
            try:
                if delay:
                    await asyncio.sleep(delay)
                async with asyncio.timeout(timeout), self.redis.pipeline() as pipe:
                    # DEL alone does not invalidate WATCH on a missing key.
                    pipe.set(key, "", px=1000)
                    pipe.delete(key)
                    await pipe.execute()
                return
            except (RedisError, TimeoutError) as exc:
                error_type = type(exc).__name__
        log.warning("identity.cache_invalidate_failed", error_type=error_type)

    async def _change(
        self,
        actor: Principal,
        uid: int,
        action: Action,
        *,
        role: Role | None = None,
        name: str | None = None,
        department: str | None = None,
    ) -> Principal:
        _require_admin(actor)
        if action in ("approve", "set_role"):
            if role is None:
                raise ValueError("missing role")
            role = Role(role)
        if action in ("approve", "set_full_name"):
            name = _required(name, NAME_LIMIT)
        if action in ("approve", "set_department"):
            department = _required(department, DEPARTMENT_LIMIT)

        removing = action == "block" or (action == "set_role" and role != Role.ADMIN)
        details: dict[str, str] = {}
        async with session_scope(self.sessions) as session:
            admins = await repo.lock_admins(session) if removing else set()
            if action == "approve":
                await repo.ensure_pending(session, uid)
            target = await repo.lock_employee(session, uid)
            if removing and admins == {target.id}:
                raise LastAdminError
            # The cached principal may predate a demotion or block.
            if not await repo.active_admin(session, actor):
                raise PermissionDenied
            _validate_transition(action, target.status)
            if name is not None:
                target.full_name = name
            if department is not None:
                target.department_id = await repo.department_id(session, department)
            if role is not None:
                target.role = role
                details["role"] = role.value
            if action == "approve":
                target.approved_by = actor.employee_id
                target.approved_at = clock.now()
            if action in ("approve", "block", "unblock"):
                blocked = action == "block"
                target.status = EmployeeStatus.BLOCKED if blocked else EmployeeStatus.ACTIVE
                target.blocked_at = clock.now() if blocked else None
                details["status"] = target.status.value
            result = await repo.read_profile(session, uid)
            employee_id = target.id

        await self._invalidate(uid)
        logger = log.bind(actor_employee_id=actor.employee_id, target_employee_id=employee_id)
        match action:
            case "approve":
                logger.info("admin.approve", **details)
            case "block":
                logger.info("admin.block", **details)
            case "unblock":
                logger.info("admin.unblock", **details)
            case "set_role":
                logger.info("admin.set_role", **details)
            case "set_department":
                logger.info("admin.set_department")
            case "set_full_name":
                logger.info("admin.set_full_name")
        if action in ("block", "unblock") and self.on_status_changed:
            try:
                await self.on_status_changed(employee_id)
            except Exception as exc:
                # The status change has already committed. Do not invite a retry.
                log.warning("identity.status_hook_failed", error_type=type(exc).__name__)
        return result

    async def approve(
        self, actor: Principal, telegram_user_id: int, full_name: str, department: str, role: Role
    ) -> Principal:
        return await self._change(
            actor, telegram_user_id, "approve", role=role, name=full_name, department=department
        )

    async def block(self, actor: Principal, telegram_user_id: int) -> Principal:
        return await self._change(actor, telegram_user_id, "block")

    async def unblock(self, actor: Principal, telegram_user_id: int) -> Principal:
        return await self._change(actor, telegram_user_id, "unblock")

    async def set_role(self, actor: Principal, telegram_user_id: int, role: Role) -> Principal:
        return await self._change(actor, telegram_user_id, "set_role", role=role)

    async def set_department(
        self, actor: Principal, telegram_user_id: int, department: str
    ) -> Principal:
        return await self._change(actor, telegram_user_id, "set_department", department=department)

    async def set_full_name(
        self, actor: Principal, telegram_user_id: int, full_name: str
    ) -> Principal:
        return await self._change(actor, telegram_user_id, "set_full_name", name=full_name)

    async def list_pending(self, actor: Principal) -> list[PendingAccount]:
        _require_admin(actor)
        async with self.sessions() as session:
            if not await repo.active_admin(session, actor):
                raise PermissionDenied
            return await repo.pending_accounts(session, PENDING_LIST_LIMIT)

    async def list_departments(self, actor: Principal) -> list[tuple[int, str]]:
        """Return the ID and name of every department, sorted by name."""
        _require_admin(actor)
        async with self.sessions() as session:
            if not await repo.active_admin(session, actor):
                raise PermissionDenied
            return await repo.departments(session)

    async def list_admins(self) -> list[Principal]:
        async with self.sessions() as session:
            return await repo.admins(session)

    async def bootstrap_admins(self, telegram_user_ids: list[int]) -> None:
        for uid in telegram_user_ids:
            async with session_scope(self.sessions) as session:
                changed = await repo.bootstrap(session, uid)
            if changed:
                await self._invalidate(uid)

    async def register_pending(
        self, telegram_user_id: int, display_name: str | None, language_code: str | None
    ) -> tuple[Principal, bool]:
        code = language_code_or_none(language_code)
        async with session_scope(self.sessions) as session:
            created = await repo.ensure_pending(
                session, telegram_user_id, display_name_or_none(display_name), code
            )
            changed = created
            if not created and code:
                changed = await repo.update_code(session, telegram_user_id, code, pending_only=True)
            profile = await repo.read_profile(session, telegram_user_id)
        if changed:
            await self._invalidate(telegram_user_id)
        return profile, created

    async def mark_welcomed(self, employee_id: int) -> None:
        async with session_scope(self.sessions) as session:
            uid = await repo.mark_welcomed(session, employee_id)
        await self._invalidate(uid)

    async def set_preferred_language(self, principal: Principal, lang: Lang) -> None:
        if not PermissionPolicy.allows(principal, Permission.CHAT):
            raise PermissionDenied
        async with session_scope(self.sessions) as session:
            if not await repo.prefer_language(session, principal, Lang(lang)):
                raise PermissionDenied
        await self._invalidate(principal.telegram_user_id)

    async def update_telegram_language(self, telegram_user_id: int, code: str) -> None:
        valid = language_code_or_none(code)
        if not valid:
            return
        async with session_scope(self.sessions) as session:
            changed = await repo.update_code(session, telegram_user_id, valid)
        if changed:
            await self._invalidate(telegram_user_id)
