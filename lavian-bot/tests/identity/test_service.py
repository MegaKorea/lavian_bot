import asyncio
import inspect
import json
from dataclasses import fields, replace
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock

import pytest
from redis.asyncio.client import Pipeline
from redis.exceptions import RedisError
from sqlalchemy import select

from lavian.core.logging import ALLOWED_LOG_FIELDS
from lavian.db.models import Employee
from lavian.i18n.types import Lang
from lavian.identity.policy import PermissionPolicy
from lavian.identity.service import INVALIDATION_ATTEMPTS, IdentityService
from lavian.identity.types import EmployeeStatus as Status
from lavian.identity.types import (
    InvalidStatusTransition,
    LastAdminError,
    NotFound,
    PendingAccount,
    Permission,
    PermissionDenied,
    Principal,
    Role,
)


async def test_cloud_invalidation_allows_one_slow_round_trip(fake_redis, monkeypatch):
    original = Pipeline.execute
    attempts = 0

    async def delayed(pipe, *args, **kwargs):
        nonlocal attempts
        attempts += 1
        await asyncio.sleep(0.28)
        return await original(pipe, *args, **kwargs)

    await fake_redis.set("idn:22", "stale")
    monkeypatch.setattr(Pipeline, "execute", delayed)
    await IdentityService(Mock(), fake_redis)._invalidate(22)
    assert attempts == 1
    assert not await fake_redis.exists("idn:22")
    assert sum(delay + timeout for delay, timeout in INVALIDATION_ATTEMPTS) < 1


@pytest.mark.parametrize("role", Role)
@pytest.mark.parametrize("status", [None, *Status])
def test_policy(role, status):
    p = Principal(1, 11, status=status, role=role)
    assert PermissionPolicy.allows(p, Permission.CHAT) == (status == Status.ACTIVE)
    for permission in (Permission.MANAGE_EMPLOYEES, Permission.MANAGE_DOCUMENTS):
        assert PermissionPolicy.allows(p, permission) == (
            status == Status.ACTIVE and role == Role.ADMIN
        )


def test_pending_account_from_telegram_cleans_display_name():
    now = datetime.now(UTC)
    for name, expected in [
        ("A \n B\x00", "A B"),
        ("a" * 140, "a" * 128),
        ("\u200b", None),
        (None, None),
    ]:
        assert PendingAccount.from_telegram(3, name, now) == PendingAccount(3, expected, now)


CACHED_PROFILE = Principal(1, 22, full_name="An", department="Sales", status=Status.ACTIVE)


@pytest.fixture
def cached_reader(fake_redis, monkeypatch):
    """Service whose database read is stubbed, so cache reads run without PostgreSQL."""
    service = IdentityService(Mock(), fake_redis)
    monkeypatch.setattr(service, "_read", AsyncMock(return_value=CACHED_PROFILE))
    return service


async def test_complete_cache_entry_is_used(cached_reader):
    for _ in range(2):
        assert await cached_reader.get_principal(22) == CACHED_PROFILE
    cached_reader._read.assert_awaited_once_with(22)


@pytest.mark.parametrize("field", [f.name for f in fields(Principal)])
async def test_cache_entry_with_missing_key_is_a_miss(cached_reader, fake_redis, field):
    await cached_reader.get_principal(22)
    entry = json.loads(await fake_redis.get("idn:22"))
    del entry[field]
    await fake_redis.set("idn:22", json.dumps(entry), px=60_000)
    cached_reader._read.reset_mock()

    assert await cached_reader.get_principal(22) == CACHED_PROFILE
    cached_reader._read.assert_awaited_once_with(22)
    # The incomplete entry is replaced by a complete one.
    assert json.loads(await fake_redis.get("idn:22")).keys() == {f.name for f in fields(Principal)}


@pytest.mark.parametrize("raw", ["not json", "[]", "null", '{"employee_id":"1"}'])
async def test_malformed_cache_entry_is_a_miss(cached_reader, fake_redis, raw):
    await fake_redis.set("idn:22", raw, px=60_000)
    assert await cached_reader.get_principal(22) == CACHED_PROFILE
    cached_reader._read.assert_awaited_once_with(22)


@pytest.mark.parametrize(
    ("field", "value"),
    [("role", "root"), ("preferred_language", "fr"), ("telegram_user_id", 33)],
)
async def test_ac27_cache_entry_with_wrong_value_is_a_miss(cached_reader, fake_redis, field, value):
    await cached_reader.get_principal(22)
    valid = await fake_redis.get("idn:22")
    await fake_redis.set("idn:22", json.dumps(json.loads(valid) | {field: value}), px=60_000)
    cached_reader._read.reset_mock()

    assert await cached_reader.get_principal(22) == CACHED_PROFILE
    cached_reader._read.assert_awaited_once_with(22)
    assert await fake_redis.get("idn:22") == valid


