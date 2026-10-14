"""Add explicit user-to-department authorization assignments.

No existing account receives implicit access. Non-root users must be assigned
departments after review; Super Admin retains its existing platform scope.
"""

import sqlalchemy as sa
from alembic import op

revision = "9a4e2c7d1b60"
down_revision = "e53a7f4b2c19"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_department_assignments",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "department_id",
            sa.Uuid(),
            sa.ForeignKey("departments.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "assigned_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_user_department_assignments_department",
        "user_department_assignments",
        ["department_id"],
    )
    op.add_column("alerts", sa.Column("department_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_alerts_department", "alerts", "departments", ["department_id"], ["id"]
    )
    op.create_index("ix_alerts_department_id", "alerts", ["department_id"])


def downgrade() -> None:
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT COUNT(*) FROM user_department_assignments")).scalar_one():
        raise RuntimeError("Cannot downgrade while department access assignments exist")
    if connection.execute(sa.text("SELECT COUNT(*) FROM alerts WHERE department_id IS NOT NULL")).scalar_one():
        raise RuntimeError("Cannot downgrade while department-scoped alerts exist")
    op.drop_index("ix_alerts_department_id", table_name="alerts")
    op.drop_constraint("fk_alerts_department", "alerts", type_="foreignkey")
    op.drop_column("alerts", "department_id")
    op.drop_index("ix_user_department_assignments_department", table_name="user_department_assignments")
    op.drop_table("user_department_assignments")
