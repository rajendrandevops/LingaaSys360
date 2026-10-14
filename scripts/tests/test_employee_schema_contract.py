"""Offline contract checks for the pending employee identification migration.

These tests render PostgreSQL DDL without opening a database connection.
"""

import importlib.util
import io
import sys
import unittest
from pathlib import Path

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parents[2]
API = ROOT / "apps/api"
MIGRATION = API / "migrations/versions/e53a7f4b2c19_employee_identification.py"


class EmployeeSchemaContractTests(unittest.TestCase):
    def test_employee_migration_precedes_approved_department_head(self):
        scripts = ScriptDirectory.from_config(Config(str(API / "alembic.ini")))
        self.assertEqual(scripts.get_heads(), ["9a4e2c7d1b60"])
        revision = scripts.get_revision("e53a7f4b2c19")
        self.assertEqual(revision.down_revision, "c82b4e916fa0")
        self.assertIsNone(revision.dependencies)
        department_revision = scripts.get_revision("9a4e2c7d1b60")
        self.assertEqual(department_revision.down_revision, "e53a7f4b2c19")

    def test_upgrade_postgresql_ddl_matches_employee_model(self):
        spec = importlib.util.spec_from_file_location(
            "employee_identification", MIGRATION
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        output = io.StringIO()
        context = MigrationContext.configure(
            dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
        )
        module.op = Operations(context)
        module.upgrade()
        statements = output.getvalue()
        self.assertIn(
            "ALTER TABLE employees ALTER COLUMN display_name DROP NOT NULL", statements
        )
        self.assertIn(
            "ALTER TABLE employees ADD COLUMN ec_number VARCHAR(80)", statements
        )
        self.assertIn(
            "CREATE UNIQUE INDEX ix_employees_ec_number ON employees (ec_number)",
            statements,
        )
        self.assertIn(
            "ALTER TABLE employees ADD COLUMN category VARCHAR(80) DEFAULT 'Employee' NOT NULL",
            statements,
        )
        self.assertNotIn("DROP TABLE", statements)

        sys.path.insert(0, str(API))
        from app.models.entities import Employee

        columns = Employee.__table__.columns
        self.assertTrue(columns.display_name.nullable)
        self.assertTrue(columns.ec_number.nullable)
        self.assertFalse(columns.category.nullable)
        self.assertEqual(str(columns.category.server_default.arg), "Employee")
        self.assertEqual(columns.id.type.compile(dialect=postgresql.dialect()), "UUID")


if __name__ == "__main__":
    unittest.main()
