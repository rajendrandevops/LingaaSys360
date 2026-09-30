"""retain audit links while removing deleted users from administration

Revision ID: f1c4d9e7a201
Revises: b62c1f0e947a
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "f1c4d9e7a201"
down_revision: str | None = "b62c1f0e947a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "deleted_at")
