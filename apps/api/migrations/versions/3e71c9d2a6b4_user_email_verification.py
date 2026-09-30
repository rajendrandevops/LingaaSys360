"""add verified user email state

Revision ID: 3e71c9d2a6b4
Revises: f1c4d9e7a201
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3e71c9d2a6b4"
down_revision: str | None = "f1c4d9e7a201"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_users_email_verified_at", "users", ["email_verified_at"], unique=False)
    op.execute(
        """
        UPDATE users
        SET email_verified_at = created_at
        WHERE email IS NOT NULL
          AND deleted_at IS NULL
          AND (
            two_factor_method = 'email'
            OR is_super_admin = true
          )
        """
    )


def downgrade() -> None:
    op.drop_index("ix_users_email_verified_at", table_name="users")
    op.drop_column("users", "email_verified_at")
