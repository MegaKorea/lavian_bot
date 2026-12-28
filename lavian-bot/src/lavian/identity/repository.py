from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from lavian.core import clock
from lavian.db.models import Department, Employee
from lavian.i18n.types import Lang
from lavian.identity.types import EmployeeStatus, NotFound, PendingAccount, Principal, Role


async def read_profile(session: AsyncSession, telegram_user_id: int) -> Principal:
    row = (
        await session.execute(
            select(Employee, Department.name)
            .outerjoin(Department)
            .where(Employee.telegram_user_id == telegram_user_id)
        )
    ).one_or_none()
    if row is None:
        return Principal(None, telegram_user_id)
    employee, department = row
    return profile(employee, department)


async def read_profile_by_id(session: AsyncSession, employee_id: int) -> Principal | None:
    """Like `read_profile`, for the worker, which has only the ID."""
    row = (
        await session.execute(
            select(Employee, Department.name)
            .outerjoin(Department)
            .where(Employee.id == employee_id)
        )
    ).one_or_none()
    return profile(*row) if row else None


def profile(employee: Employee, department: str | None) -> Principal:
    return Principal(
        employee.id,
        employee.telegram_user_id,
        employee.full_name,
        department,
        employee.role,
        employee.status,
        employee.welcomed_at is not None,
        employee.preferred_language,
        employee.telegram_language_code,
    )


_ACTIVE_ADMIN = (Employee.role == Role.ADMIN, Employee.status == EmployeeStatus.ACTIVE)


async def lock_admins(session: AsyncSession) -> set[int]:
    # Every removal locks the same ordered rows before locking its target.
    ids = await session.scalars(
        select(Employee.id)
        .where(*_ACTIVE_ADMIN)
        .order_by(Employee.id)
        .with_for_update(key_share=True)
    )
    return set(ids)


async def active_admin(session: AsyncSession, actor: Principal) -> bool:
    return (
        await session.scalar(
            select(Employee.id).where(
                Employee.id == actor.employee_id,
                Employee.telegram_user_id == actor.telegram_user_id,
                *_ACTIVE_ADMIN,
            )
        )
        is not None
    )


async def is_active_admin(session: AsyncSession, employee_id: int) -> bool:
    """Like `active_admin`, for the worker, which has only the ID."""
    statement = select(Employee.id).where(Employee.id == employee_id, *_ACTIVE_ADMIN)
    return await session.scalar(statement) is not None


async def lock_employee(session: AsyncSession, uid: int) -> Employee:
    employee = await session.scalar(
        select(Employee).where(Employee.telegram_user_id == uid).with_for_update(key_share=True)
    )
    if employee is None:
        raise NotFound
    return employee


async def department_id(session: AsyncSession, name: str) -> int:
    # Preserve the spelling chosen on first insert, including concurrent approvals.
    stmt = (
        insert(Department)
        .values(name=name)
        .on_conflict_do_update(
            index_elements=[func.lower(Department.name)], set_={"name": Department.name}
        )
        .returning(Department.id)
    )
    return (await session.execute(stmt)).scalar_one()


async def departments(session: AsyncSession) -> list[tuple[int, str]]:
    rows = await session.execute(select(Department.id, Department.name).order_by(Department.name))
    return [(row.id, row.name) for row in rows]


async def ensure_pending(
    session: AsyncSession, uid: int, display: str | None = None, code: str | None = None
) -> bool:
    return (
        await session.scalar(
            insert(Employee)
            .values(
                telegram_user_id=uid, telegram_display_name=display, telegram_language_code=code
            )
            .on_conflict_do_nothing(index_elements=[Employee.telegram_user_id])
            .returning(Employee.id)
        )
        is not None
    )


async def bootstrap(session: AsyncSession, uid: int) -> bool:
    values = dict(role=Role.ADMIN, status=EmployeeStatus.ACTIVE, approved_at=clock.now())
    return (
        await session.scalar(
            insert(Employee)
            .values(telegram_user_id=uid, **values)
            .on_conflict_do_update(
                index_elements=[Employee.telegram_user_id],
                set_={**values, "updated_at": clock.now()},
                where=Employee.status == EmployeeStatus.PENDING,
            )
            .returning(Employee.id)
        )
        is not None
    )


async def pending_accounts(session: AsyncSession, limit: int) -> list[PendingAccount]:
    rows = await session.scalars(
        select(Employee)
        .where(Employee.status == EmployeeStatus.PENDING)
        .order_by(Employee.created_at, Employee.id)
        .limit(limit)
    )
    return [PendingAccount(e.telegram_user_id, e.telegram_display_name, e.created_at) for e in rows]


async def admins(session: AsyncSession) -> list[Principal]:
    rows = await session.execute(
        select(Employee, Department.name)
        .outerjoin(Department)
        .where(*_ACTIVE_ADMIN)
        .order_by(Employee.id)
    )
    return [profile(e, dept) for e, dept in rows]


async def mark_welcomed(session: AsyncSession, employee_id: int) -> int:
    uid = await session.scalar(
        update(Employee)
        .where(Employee.id == employee_id, Employee.welcomed_at.is_(None))
        .values(welcomed_at=clock.now())
        .returning(Employee.telegram_user_id)
    )
    if uid is None:
        uid = await session.scalar(
            select(Employee.telegram_user_id).where(Employee.id == employee_id)
        )
    if uid is None:
        raise NotFound
    return uid


async def prefer_language(session: AsyncSession, principal: Principal, lang: Lang) -> bool:
    return (
        await session.scalar(
            update(Employee)
            .where(
                Employee.id == principal.employee_id,
                Employee.telegram_user_id == principal.telegram_user_id,
                Employee.status == EmployeeStatus.ACTIVE,
            )
            .values(preferred_language=lang)
            .returning(Employee.id)
        )
        is not None
    )


async def update_code(
    session: AsyncSession, uid: int, code: str, *, pending_only: bool = False
) -> bool:
    stmt = update(Employee).where(
        Employee.telegram_user_id == uid, Employee.telegram_language_code.is_distinct_from(code)
    )
    if pending_only:
        stmt = stmt.where(Employee.status == EmployeeStatus.PENDING)
    return (
        await session.scalar(stmt.values(telegram_language_code=code).returning(Employee.id))
        is not None
    )
