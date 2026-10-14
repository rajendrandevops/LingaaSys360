"""Add optional employee name, EC number and organizational category.

No employee identities or existing names are modified. Categories do not grant permissions.
"""

import sqlalchemy as sa
from alembic import op

revision = "e53a7f4b2c19"
down_revision = "c82b4e916fa0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("employees", "display_name", existing_type=sa.String(160), nullable=True)
    op.add_column("employees", sa.Column("ec_number", sa.String(80), nullable=True))
    op.create_index("ix_employees_ec_number", "employees", ["ec_number"], unique=True)
    op.add_column(
        "employees",
        sa.Column("category", sa.String(80), nullable=False, server_default="Employee"),
    )


def downgrade() -> None:
    # A downgrade cannot represent nameless employees. Refuse until operators
    # have explicitly supplied names for all such records.
    connection = op.get_bind()
    incompatible = connection.execute(
        sa.text(
            "SELECT COUNT(*) FROM employees WHERE display_name IS NULL OR ec_number IS NOT NULL OR category <> 'Employee'"
        )
    ).scalar_one()
    if incompatible:
        raise RuntimeError("Cannot downgrade while new employee identification data exists")
    op.drop_column("employees", "category")
    op.drop_index("ix_employees_ec_number", table_name="employees")
    op.drop_column("employees", "ec_number")
    op.alter_column("employees", "display_name", existing_type=sa.String(160), nullable=False)