@pytest.mark.parametrize("error", [TimeoutError("database"), OSError("database")])
async def test_failure_of_cache_and_database_raises_the_database_error(
    cached_reader, monkeypatch, log_capture, error
):
    monkeypatch.setattr(Pipeline, "watch", AsyncMock(side_effect=RedisError))
    cached_reader._read.side_effect = error
    with pytest.raises(type(error), match="database"):
        await cached_reader.get_principal(22)
    cached_reader._read.assert_awaited_once_with(22)
    (record,) = [r for r in log_capture.records if r["event"] == "identity.cache_error"]
    assert record["error_type"] == "RedisError"


async def test_database_timeout_is_raised_once_and_not_logged_as_cache_error(
    cached_reader, fake_redis, log_capture
):
    cached_reader._read.side_effect = TimeoutError("database")
    with pytest.raises(TimeoutError, match="database"):
        await cached_reader.get_principal(22)
    cached_reader._read.assert_awaited_once_with(22)
    assert "identity.cache_error" not in log_capture.text
    assert not await fake_redis.exists("idn:22")


@pytest.mark.parametrize("step", ["watch", "get", "execute"])
@pytest.mark.parametrize("error", [RedisError, TimeoutError])
async def test_cache_failure_at_any_step_returns_database_value(
    cached_reader, monkeypatch, log_capture, step, error
):
    monkeypatch.setattr(Pipeline, step, AsyncMock(side_effect=error()))
    assert await cached_reader.get_principal(22) == CACHED_PROFILE
    cached_reader._read.assert_awaited_once_with(22)
    assert "identity.cache_error" in log_capture.text


@pytest.fixture
async def admin(identity):
    return await identity.get_principal(11)


@pytest.fixture
async def staff(identity, admin):
    return await identity.approve(admin, 22, "  An\n B ", "Sales", Role.EMPLOYEE)


async def employee(service, uid=22):
    async with service.sessions() as session:
        return await session.scalar(select(Employee).where(Employee.telegram_user_id == uid))


