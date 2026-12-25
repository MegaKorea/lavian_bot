"""Company documents and their passages (DESIGN-002, "Data model").

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | None = None
depends_on: str | None = None

ENUMS = {
    "document_status": ("processing", "ready", "failed"),
    "document_scope": ("company", "departments", "roles"),
    "document_format": ("pdf", "docx", "xlsx", "txt", "md"),
}


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def _timestamp() -> sa.DateTime:
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    for name, values in ENUMS.items():
        labels = ", ".join(f"'{value}'" for value in values)
        op.execute(f"CREATE TYPE {name} AS ENUM ({labels})")

    op.create_table(
        "documents",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("title", sa.String(128), nullable=False),
        sa.Column("file_format", _enum("document_format"), nullable=False),
        sa.Column("scope", _enum("document_scope"), nullable=False),
        sa.Column(
            "department_ids", postgresql.ARRAY(sa.Integer()), server_default="{}", nullable=False
        ),
        sa.Column("roles", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False),
        sa.Column("status", _enum("document_status"), server_default="processing", nullable=False),
        sa.Column("failure", sa.String(32), nullable=True),
        sa.Column("replaces_id", sa.BigInteger(), nullable=True),
        sa.Column("telegram_file_id", sa.Text(), nullable=True),
        sa.Column("responsible_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", _timestamp(), nullable=False),
        sa.Column("claimed_at", _timestamp(), nullable=True),
        sa.Column("unit_count", sa.Integer(), nullable=True),
        sa.Column("page_units", sa.Integer(), nullable=True),
        sa.Column("embedding_model", sa.String(128), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
        sa.UniqueConstraint("replaces_id", name="uq_documents_replaces_id"),
        sa.ForeignKeyConstraint(
            ["replaces_id"], ["documents.id"], name="fk_documents_replaces_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["responsible_id"], ["employees.id"], name="fk_documents_responsible_id"
        ),
        # `op.f` marks a complete name. Without it Alembic adds the prefix again, as in 0001.
        sa.CheckConstraint(
            "(scope = 'departments') = (cardinality(department_ids) > 0)",
            name=op.f("ck_documents_departments_scope"),
        ),
        sa.CheckConstraint(
            "(scope = 'roles') = (cardinality(roles) > 0)", name=op.f("ck_documents_roles_scope")
        ),
        sa.CheckConstraint(
            "roles <@ ARRAY['employee', 'manager', 'director']",
            name=op.f("ck_documents_known_roles"),
        ),
    )

    op.create_table(
        "document_passages",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("place_kind", sa.String(8), nullable=True),
        sa.Column("place", sa.String(200), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", VECTOR(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_document_passages"),
        sa.UniqueConstraint("document_id", "ordinal", name="uq_document_passages_document_id"),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name="fk_document_passages_document_id",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "place_kind IN ('page', 'section', 'sheet', 'quote')",
            name=op.f("ck_document_passages_place_kind"),
        ),
        sa.CheckConstraint(
            "(place_kind IS NULL) = (place IS NULL)",
            name=op.f("ck_document_passages_place_with_kind"),
        ),
    )


def downgrade() -> None:
    op.drop_table("document_passages")
    op.drop_table("documents")
    for name in reversed(ENUMS):
        op.execute(f"DROP TYPE {name}")
