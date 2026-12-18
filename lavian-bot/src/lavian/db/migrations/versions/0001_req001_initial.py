"""Whole schema of REQ-001 (DESIGN-001, "Data model").

Revision ID: 0001
Revises: -
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None

ENUMS = {
    "ui_language": ("vi", "en", "id"),
    "employee_role": ("employee", "manager", "director", "admin"),
    "employee_status": ("pending", "active", "blocked"),
    "memory_category": ("work", "preference", "project", "other"),
}


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def _timestamp() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    # Not used yet; enabled here so that M4 needs no extra privileges later.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    for name, values in ENUMS.items():
        labels = ", ".join(f"'{value}'" for value in values)
        op.execute(f"CREATE TYPE {name} AS ENUM ({labels})")

    op.create_table(
        "departments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("created_at", _timestamp(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_departments"),
    )
    op.create_index(
        "uq_departments_name_lower", "departments", [sa.text("lower(name)")], unique=True
    )

    op.create_table(
        "employees",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("telegram_display_name", sa.String(128), nullable=True),
        sa.Column("full_name", sa.String(128), nullable=True),
        sa.Column("department_id", sa.Integer(), nullable=True),
        sa.Column("role", _enum("employee_role"), server_default="employee", nullable=False),
        sa.Column("status", _enum("employee_status"), server_default="pending", nullable=False),
        sa.Column("preferred_language", _enum("ui_language"), nullable=True),
        sa.Column("telegram_language_code", sa.String(16), nullable=True),
        sa.Column("manager_id", sa.BigInteger(), nullable=True),
        sa.Column("approved_by", sa.BigInteger(), nullable=True),
        sa.Column("approved_at", _timestamp(), nullable=True),
        sa.Column("blocked_at", _timestamp(), nullable=True),
        sa.Column("welcomed_at", _timestamp(), nullable=True),
        sa.Column("created_at", _timestamp(), nullable=False),
        sa.Column("updated_at", _timestamp(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_employees"),
        sa.UniqueConstraint("telegram_user_id", name="uq_employees_telegram_user_id"),
        sa.ForeignKeyConstraint(
            ["department_id"], ["departments.id"], name="fk_employees_department_id"
        ),
        sa.ForeignKeyConstraint(["manager_id"], ["employees.id"], name="fk_employees_manager_id"),
        sa.ForeignKeyConstraint(["approved_by"], ["employees.id"], name="fk_employees_approved_by"),
    )
    op.create_index("ix_employees_status", "employees", ["status"])
    op.create_index("ix_employees_status_blocked_at", "employees", ["status", "blocked_at"])

    op.create_table(
        "memory_items",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("employee_id", sa.BigInteger(), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("source_language", _enum("ui_language"), nullable=True),
        sa.Column("category", _enum("memory_category"), nullable=False),
        sa.Column("source_session_id", sa.Uuid(), nullable=False),
        sa.Column("source_turn", sa.Integer(), nullable=False),
        sa.Column("source_at", _timestamp(), nullable=False),
        sa.Column("created_at", _timestamp(), nullable=False),
        sa.Column("updated_at", _timestamp(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_memory_items"),
        sa.ForeignKeyConstraint(
            ["employee_id"],
            ["employees.id"],
            name="fk_memory_items_employee_id",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "content ?& array['vi','en','id']", name="ck_memory_items_content_languages"
        ),
    )
    op.create_index(
        "ix_memory_items_employee_id_updated_at",
        "memory_items",
        ["employee_id", sa.text("updated_at DESC")],
    )


def downgrade() -> None:
    op.drop_table("memory_items")
    op.drop_table("employees")
    op.drop_table("departments")
    for name in reversed(ENUMS):
        op.execute(f"DROP TYPE {name}")
    # The vector extension stays: it may have existed before the upgrade.
