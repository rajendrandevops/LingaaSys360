"""OFFLINE DRAFT: unused administrative delegation persistence, no backfill.

Parent verified from source as e6b4a92f7c31. This revision has not been applied.
No organization anchor, permission, role association or grant is inserted.
"""

import sqlalchemy as sa
from alembic import op

revision = "f4a83b29d610"
down_revision = "e6b4a92f7c31"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "organization_security_states",
        sa.Column("organization_id", sa.Uuid(), primary_key=True),
        sa.Column("deployment_slot", sa.Integer(), server_default="1", nullable=False),
        sa.Column("authorization_version", sa.BigInteger(), server_default="1", nullable=False),
        sa.Column("policy_revision", sa.String(80), nullable=False),
        sa.Column("registry_digest", sa.String(64), nullable=False),
        sa.UniqueConstraint("deployment_slot", name="uq_org_security_singleton"),
        sa.CheckConstraint("deployment_slot = 1", name="ck_org_security_singleton"),
        sa.CheckConstraint("authorization_version > 0", name="ck_org_security_version"),
        sa.CheckConstraint("length(trim(policy_revision)) > 0", name="ck_org_security_policy"),
        sa.CheckConstraint(
            "length(registry_digest) = 64 AND registry_digest = lower(registry_digest)",
            name="ck_org_security_digest",
        ),
    )
    op.create_table(
        "administrative_delegations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("subject_user_id", sa.Uuid(), nullable=False),
        sa.Column("capability", sa.String(120), nullable=False),
        sa.Column("granted_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.BigInteger(), server_default="1", nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("revocation_reason_code", sa.String(32), nullable=True),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organization_security_states.organization_id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["subject_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["granted_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["revoked_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["capability"], ["permissions.key"], ondelete="RESTRICT"),
        sa.UniqueConstraint("organization_id", "id", name="uq_admin_delegation_org_id"),
        sa.UniqueConstraint("organization_id", "request_id", name="uq_admin_delegation_request"),
        sa.CheckConstraint("version > 0", name="ck_admin_delegation_version"),
        sa.CheckConstraint(
            "capability IN ('users:view','users:create','users:edit','users:disable','users:assign_roles','users:assign_departments')",
            name="ck_admin_delegation_capability",
        ),
        sa.CheckConstraint(
            "granted_by_user_id <> subject_user_id", name="ck_admin_delegation_no_self_grant"
        ),
        sa.CheckConstraint(
            "expires_at > valid_from AND valid_from >= created_at",
            name="ck_admin_delegation_validity",
        ),
        sa.CheckConstraint(
            "(revoked_at IS NULL AND revoked_by_user_id IS NULL AND revocation_reason_code IS NULL AND version = 1) OR (revoked_at IS NOT NULL AND revoked_by_user_id IS NOT NULL AND revocation_reason_code IS NOT NULL AND revoked_at >= created_at AND version > 1 AND revocation_reason_code IN ('root_revoked','role_changed','grantor_inactive','subject_inactive','policy_changed','replaced'))",
            name="ck_admin_delegation_revocation",
        ),
    )
    op.execute("""
        CREATE FUNCTION lingaasys_org_security_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Organization security history is immutable' USING ERRCODE = '23514';
          END IF;
          IF NEW.organization_id <> OLD.organization_id OR NEW.deployment_slot <> OLD.deployment_slot
             OR NEW.authorization_version < OLD.authorization_version
             OR ((NEW.policy_revision <> OLD.policy_revision OR NEW.registry_digest <> OLD.registry_digest)
                 AND NEW.authorization_version <= OLD.authorization_version) THEN
            RAISE EXCEPTION 'Invalid organization security transition' USING ERRCODE = '23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER organization_security_transition_guard
        BEFORE UPDATE OR DELETE ON organization_security_states
        FOR EACH ROW EXECUTE FUNCTION lingaasys_org_security_guard()
    """)
    op.create_index(
        "ix_admin_delegation_subject_cap",
        "administrative_delegations",
        ["organization_id", "subject_user_id", "capability"],
    )
    op.create_index(
        "ix_admin_delegation_expiry",
        "administrative_delegations",
        ["organization_id", "expires_at"],
    )
    op.create_table(
        "administrative_delegation_departments",
        sa.Column("organization_id", sa.Uuid(), primary_key=True),
        sa.Column("delegation_id", sa.Uuid(), primary_key=True),
        sa.Column("department_id", sa.Uuid(), primary_key=True),
        sa.ForeignKeyConstraint(
            ["organization_id", "delegation_id"],
            ["administrative_delegations.organization_id", "administrative_delegations.id"],
            ondelete="RESTRICT",
            name="fk_admin_delegation_scope_parent",
        ),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"], ondelete="RESTRICT"),
    )
    op.create_index(
        "ix_admin_delegation_scope_department",
        "administrative_delegation_departments",
        ["organization_id", "department_id", "delegation_id"],
    )
    # A row CHECK cannot compare OLD and NEW state. No migration is run here.
    op.execute("""
        CREATE FUNCTION lingaasys_delegation_terminal_guard() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' OR OLD.revoked_at IS NOT NULL THEN
            RAISE EXCEPTION 'Administrative delegation history is terminal'
              USING ERRCODE = '23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER administrative_delegation_terminal_guard
        BEFORE UPDATE OR DELETE ON administrative_delegations
        FOR EACH ROW EXECUTE FUNCTION lingaasys_delegation_terminal_guard()
    """)


def downgrade():
    connection = op.get_bind()
    for table in (
        "administrative_delegation_departments",
        "administrative_delegations",
        "organization_security_states",
    ):
        if connection.execute(sa.select(sa.func.count()).select_from(sa.table(table))).scalar_one():
            raise RuntimeError("Cannot downgrade administrative delegation history")
    op.drop_index(
        "ix_admin_delegation_scope_department", table_name="administrative_delegation_departments"
    )
    op.drop_table("administrative_delegation_departments")
    op.drop_index("ix_admin_delegation_expiry", table_name="administrative_delegations")
    op.drop_index("ix_admin_delegation_subject_cap", table_name="administrative_delegations")
    op.drop_table("administrative_delegations")
    op.execute("DROP FUNCTION lingaasys_delegation_terminal_guard()")
    op.drop_table("organization_security_states")
    op.execute("DROP FUNCTION lingaasys_org_security_guard()")
