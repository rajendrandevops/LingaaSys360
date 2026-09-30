"""safe TOTP re-enrollment

Revision ID: a831e2d64f09
Revises: 7c4f8d9a21b3
Create Date: 2026-09-27
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a831e2d64f09"
down_revision: str | None = "7c4f8d9a21b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "totp_enrollments",
        sa.Column("pending_secret_ciphertext", sa.LargeBinary(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("totp_enrollments", "pending_secret_ciphertext")
