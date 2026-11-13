"""Optional public-key MFA storage. Does not enroll or alter any existing user."""

import sqlalchemy as sa
from alembic import op

revision = "c7f31a9b2e60"
down_revision = "4b7e91a0c2d3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "webauthn_credentials",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("credential_id", sa.String(1400), nullable=False, unique=True),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("sign_count", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_webauthn_credentials_user_id", "webauthn_credentials", ["user_id"])
    op.create_table(
        "webauthn_challenges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("pending_id", sa.Uuid(), sa.ForeignKey("pending_authentications.id")),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("auth_sessions.id")),
        sa.Column("security_generation", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.String(30), nullable=False),
        sa.Column("challenge", sa.LargeBinary(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column("verified_at", sa.DateTime(timezone=True)),
        sa.Column("grant_used", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_webauthn_challenges_user_id", "webauthn_challenges", ["user_id"])


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT count(*) FROM users WHERE two_factor_method = 'webauthn'")
    ):
        raise RuntimeError("Verified factor migration is required before removing WebAuthn storage")
    op.drop_table("webauthn_challenges")
    op.drop_table("webauthn_credentials")
