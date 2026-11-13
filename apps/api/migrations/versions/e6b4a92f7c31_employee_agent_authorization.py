"""Bind agent enrollment and uninstall authorization to employee/device identities.

Revision ID: e6b4a92f7c31
Revises: c7f31a9b2e60
"""

import sqlalchemy as sa
from alembic import op

revision = "e6b4a92f7c31"
down_revision = "c7f31a9b2e60"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("agent_enrollments") as batch:
        batch.add_column(sa.Column("employee_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("department_id", sa.Uuid(), nullable=True))
        batch.add_column(
            sa.Column("max_uses", sa.Integer(), server_default="1", nullable=False)
        )
        batch.add_column(
            sa.Column("used_count", sa.Integer(), server_default="0", nullable=False)
        )
        batch.create_foreign_key(
            "fk_agent_enrollments_employee_id_employees", "employees", ["employee_id"], ["id"]
        )
        batch.create_foreign_key(
            "fk_agent_enrollments_department_id_departments", "departments", ["department_id"], ["id"]
        )
        batch.create_check_constraint("ck_agent_enrollment_max_uses", "max_uses >= 1")
        batch.create_check_constraint(
            "ck_agent_enrollment_used_count", "used_count >= 0 AND used_count <= max_uses"
        )
        batch.create_check_constraint(
            "ck_agent_enrollment_employee_scope",
            "(employee_id IS NULL AND department_id IS NULL) OR "
            "(employee_id IS NOT NULL AND department_id IS NOT NULL)",
        )
        batch.create_index("ix_agent_enrollments_employee_id", ["employee_id"])
        batch.create_index("ix_agent_enrollments_department_id", ["department_id"])
    op.create_table(
        "agent_uninstall_authorizations",
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("credential_hash", sa.String(length=64), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash"),
    )
    op.create_index(
        "ix_agent_uninstall_authorizations_code_hash",
        "agent_uninstall_authorizations",
        ["code_hash"],
    )
    op.create_index(
        "ix_agent_uninstall_authorizations_device_id",
        "agent_uninstall_authorizations",
        ["device_id"],
    )
    op.create_index(
        "ix_agent_uninstall_authorizations_expires_at",
        "agent_uninstall_authorizations",
        ["expires_at"],
    )
    op.create_index(
        "uq_agent_uninstall_pending_device",
        "agent_uninstall_authorizations",
        ["device_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL AND used_at IS NULL"),
        sqlite_where=sa.text("revoked_at IS NULL AND used_at IS NULL"),
    )


def downgrade():
    op.drop_index(
        "uq_agent_uninstall_pending_device",
        table_name="agent_uninstall_authorizations",
    )
    op.drop_index(
        "ix_agent_uninstall_authorizations_expires_at",
        table_name="agent_uninstall_authorizations",
    )
    op.drop_index(
        "ix_agent_uninstall_authorizations_device_id",
        table_name="agent_uninstall_authorizations",
    )
    op.drop_index(
        "ix_agent_uninstall_authorizations_code_hash",
        table_name="agent_uninstall_authorizations",
    )
    op.drop_table("agent_uninstall_authorizations")
    with op.batch_alter_table("agent_enrollments") as batch:
        batch.drop_index("ix_agent_enrollments_department_id")
        batch.drop_index("ix_agent_enrollments_employee_id")
        batch.drop_constraint("ck_agent_enrollment_employee_scope", type_="check")
        batch.drop_constraint("ck_agent_enrollment_used_count", type_="check")
        batch.drop_constraint("ck_agent_enrollment_max_uses", type_="check")
        batch.drop_constraint("fk_agent_enrollments_department_id_departments", type_="foreignkey")
        batch.drop_constraint("fk_agent_enrollments_employee_id_employees", type_="foreignkey")
        batch.drop_column("used_count")
        batch.drop_column("max_uses")
        batch.drop_column("department_id")
        batch.drop_column("employee_id")
