"""Give the CHECK constraint of memory_items the name that the models use.

0001 passed the complete name to Alembic, which added the prefix of the naming convention again.

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | None = None
depends_on: str | None = None

NAME_IN_0001 = "ck_memory_items_ck_memory_items_content_languages"
NAME_IN_MODELS = "ck_memory_items_content_languages"


def _rename(old: str, new: str) -> None:
    # Plain SQL: the naming convention is not applied, and existing rows are not checked again.
    op.execute(f"ALTER TABLE memory_items RENAME CONSTRAINT {old} TO {new}")


def upgrade() -> None:
    _rename(NAME_IN_0001, NAME_IN_MODELS)


def downgrade() -> None:
    _rename(NAME_IN_MODELS, NAME_IN_0001)
