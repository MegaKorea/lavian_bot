"""Tables of REQ-001 (DESIGN-001, "Data model"). The migrations must create the same schema."""

from datetime import datetime
from enum import StrEnum
from typing import Final
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    MetaData,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from lavian.core import clock
from lavian.i18n.types import Lang


class Role(StrEnum):
    EMPLOYEE = "employee"
    MANAGER = "manager"
    DIRECTOR = "director"
    ADMIN = "admin"


class EmployeeStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    BLOCKED = "blocked"


class MemoryCategory(StrEnum):
    WORK = "work"
    PREFERENCE = "preference"
    PROJECT = "project"
    OTHER = "other"


def _pg_enum(enum_class: type[StrEnum], name: str) -> Enum:
    """Store the values; SQLAlchemy would use the member names by default."""
    return Enum(enum_class, name=name, values_callable=lambda cls: [item.value for item in cls])


_UI_LANGUAGE: Final = _pg_enum(Lang, "ui_language")


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True)}  # noqa: RUF012 (SQLAlchemy API)


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


Index("uq_departments_name_lower", func.lower(Department.name), unique=True)


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = (
        Index("ix_employees_status", "status"),
        Index("ix_employees_status_blocked_at", "status", "blocked_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    # Chosen by the Telegram user: untrusted, only shown to admins to recognise a request.
    telegram_display_name: Mapped[str | None] = mapped_column(String(128))
    full_name: Mapped[str | None] = mapped_column(String(128))
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    role: Mapped[Role] = mapped_column(
        _pg_enum(Role, "employee_role"), server_default=Role.EMPLOYEE.value
    )
    status: Mapped[EmployeeStatus] = mapped_column(
        _pg_enum(EmployeeStatus, "employee_status"), server_default=EmployeeStatus.PENDING.value
    )
    # Chosen with /lang; None means never chosen.
    preferred_language: Mapped[Lang | None] = mapped_column(_UI_LANGUAGE)
    # Latest IETF code sent by Telegram, unmodified; for messages the bot sends on its own.
    telegram_language_code: Mapped[str | None] = mapped_column(String(16))
    # Not used by REQ-001.
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("employees.id"))
    approved_at: Mapped[datetime | None]
    blocked_at: Mapped[datetime | None]
    welcomed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=clock.now)
    updated_at: Mapped[datetime] = mapped_column(default=clock.now, onupdate=clock.now)


class MemoryItem(Base):
    __tablename__ = "memory_items"
    __table_args__ = (
        CheckConstraint("content ?& array['vi','en','id']", name="content_languages"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id", ondelete="CASCADE"))
    # {"vi": ..., "en": ..., "id": ...} (ADR-009)
    content: Mapped[dict[str, str]] = mapped_column(JSONB)
    # Language the user spoke; None means none of the supported ones.
    source_language: Mapped[Lang | None] = mapped_column(_UI_LANGUAGE)
    category: Mapped[MemoryCategory] = mapped_column(_pg_enum(MemoryCategory, "memory_category"))
    # The latest conversation turn that contributed to the content (AC-14).
    source_session_id: Mapped[UUID]
    source_turn: Mapped[int]
    source_at: Mapped[datetime]
    created_at: Mapped[datetime] = mapped_column(default=clock.now)
    updated_at: Mapped[datetime] = mapped_column(default=clock.now, onupdate=clock.now)


Index(
    "ix_memory_items_employee_id_updated_at",
    MemoryItem.employee_id,
    MemoryItem.updated_at.desc(),
)
