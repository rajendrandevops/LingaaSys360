"""Disposable PostgreSQL rehearsal for the employee identification migration."""

import json
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

import anyio
import httpx
import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domains.auth.dependencies import get_current_user
from app.main import create_app
from app.models.entities import Department, Device, User

ROOT = Path(__file__).resolve().parents[3]
BASE_REVISION = "c82b4e916fa0"
HEAD_REVISION = "e53a7f4b2c19"


def guarded_migration(conf, action, revision, *, expected_success=True):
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
    assert (result.returncode == 0) is expected_success, "Guarded migration result differed"


def snapshot(connection):
    return {
        table: {
            tuple(row)
            for row in connection.execute(text(f"SELECT {columns} FROM {table} ORDER BY id"))
        }
        for table, columns in (
            ("departments", "id"),
            ("employees", "id, department_id, employee_code, display_name"),
            ("devices", "id, device_uid, hostname"),
            ("device_assignments", "id, employee_id, device_id, department_id"),
        )
    }


def test_employee_identification_upgrade_and_refusal(pg_conf, pg_engine):
    with pg_engine.connect() as connection:
        assert (
            connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            == BASE_REVISION
        )
    start = datetime.now(UTC)
    with Session(pg_engine, expire_on_commit=False) as db:
        admin = User(
            username="synthetic-migration-admin",
            display_name="Synthetic Administrator",
            password_hash="synthetic-unusable-hash",
            is_super_admin=True,
        )
        departments = [
            Department(name="Synthetic Engineering", code="SENG"),
            Department(name="Synthetic Support", code="SSUP"),
        ]
        devices = [
            Device(device_uid="synthetic-device-one", hostname="SYNTH-ONE"),
            Device(device_uid="synthetic-device-two", hostname="SYNTH-TWO"),
        ]
        db.add_all([admin, *departments, *devices])
        db.commit()
        admin_id = admin.id
        department_ids = [item.id for item in departments]
        device_ids = [item.id for item in devices]

    employee_ids = [uuid.uuid4(), uuid.uuid4()]
    assignment_id = uuid.uuid4()
    now = datetime.now(UTC)
    with pg_engine.begin() as connection:
        for index, employee_id in enumerate(employee_ids):
            connection.execute(
                text(
                    "INSERT INTO employees (id, employee_code, display_name, department_id, "
                    "status, created_at, updated_at) VALUES "
                    "(:id, :code, :name, :department_id, 'active', :now, :now)"
                ),
                {
                    "id": employee_id,
                    "code": f"SYN-{index + 1:03}",
                    "name": f"Synthetic Employee {index + 1}",
                    "department_id": department_ids[index],
                    "now": now,
                },
            )
        connection.execute(
            text(
                "INSERT INTO device_assignments "
                "(id, device_id, employee_id, department_id, assigned_by_user_id, assigned_at) "
                "VALUES (:id, :device, :employee, :department, :admin, :now)"
            ),
            {
                "id": assignment_id,
                "device": device_ids[0],
                "employee": employee_ids[0],
                "department": department_ids[0],
                "admin": admin_id,
                "now": now,
            },
        )
    with pg_engine.connect() as connection:
        before = snapshot(connection)
    assert {name: len(rows) for name, rows in before.items()} == {
        "departments": 2,
        "employees": 2,
        "devices": 2,
        "device_assignments": 1,
    }

    guarded_migration(pg_conf, "upgrade", HEAD_REVISION)
    pg_engine.dispose()
    with pg_engine.connect() as connection:
        assert (
            connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            == HEAD_REVISION
        )
        assert snapshot(connection) == before
        assert (
            connection.execute(
                text(
                    "SELECT count(*) FROM employees WHERE category='Employee' AND ec_number IS NULL"
                )
            ).scalar_one()
            == 2
        )
        assert (
            connection.execute(
                text(
                    "SELECT count(*) FROM device_assignments WHERE id=:id AND employee_id=:employee "
                    "AND device_id=:device AND department_id=:department"
                ),
                {
                    "id": assignment_id,
                    "employee": employee_ids[0],
                    "device": device_ids[0],
                    "department": department_ids[0],
                },
            ).scalar_one()
            == 1
        )
    columns = {column["name"]: column for column in inspect(pg_engine).get_columns("employees")}
    assert columns["display_name"]["nullable"] is True
    assert columns["ec_number"]["nullable"] is True
    assert columns["category"]["nullable"] is False
    assert "Employee" in columns["category"]["default"]
    indexes = {index["name"]: index for index in inspect(pg_engine).get_indexes("employees")}
    assert indexes["ix_employees_ec_number"]["unique"] is True

    with pg_engine.begin() as connection:
        connection.execute(
            text("UPDATE employees SET ec_number='EC-SYN-001', category='L2' WHERE id=:id"),
            {"id": employee_ids[0]},
        )
        connection.execute(
            text("UPDATE employees SET display_name=NULL WHERE id=:id"),
            {"id": employee_ids[1]},
        )
    with pg_engine.connect() as connection:
        with pytest.raises(IntegrityError), connection.begin():
            connection.execute(
                text("UPDATE employees SET ec_number='EC-SYN-001' WHERE id=:id"),
                {"id": employee_ids[1]},
            )

    application = create_app()

    def synthetic_admin():
        with Session(pg_engine) as db:
            return db.get(User, admin_id)

    application.dependency_overrides[get_current_user] = synthetic_admin

    async def api_checks():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="http://testserver"
        ) as client:
            results = {}
            for path in (
                "/api/v1/employees",
                "/api/v1/devices",
                "/api/v1/departments",
                f"/api/v1/employees/id/{employee_ids[1]}",
                "/api/v1/search?q=EC-SYN-001",
            ):
                response = await client.get(path)
                assert response.status_code == 200, f"GET {path} returned {response.status_code}"
                results[path.split("?", 1)[0]] = response.status_code
            employees = (await client.get("/api/v1/employees")).json()["data"]
            assert len(employees) == 2
            assert (
                next(item for item in employees if item["id"] == str(employee_ids[1]))[
                    "display_name"
                ]
                is None
            )
            devices_response = (await client.get("/api/v1/devices")).json()["data"]
            assert len(devices_response) == 2
            assert any(item["employee_id"] == str(employee_ids[0]) for item in devices_response)
            categories = await client.put(
                "/api/v1/employee-categories",
                json={"values": ["Employee", "L2", "Contractor"]},
            )
            assert categories.status_code == 200
            created = await client.post(
                "/api/v1/employees",
                json={
                    "employee_code": "SYN-003",
                    "ec_number": "EC-SYN-003",
                    "category": "Contractor",
                    "department_id": str(department_ids[1]),
                },
            )
            assert created.status_code == 201
            assert created.json()["data"]["display_name"] is None
            duplicate = await client.post(
                "/api/v1/employees",
                json={
                    "employee_code": "SYN-004",
                    "ec_number": "EC-SYN-003",
                    "department_id": str(department_ids[1]),
                },
            )
            assert duplicate.status_code == 409
            assigned = await client.post(
                f"/api/v1/devices/{device_ids[1]}/assignment",
                json={"employee_id": created.json()["data"]["id"]},
            )
            assert assigned.status_code == 201
            assert assigned.json()["data"]["employee_code"] == "SYN-003"
            results.update(
                category_update=200,
                nameless_employee_create=201,
                duplicate_ec=409,
                device_assignment=201,
            )
            return results

    api_results = anyio.run(api_checks)
    guarded_migration(pg_conf, "downgrade", BASE_REVISION, expected_success=False)
    pg_engine.dispose()
    with pg_engine.connect() as connection:
        assert (
            connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            == HEAD_REVISION
        )
        assert (
            connection.execute(
                text(
                    "SELECT count(*) FROM employees WHERE display_name IS NULL OR ec_number IS NOT NULL "
                    "OR category <> 'Employee'"
                )
            ).scalar_one()
            >= 1
        )
    report = {
        "baseline_counts": {name: len(rows) for name, rows in before.items()},
        "baseline_ids_and_relationships_preserved": True,
        "schema": {
            "nullable_display_name": True,
            "nullable_ec_number": True,
            "category_nonnull_default_employee": True,
            "unique_ec_index": True,
        },
        "api_statuses": api_results,
        "downgrade_refused_with_new_data": True,
        "revision_after_refusal": HEAD_REVISION,
        "elapsed_seconds": round((datetime.now(UTC) - start).total_seconds(), 3),
    }
    (Path(pg_conf["results"]) / "employee-migration.json").write_text(json.dumps(report, indent=2))
