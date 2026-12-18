from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from lavian.db.models import Department, Employee
from lavian.identity.types import Principal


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
    return Principal(
        employee.id,
        telegram_user_id,
        employee.full_name,
        department,
        employee.role,
        employee.status,
        employee.welcomed_at is not None,
        employee.preferred_language,
        employee.telegram_language_code,
    )
