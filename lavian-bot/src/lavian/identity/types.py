import unicodedata
from dataclasses import dataclass
from datetime import datetime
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
    MANAGE_DOCUMENTS = "manage_documents"


class PermissionDenied(Exception):  # noqa: N818
    pass


class NotFound(Exception):  # noqa: N818
    pass


class InvalidStatusTransition(Exception):  # noqa: N818
    def __init__(self, status: EmployeeStatus):
        self.status = status
        super().__init__(status.value)


NAME_LIMIT = 128
DEPARTMENT_LIMIT = 100


class LastAdminError(Exception):
    """The operation would leave no active administrator."""


def clean_text(value: str) -> str:
    spaced = " ".join(value.split())
    visible = "".join(c for c in spaced if unicodedata.category(c) not in {"Cc", "Cf", "Cs"})
    return unicodedata.normalize("NFC", " ".join(visible.split()))


def language_code_or_none(value: str | None) -> str | None:
    if (
        not value
        or not value.strip()
        or any(unicodedata.category(c) in {"Cc", "Cf", "Cs"} for c in value)
    ):
        return None
    return value[:16]


def display_name_or_none(value: str | None) -> str | None:
    return clean_text(value or "")[:NAME_LIMIT] or None


@dataclass(frozen=True)
class PendingAccount:
    telegram_user_id: int
    display_name: str | None
    requested_at: datetime

    @classmethod
    def from_telegram(
        cls, telegram_user_id: int, display_name: str | None, requested_at: datetime
    ) -> "PendingAccount":
        return cls(telegram_user_id, display_name_or_none(display_name), requested_at)
