"""Offline draft: durable installer lifecycle, no trust/policy seeds.

Not applied or PostgreSQL-qualified. Parent is the existing guarded f4 draft;
deployment must qualify that ancestry, not stamp around its protections.
"""

import sqlalchemy as sa
from alembic import op

revision = "a2m2026112301"
down_revision = "f4a83b29d610"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "installer_lifecycle_policy",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("broker_key_pem", sa.Text(), nullable=False),
        sa.CheckConstraint("id = 1 AND revision > 0", name="ck_installer_policy_singleton"),
    )
    op.create_table(
        "installer_operations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("request_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("machine_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("package_sha256", sa.String(64), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("device_uid", sa.String(120)),
        sa.Column("credential_hash", sa.String(64)),
        sa.Column(
            "issuer_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("auth_sessions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id", ondelete="RESTRICT")),
        sa.Column("security_generation", sa.Integer(), nullable=False),
        sa.Column("policy_revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "kind IN ('install','remove','repair','upgrade','feature')", name="ck_installer_kind"
        ),
        sa.CheckConstraint(
            "state IN ('approved','started','completion_pending','failed','recovery_required','revoked')",
            name="ck_installer_state",
        ),
        sa.CheckConstraint(
            "version >= 0 AND policy_revision > 0 AND expires_at > created_at",
            name="ck_installer_validity",
        ),
        sa.CheckConstraint("length(package_sha256) = 64", name="ck_installer_digest"),
        sa.CheckConstraint(
            "(device_id IS NULL AND device_uid IS NULL AND credential_hash IS NULL AND kind = 'install') OR (device_id IS NOT NULL AND device_uid IS NOT NULL AND credential_hash IS NOT NULL)",
            name="ck_installer_binding",
        ),
    )
    op.create_index(
        "uq_installer_active_machine",
        "installer_operations",
        ["machine_id"],
        unique=True,
        postgresql_where=sa.text("state <> 'revoked'"),
        sqlite_where=sa.text("state <> 'revoked'"),
    )
    op.create_index(
        "uq_installer_active_device",
        "installer_operations",
        ["device_id"],
        unique=True,
        postgresql_where=sa.text("state <> 'revoked'"),
        sqlite_where=sa.text("state <> 'revoked'"),
    )
    op.create_table(
        "installer_start_claims",
        sa.Column(
            "operation_id",
            sa.Uuid(),
            sa.ForeignKey("installer_operations.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("claim_id", sa.Uuid(), unique=True, nullable=False),
        sa.Column("request_digest", sa.String(64), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "installer_operation_receipts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "operation_id",
            sa.Uuid(),
            sa.ForeignKey("installer_operations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("state", sa.String(24), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "state IN ('completion_pending','failed','recovery_required')",
            name="ck_installer_receipt_state",
        ),
    )
    op.create_index(
        "uq_installer_receipt_version",
        "installer_operation_receipts",
        ["operation_id", "version"],
        unique=True,
    )
    op.execute("""
        CREATE FUNCTION lingaasys_installer_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN
          RAISE EXCEPTION 'Installer history is append-only' USING ERRCODE = '23514';
        END; $$
    """)
    for table in ("installer_start_claims", "installer_operation_receipts"):
        op.execute(
            f"CREATE TRIGGER installer_history_guard BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION lingaasys_installer_append_only()"
        )
    op.execute("""
        CREATE FUNCTION lingaasys_installer_transition() RETURNS trigger
        LANGUAGE plpgsql AS $$ BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Installer history cannot be deleted' USING ERRCODE = '23514';
          END IF;
          IF ROW(NEW.id, NEW.request_id, NEW.machine_id, NEW.kind,
                 NEW.package_sha256, NEW.issuer_id, NEW.session_id,
                 NEW.security_generation, NEW.policy_revision,
                 NEW.created_at, NEW.expires_at)
             IS DISTINCT FROM
             ROW(OLD.id, OLD.request_id, OLD.machine_id, OLD.kind,
                 OLD.package_sha256, OLD.issuer_id, OLD.session_id,
                 OLD.security_generation, OLD.policy_revision,
                 OLD.created_at, OLD.expires_at)
             OR NEW.version <> OLD.version + 1
             OR (OLD.revoked_at IS NOT NULL AND NEW.revoked_at IS DISTINCT FROM OLD.revoked_at)
             OR (OLD.device_id IS NOT NULL AND ROW(NEW.device_id,NEW.device_uid,NEW.credential_hash)
                 IS DISTINCT FROM ROW(OLD.device_id,OLD.device_uid,OLD.credential_hash))
             OR (OLD.device_id IS NULL AND NEW.device_id IS NOT NULL AND
                 NOT (OLD.kind = 'install' AND OLD.state = 'started' AND NEW.state = 'started'))
             OR NOT (
               (OLD.state = 'approved' AND NEW.state IN ('started','revoked')) OR
               (OLD.state = 'started' AND NEW.state IN ('started','completion_pending','failed','recovery_required')) OR
               (OLD.state IN ('completion_pending','failed','recovery_required') AND NEW.state = 'recovery_required')
             ) THEN
            RAISE EXCEPTION 'Installer transition rejected' USING ERRCODE = '23514';
          END IF;
          RETURN NEW;
        END; $$
    """)
    op.execute(
        "CREATE TRIGGER installer_operation_guard BEFORE UPDATE OR DELETE ON installer_operations FOR EACH ROW EXECUTE FUNCTION lingaasys_installer_transition()"
    )


def downgrade():
    # Never erase attempt/claim/audit history as an automatic recovery action.
    raise RuntimeError("Installer lifecycle downgrade requires approved archival recovery")
