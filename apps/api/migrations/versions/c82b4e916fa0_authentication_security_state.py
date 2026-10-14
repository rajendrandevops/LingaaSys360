"""Add authentication strength, security generations, and bound TOTP setup.

Existing sessions/challenges fail closed through conservative server defaults.
No account policy or factor is modified. Coordinate deployment before application upgrade.
"""

import sqlalchemy as sa
from alembic import op

revision = "c82b4e916fa0"
down_revision = "3e71c9d2a6b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("security_generation", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column(
        "auth_sessions",
        sa.Column("security_generation", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "auth_sessions",
        sa.Column(
            "authentication_strength", sa.String(20), nullable=False, server_default="legacy"
        ),
    )
    op.add_column(
        "auth_sessions",
        sa.Column("verification_attempt_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "pending_authentications",
        sa.Column("security_generation", sa.Integer(), nullable=False, server_default="-1"),
    )
    op.add_column(
        "totp_enrollments", sa.Column("pending_authentication_id", sa.Uuid(), nullable=True)
    )
    op.add_column("totp_enrollments", sa.Column("pending_session_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_totp_pending_authentication",
        "totp_enrollments",
        "pending_authentications",
        ["pending_authentication_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_totp_pending_session",
        "totp_enrollments",
        "auth_sessions",
        ["pending_session_id"],
        ["id"],
    )
    op.add_column(
        "totp_enrollments",
        sa.Column("pending_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "totp_enrollments",
        sa.Column("pending_attempt_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column("totp_enrollments", sa.Column("last_accepted_step", sa.Integer(), nullable=True))


def downgrade() -> None:
    # Never resume the old, vulnerable authentication implementation with live sessions.
    op.execute("UPDATE auth_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE revoked_at IS NULL")
    op.execute(
        "UPDATE pending_authentications SET consumed_at = CURRENT_TIMESTAMP WHERE consumed_at IS NULL"
    )
    op.drop_constraint("fk_totp_pending_session", "totp_enrollments", type_="foreignkey")
    op.drop_constraint("fk_totp_pending_authentication", "totp_enrollments", type_="foreignkey")
    for name in (
        "last_accepted_step",
        "pending_attempt_count",
        "pending_expires_at",
        "pending_session_id",
        "pending_authentication_id",
    ):
        op.drop_column("totp_enrollments", name)
    op.drop_column("pending_authentications", "security_generation")
    op.drop_column("auth_sessions", "authentication_strength")
    op.drop_column("auth_sessions", "verification_attempt_count")
    op.drop_column("auth_sessions", "security_generation")
    op.drop_column("users", "security_generation")
