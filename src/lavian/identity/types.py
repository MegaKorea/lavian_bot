from dataclasses import dataclass
from enum import StrEnum

from lavian.db.models import EmployeeStatus as EmployeeStatus
from lavian.db.models import Role as Role
from lavian.i18n.types import Lang


@dataclass(frozen=True)
class Principal:
    employee_id: int | None
    telegram_user_id: int
    full_name: str | None = None
    department: str | None = None
    role: Role = Role.EMPLOYEE
    status: EmployeeStatus | None = None
    welcomed: bool = False
    preferred_language: Lang | None = None
    telegram_language_code: str | None = None


class Permission(StrEnum):
    CHAT = "chat"
    MANAGE_EMPLOYEES = "manage_employees"


class PermissionDenied(Exception):  # noqa: N818
    pass


class NotFound(Exception):  # noqa: N818
    pass


class InvalidStatusTransition(Exception):  # noqa: N818
    def __init__(self, status: EmployeeStatus):
        self.status = status
        super().__init__(status.value)
