"""Disposable PostgreSQL 18 contract for explicit department authorization."""

import subprocess
from pathlib import Path

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.entities import Department, User

ROOT = Path(__file__).resolve().parents[3]
BASE = "e53a7f4b2c19"
HEAD = "9a4e2c7d1b60"


def migrate(conf, action, revision, *, succeeds=True):
    result = subprocess.run(
        [
            str(ROOT / "apps/api/.venv/bin/python"),
            "-B",
            str(ROOT / "scripts/verify_mfa_postgres.py"),
            "migrate",
            str(Path(conf["root"]) / "manifest.json"),
            action,
            revision,
        ],
        capture_output=True,
        check=False,
        timeout=90,
    )
    assert (result.returncode == 0) is succeeds, "Guarded migration outcome differed"


def test_department_access_upgrade_downgrade_reupgrade(pg_conf, pg_engine):
    with pg_engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == BASE

    with Session(pg_engine, expire_on_commit=False) as db:
        actor = User(
            username="synthetic-scope-admin",
            display_name="Synthetic Scope Admin",
            password_hash="synthetic-unusable-hash",
            is_super_admin=True,
        )
        target = User(
            username="synthetic-scope-user",
            display_name="Synthetic Scope User",
            password_hash="synthetic-unusable-hash",
        )
        department = Department(name="Synthetic Scope Department", code="SCOP")
        db.add_all([actor, target, department])
        db.commit()
        actor_id, target_id, department_id = actor.id, target.id, department.id

    with pg_engine.connect() as connection:
        before = {
            table: connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in ("users", "departments", "employees", "devices", "device_assignments")
        }

    migrate(pg_conf, "upgrade", HEAD)
    pg_engine.dispose()
    with pg_engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        after = {
            table: connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in before
        }
        assert after == before
    columns = {item["name"]: item for item in inspect(pg_engine).get_columns("user_department_assignments")}
    assert set(columns) == {"user_id", "department_id", "assigned_at", "assigned_by_user_id"}
    assert columns["assigned_at"]["nullable"] is False
    constraints = inspect(pg_engine).get_foreign_keys("user_department_assignments")
    assert {item["referred_table"] for item in constraints} == {"users", "departments"}
    alert_columns = {item["name"]: item for item in inspect(pg_engine).get_columns("alerts")}
    assert alert_columns["department_id"]["nullable"] is True
    assert any(
        item["name"] == "fk_alerts_department" and item["referred_table"] == "departments"
        for item in inspect(pg_engine).get_foreign_keys("alerts")
    )
    assert any(
        item["name"] == "ix_alerts_department_id"
        for item in inspect(pg_engine).get_indexes("alerts")
    )

    with pg_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO user_department_assignments "
                "(user_id, department_id, assigned_at, assigned_by_user_id) "
                "VALUES (:user_id, :department_id, CURRENT_TIMESTAMP, :actor_id)"
            ),
            {"user_id": target_id, "department_id": department_id, "actor_id": actor_id},
        )
    with pg_engine.connect() as connection:
        with pytest.raises(IntegrityError), connection.begin():
            connection.execute(
                text(
                    "INSERT INTO user_department_assignments "
                    "(user_id, department_id, assigned_at) "
                    "VALUES (:user_id, :department_id, CURRENT_TIMESTAMP)"
                ),
                {"user_id": target_id, "department_id": department_id},
            )
    migrate(pg_conf, "downgrade", BASE, succeeds=False)
    with pg_engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD

    with pg_engine.begin() as connection:
        connection.execute(
            text("DELETE FROM user_department_assignments WHERE user_id=:user_id"),
            {"user_id": target_id},
        )
    migrate(pg_conf, "downgrade", BASE)
    pg_engine.dispose()
    with pg_engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == BASE
    assert "department_id" not in {
        item["name"] for item in inspect(pg_engine).get_columns("alerts")
    }
    migrate(pg_conf, "upgrade", HEAD)
    pg_engine.dispose()
    with pg_engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        assert {
            table: connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in before
        } == before
