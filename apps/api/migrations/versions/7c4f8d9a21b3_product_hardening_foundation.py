"""product hardening foundation

Revision ID: 7c4f8d9a21b3
Revises: d1192f926481
Create Date: 2026-09-27
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "7c4f8d9a21b3"
down_revision: str | None = "d1192f926481"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "password_change_required", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "password_never_expires", sa.Boolean(), server_default=sa.false(), nullable=False
        ),
    )
    op.add_column(
        "users", sa.Column("password_expires_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "users",
        sa.Column("two_factor_required", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("users", sa.Column("two_factor_method", sa.String(length=30), nullable=True))
    op.add_column("users", sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))
    op.execute(
        """
        UPDATE users
        SET two_factor_required = true, two_factor_method = 'totp'
        WHERE EXISTS (
            SELECT 1 FROM totp_enrollments
            WHERE totp_enrollments.user_id = users.id
              AND totp_enrollments.verified_at IS NOT NULL
              AND totp_enrollments.disabled_at IS NULL
        )
        """
    )
    op.create_table(
        "pending_authentications",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("required_action", sa.String(length=40), nullable=False),
        sa.Column("method", sa.String(length=30), nullable=True),
        sa.Column("otp_hash", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resend_available_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_ip", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pending_authentications_user_id", "pending_authentications", ["user_id"])
    op.create_index(
        "ix_pending_authentications_token_hash",
        "pending_authentications",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_pending_authentications_required_action", "pending_authentications", ["required_action"]
    )
    op.create_index(
        "ix_pending_authentications_expires_at", "pending_authentications", ["expires_at"]
    )
    op.add_column("policies", sa.Column("target", sa.String(length=500), nullable=True))
    op.add_column(
        "policies",
        sa.Column("alert_enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "policies",
        sa.Column("notification_enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column("policies", sa.Column("created_by_user_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_policies_created_by_user", "policies", "users", ["created_by_user_id"], ["id"]
    )
    op.add_column("policy_scopes", sa.Column("department_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_policy_scopes_department", "policy_scopes", "departments", ["department_id"], ["id"]
    )
    op.create_index("ix_policy_scopes_department_id", "policy_scopes", ["department_id"])
    op.add_column(
        "notification_configurations",
        sa.Column("timeout_seconds", sa.Integer(), server_default="10", nullable=False),
    )
    op.add_column(
        "notification_configurations",
        sa.Column("test_recipient", sa.String(length=320), nullable=True),
    )
    op.add_column(
        "notification_configurations",
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "notification_configurations",
        sa.Column("test_status", sa.String(length=30), server_default="not_tested", nullable=False),
    )
    op.create_table(
        "organization_profiles",
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("contact_email", sa.String(length=320), nullable=True),
        sa.Column("timezone", sa.String(length=80), nullable=False),
        sa.Column("logo_content", sa.LargeBinary(), nullable=True),
        sa.Column("logo_content_type", sa.String(length=80), nullable=True),
        sa.Column("logo_filename", sa.String(length=180), nullable=True),
        sa.Column("logo_sha256", sa.String(length=64), nullable=True),
        sa.Column("compact_logo_content", sa.LargeBinary(), nullable=True),
        sa.Column("compact_logo_content_type", sa.String(length=80), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "application_identities",
        sa.Column("canonical_name", sa.String(length=255), nullable=False),
        sa.Column("executable_name", sa.String(length=255), nullable=True),
        sa.Column("publisher", sa.String(length=255), nullable=True),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["category_id"], ["productivity_categories.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("canonical_name"),
    )
    op.create_index(
        "ix_application_identities_canonical_name",
        "application_identities",
        ["canonical_name"],
        unique=True,
    )
    op.create_index(
        "ix_application_identities_executable_name", "application_identities", ["executable_name"]
    )
    op.create_index(
        "ix_application_identities_category_id", "application_identities", ["category_id"]
    )
    op.create_table(
        "domain_identities",
        sa.Column("domain", sa.String(length=255), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["category_id"], ["productivity_categories.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("domain"),
    )
    op.create_index("ix_domain_identities_domain", "domain_identities", ["domain"], unique=True)
    op.create_index("ix_domain_identities_category_id", "domain_identities", ["category_id"])
    op.create_table(
        "usage_observations",
        sa.Column("employee_id", sa.Uuid(), nullable=True),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.Uuid(), nullable=True),
        sa.Column("application_identity_id", sa.Uuid(), nullable=True),
        sa.Column("domain_identity_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False),
        sa.Column("classification", sa.String(length=30), nullable=False),
        sa.Column("rule_source", sa.String(length=40), nullable=False),
        sa.Column("classification_reason", sa.String(length=500), nullable=False),
        sa.Column("classification_version", sa.String(length=40), nullable=False),
        sa.Column("context_metadata", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.id"]),
        sa.ForeignKeyConstraint(["application_identity_id"], ["application_identities.id"]),
        sa.ForeignKeyConstraint(["domain_identity_id"], ["domain_identities.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in (
        "employee_id",
        "device_id",
        "department_id",
        "application_identity_id",
        "domain_identity_id",
        "started_at",
        "classification",
    ):
        op.create_index(f"ix_usage_observations_{column}", "usage_observations", [column])


def downgrade() -> None:
    op.drop_table("usage_observations")
    op.drop_table("domain_identities")
    op.drop_table("application_identities")
    op.drop_table("organization_profiles")
    op.drop_column("notification_configurations", "test_status")
    op.drop_column("notification_configurations", "last_tested_at")
    op.drop_column("notification_configurations", "test_recipient")
    op.drop_column("notification_configurations", "timeout_seconds")
    op.drop_index("ix_policy_scopes_department_id", table_name="policy_scopes")
    op.drop_constraint("fk_policy_scopes_department", "policy_scopes", type_="foreignkey")
    op.drop_column("policy_scopes", "department_id")
    op.drop_constraint("fk_policies_created_by_user", "policies", type_="foreignkey")
    op.drop_column("policies", "created_by_user_id")
    op.drop_column("policies", "notification_enabled")
    op.drop_column("policies", "alert_enabled")
    op.drop_column("policies", "target")
    op.drop_table("pending_authentications")
    op.drop_column("users", "locked_until")
    op.drop_column("users", "two_factor_method")
    op.drop_column("users", "two_factor_required")
    op.drop_column("users", "password_expires_at")
    op.drop_column("users", "password_never_expires")
    op.drop_column("users", "password_change_required")