@pytest.mark.db
class TestIdentity:
    async def test_ac4_get_principal_returns_current_profile(self, identity, staff, monkeypatch):
        read = AsyncMock(wraps=identity._read)
        monkeypatch.setattr(identity, "_read", read)
        for _ in range(5):
            assert await identity.get_principal(22) == staff
        assert read.await_count == 1
        assert staff.full_name == "An B" and staff.department == "Sales"

    async def test_ac4_principal_reflects_role_change_immediately(self, identity, staff, admin):
        await identity.get_principal(22)
        await identity.set_role(admin, 22, Role.MANAGER)
        assert (await identity.get_principal(22)).role == Role.MANAGER

    async def test_ac2_approve_sets_profile_and_activates(self, identity, admin, frozen_clock):
        await identity.register_pending(22, "Test", "id")
        assert (await identity.get_principal(22)).status == Status.PENDING
        p = await identity.approve(admin, 22, "An", "IT", Role.MANAGER)
        row = await employee(identity)
        assert row.approved_by == admin.employee_id and row.approved_at is not None
        assert p.status == Status.ACTIVE and p.role == Role.MANAGER and not p.welcomed
        assert p.telegram_language_code == "id" and await identity.get_principal(22) == p

    async def test_ac2_approve_creates_department_if_missing(self, identity, admin):
        assert (await identity.get_principal(22)).employee_id is None
        a, b = await asyncio.gather(
            *(
                identity.approve(admin, uid, "A", dept, Role.EMPLOYEE)
                for uid, dept in [(22, "Sales"), (33, "sales")]
            )
        )
        assert a.department == b.department
        assert (await employee(identity)).department_id == (
            await employee(identity, 33)
        ).department_id
        assert await identity.get_principal(22) == a

    async def test_ac3_block_invalidates_cache(
        self, identity, admin, staff, fake_redis, log_capture
    ):
        await identity.get_principal(22)
        seen = []

        async def hook(eid):
            seen.append((eid, (await employee(identity)).status, await fake_redis.exists("idn:22")))
            raise RuntimeError("sensitive")

        identity.on_status_changed = hook
        await identity.block(admin, 22)
        assert seen == [(staff.employee_id, Status.BLOCKED, 0)]
        assert (await employee(identity)).blocked_at
        assert (await identity.get_principal(22)).status == Status.BLOCKED
        assert "RuntimeError" in log_capture.text and "sensitive" not in log_capture.text

    async def test_ac3_cached_status_expires_within_60s(self, identity, staff, fake_redis):
        for uid in (22, 99):
            await identity.get_principal(uid)
            assert 0 < await fake_redis.pttl(f"idn:{uid}") <= 60000

    async def test_non_admin_cannot_approve(self, identity, staff):
        with pytest.raises(PermissionDenied):
            await identity.approve(staff, 33, "X", "Sales", Role.ADMIN)
        assert await employee(identity, 33) is None

    async def test_last_admin_cannot_demote_or_block_self(self, identity, admin):
        with pytest.raises(LastAdminError):
            await identity.block(admin, 11)
        with pytest.raises(LastAdminError):
            await identity.set_role(admin, 11, Role.EMPLOYEE)
        assert await identity.list_admins() == [admin]

    async def test_bootstrap_admins_idempotent(self, identity, admin):
        await identity.register_pending(22, "Test", "en")
        await identity.bootstrap_admins([11, 22, 22])
        assert [p.telegram_user_id for p in await identity.list_admins()] == [11, 22]

    async def test_bootstrap_does_not_override_blocked_or_role_change(self, identity, admin, staff):
        await identity.bootstrap_admins([33])
        await identity.block(admin, 33)
        await identity.bootstrap_admins([22, 33])
        assert await identity.list_admins() == [admin]
        assert (await identity.get_principal(33)).status == Status.BLOCKED

    async def test_register_pending_returns_created_only_first_time(self, identity):
        pairs = await asyncio.gather(
            *(identity.register_pending(22, "First", None) for _ in range(3))
        )
        assert sum(created for _, created in pairs) == 1
        await identity.register_pending(22, "Other", "id")
        assert (await employee(identity)).telegram_display_name == "First"

    @pytest.mark.parametrize("status", [Status.ACTIVE, Status.BLOCKED])
    async def test_register_pending_changes_no_known_account(
        self, identity, staff, admin, fake_redis, status
    ):
        before = await identity.block(admin, 22) if status == Status.BLOCKED else staff
        await identity.get_principal(22)
        assert await identity.register_pending(22, "Other", "id") == (before, False)
        assert before.status == status
        assert await identity.get_principal(22, fresh=True) == before
        assert (await employee(identity)).telegram_display_name is None
        # Nothing has changed, so the cached profile stays.
        assert await fake_redis.exists("idn:22")

    async def test_register_pending_truncates_display_name(self, identity):
        await identity.register_pending(22, "a" * 140, None)
        assert (await employee(identity)).telegram_display_name == "a" * 128

    async def test_ac2_mark_welcomed_sets_flag_and_invalidates_cache(
        self, identity, staff, fake_redis
    ):
        for _ in range(2):
            await identity.get_principal(22)
            await identity.mark_welcomed(staff.employee_id)
            assert not await fake_redis.exists("idn:22")
            if not _:
                first = (await employee(identity)).welcomed_at
        assert first and (await employee(identity)).welcomed_at == first
        assert (await identity.get_principal(22)).welcomed
        with pytest.raises(NotFound):
            await identity.mark_welcomed(99999)

    async def test_unblock_clears_blocked_at(self, identity, staff, admin):
        identity.on_status_changed = AsyncMock()
        await identity.block(admin, 22)
        assert await identity.unblock(admin, 22) == staff
        assert (await employee(identity)).blocked_at is None
        assert identity.on_status_changed.await_count == 2

    async def test_ac21_set_preferred_language_persists_and_invalidates_cache(
        self, identity, staff, admin, fake_redis
    ):
        await identity.get_principal(22)
        await identity.set_preferred_language(staff, Lang.ID)
        assert not await fake_redis.exists("idn:22")
        fresh = IdentityService(identity.sessions, fake_redis)
        assert await fresh.get_principal(22) == replace(staff, preferred_language=Lang.ID)
        with pytest.raises(PermissionDenied):
            await identity.set_preferred_language(
                replace(staff, employee_id=admin.employee_id), Lang.EN
            )
        await identity.block(admin, 22)
        with pytest.raises(PermissionDenied):
            await identity.set_preferred_language(staff, Lang.EN)

    async def test_ac20_register_pending_stores_language_code(self, identity):
        for code, expected in [("vi-VN", "vi-VN"), ("x" * 40, "x" * 16), ("\x00", "x" * 16)]:
            p, _ = await identity.register_pending(22, None, code)
            assert p.telegram_language_code == expected

    async def test_update_telegram_language_only_changes_language(
        self, identity, staff, fake_redis
    ):
        await identity.set_preferred_language(staff, Lang.EN)
        await identity.update_telegram_language(22, "id")
        assert await identity.get_principal(22) == replace(
            staff, preferred_language=Lang.EN, telegram_language_code="id"
        )
        for code in ("", "id", "i\x00d"):
            await identity.update_telegram_language(22, code)
            assert await fake_redis.exists("idn:22")

    async def test_ac27_no_service_method_changes_role_without_admin_actor(self, identity, staff):
        allowed = {
            "get_principal",
            "register_pending",
            "approve",
            "block",
            "unblock",
            "set_role",
            "set_department",
            "set_full_name",
            "list_pending",
            "list_departments",
            "list_admins",
            "bootstrap_admins",
            "mark_welcomed",
            "set_preferred_language",
            "update_telegram_language",
        }
        assert {
            name
            for name, fn in inspect.getmembers(identity, inspect.iscoroutinefunction)
            if not name.startswith("_")
        } == allowed
        for method, args in [
            ("list_pending", ()),
            ("list_departments", ()),
            ("set_role", (22, Role.ADMIN)),
            ("block", (22,)),
            ("unblock", (22,)),
            ("set_department", (22, "D")),
            ("set_full_name", (22, "X")),
            ("approve", (22, "X", "D", Role.ADMIN)),
        ]:
            with pytest.raises(PermissionDenied):
                await getattr(identity, method)(staff, *args)
        assert await identity.get_principal(22) == staff

    async def test_invalid_status_transitions_rejected(self, identity, staff, admin):
        pending, _ = await identity.register_pending(33, None, None)
        blocked = await identity.block(admin, 22)
        identity.on_status_changed = AsyncMock()
        for p in [pending, blocked, admin, Principal(None, 44)]:
            for method, args, valid in [
                ("block", (), [Status.ACTIVE]),
                ("unblock", (), [Status.BLOCKED]),
                ("approve", ("A", "B", Role.EMPLOYEE), [None, Status.PENDING]),
                ("set_role", (Role.ADMIN,), [Status.ACTIVE, Status.BLOCKED]),
                ("set_department", ("A",), [Status.ACTIVE, Status.BLOCKED]),
                ("set_full_name", ("A",), [Status.ACTIVE, Status.BLOCKED]),
            ]:
                if p.status in valid:
                    continue
                with pytest.raises(InvalidStatusTransition if p.status else NotFound) as caught:
                    await getattr(identity, method)(admin, p.telegram_user_id, *args)
                if p.status:
                    assert caught.value.status == p.status
            assert await identity.get_principal(p.telegram_user_id) == p
        identity.on_status_changed.assert_not_called()

    async def test_ac3_stale_read_is_not_cached_after_invalidation(
        self, identity, staff, admin, monkeypatch, fake_redis
    ):
        original = identity._read

        async def race(uid):
            p = await original(uid)
            await identity.block(admin, uid)
            return p

        with monkeypatch.context() as patch:
            patch.setattr(identity, "_read", race)
            await identity.get_principal(22)
        assert not await fake_redis.exists("idn:22")
        assert (await identity.get_principal(22)).status == Status.BLOCKED

    async def test_get_principal_falls_back_to_db_when_redis_down(self, identity, staff):
        identity.redis = Mock()
        identity.redis.pipeline.side_effect = RedisError()
        assert await identity.get_principal(22) == staff

    async def test_ac3_block_succeeds_when_cache_delete_fails(
        self, identity, staff, admin, log_capture
    ):
        identity.redis = Mock()
        identity.redis.pipeline.side_effect = RedisError()
        assert (await identity.block(admin, 22)).status == Status.BLOCKED
        assert identity.redis.pipeline.call_count == 3
        assert "identity.cache_invalidate_failed" in log_capture.text

    @pytest.mark.parametrize("op", ["set_role", "block"])
    async def test_concurrent_demotions_keep_one_active_admin(self, identity, op):
        await identity.bootstrap_admins([22])
        for _ in range(20):
            a, b = await identity.list_admins()
            args = (Role.EMPLOYEE,) if op == "set_role" else ()
            results = await asyncio.gather(
                *(
                    getattr(identity, op)(actor, target.telegram_user_id, *args)
                    for actor, target in [(a, b), (b, a)]
                ),
                return_exceptions=True,
            )
            assert sum(isinstance(r, LastAdminError) for r in results) == 1
            (survivor,) = await identity.list_admins()
            lost = b if survivor == a else a
            if op == "block":
                await identity.unblock(survivor, lost.telegram_user_id)
            else:
                await identity.set_role(survivor, lost.telegram_user_id, Role.ADMIN)

    async def test_admin_logs_name_both_people_and_the_change(self, identity, admin, log_capture):
        target = await identity.approve(admin, 22, "HiddenName", "HiddenDept", Role.EMPLOYEE)
        await identity.set_department(admin, 22, "Hidden2")
        await identity.set_full_name(admin, 22, "Hidden3")
        await identity.set_role(admin, 22, Role.DIRECTOR)
        await identity.block(admin, 22)
        await identity.unblock(admin, 22)
        events = [r for r in log_capture.records if r["event"].startswith("admin.")]
        assert [(r["event"], r.get("role"), r.get("status")) for r in events] == [
            ("admin.approve", "employee", "active"),
            ("admin.set_department", None, None),
            ("admin.set_full_name", None, None),
            ("admin.set_role", "director", None),
            ("admin.block", None, "blocked"),
            ("admin.unblock", None, "active"),
        ]
        assert admin.employee_id != target.employee_id
        for record in events:
            assert record["actor_employee_id"] == admin.employee_id
            assert record["target_employee_id"] == target.employee_id
            assert set(record) <= ALLOWED_LOG_FIELDS and "dropped_fields" not in record
        assert "Hidden" not in log_capture.text

    async def test_list_pending_returns_display_name_and_requested_at(self, identity, admin):
        for uid in range(100, 151):
            await identity.register_pending(uid, "Name", None)
        accounts = await identity.list_pending(admin)
        assert [a.telegram_user_id for a in accounts] == list(range(100, 150))
        assert accounts[0].display_name == "Name"
        assert accounts[0].requested_at == (await employee(identity, 100)).created_at

    async def test_list_departments_by_name_for_current_admins(self, identity, admin, staff):
        other_admin = await identity.approve(admin, 33, "B", "Accounting", Role.ADMIN)
        [accounting, sales] = await identity.list_departments(admin)
        assert accounting[1] == "Accounting"
        assert sales == ((await employee(identity)).department_id, "Sales")
        await identity.set_role(other_admin, 11, Role.DIRECTOR)
        # `admin` still says administrator, like a profile in the cache.
        with pytest.raises(PermissionDenied):
            await identity.list_departments(admin)

    async def test_ac29_set_full_name_updates_active_and_blocked(self, identity, admin, staff):
        await identity.set_full_name(admin, 22, "  Trần\tB ")
        assert (await identity.get_principal(22)).full_name == "Trần B"
        blocked = await identity.block(admin, 22)
        assert await identity.set_full_name(admin, 22, "B") == replace(blocked, full_name="B")

    async def test_ac29_set_full_name_rejections_change_nothing(self, identity, admin, staff):
        for bad in ["", "\u200b", "x" * 129]:
            with pytest.raises(ValueError):
                await identity.set_full_name(admin, 22, bad)
        assert await identity.get_principal(22) == staff

    async def test_approval_validates_fields_before_insert(self, identity, admin):
        for name, dept in [("", "A"), ("A", "  "), ("a" * 129, "A"), ("A", "x" * 101)]:
            with pytest.raises(ValueError):
                await identity.approve(admin, 22, name, dept, Role.EMPLOYEE)
            assert await employee(identity) is None
        profile = await identity.approve(admin, 22, "  Te\u0302n\x00  B ", "IT';--", Role.EMPLOYEE)
        assert (profile.full_name, profile.department) == ("Tên B", "IT';--")

    async def test_bootstrap_and_registration_can_race(self, identity):
        await asyncio.gather(
            identity.bootstrap_admins([33]), identity.register_pending(33, "X", "id")
        )
        p = await identity.get_principal(33)
        assert (p.role, p.status) == (Role.ADMIN, Status.ACTIVE)

    async def test_approval_concurrent_with_demotion_and_block(self, identity, admin):
        await identity.bootstrap_admins([33])
        other = await identity.get_principal(33)
        results = await asyncio.wait_for(
            asyncio.gather(
                identity.approve(admin, 22, "An", "IT", Role.MANAGER),
                identity.set_role(other, 11, Role.EMPLOYEE),
                identity.block(other, 22),
                return_exceptions=True,
            ),
            timeout=5,
        )
        assert isinstance(results[0], (Principal, PermissionDenied))
        assert isinstance(results[1], Principal)
        assert isinstance(results[2], (Principal, NotFound))
        assert await identity.list_admins() == [other]
