"""Offline draft: one native execution permit per durable start. NOT APPLIED."""

import sqlalchemy as sa
from alembic import op

revision = "a2n2026112301"
down_revision = "a2m2026112301"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "installer_msi_permits",
        sa.Column(
            "operation_id",
            sa.Uuid(),
            sa.ForeignKey("installer_start_claims.operation_id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("nonce", sa.String(64), nullable=False, unique=True),
        sa.Column("product_code", sa.String(38), nullable=False),
        sa.Column("payload_digest", sa.String(64), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "length(nonce) = 64 AND length(product_code) = 38 AND length(payload_digest) = 64 AND expires_at > issued_at",
            name="ck_installer_msi_permit",
        ),
        sa.CheckConstraint(
            "length(nonce) = 64 AND length(payload_digest) = 64", name="ck_msi_permit_digest"
        ),
        sa.CheckConstraint("expires_at > issued_at", name="ck_msi_permit_validity"),
    )
    op.execute(
        "CREATE TRIGGER installer_msi_permit_guard BEFORE UPDATE OR DELETE ON installer_msi_permits FOR EACH ROW EXECUTE FUNCTION lingaasys_installer_append_only()"
    )


def downgrade():
    raise RuntimeError("Native MSI permit history requires approved archival recovery")
