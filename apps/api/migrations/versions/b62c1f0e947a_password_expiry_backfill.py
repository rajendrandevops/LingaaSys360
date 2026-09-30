"""backfill default password expiration

Revision ID: b62c1f0e947a
Revises: a831e2d64f09
Create Date: 2026-09-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b62c1f0e947a"
down_revision: str | None = "a831e2d64f09"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE users
        SET password_expires_at = password_changed_at + INTERVAL '90 days'
        WHERE password_expires_at IS NULL
          AND password_never_expires = false
        """
    )


def downgrade() -> None:
    # Preserve account security state during downgrade.
    pass
