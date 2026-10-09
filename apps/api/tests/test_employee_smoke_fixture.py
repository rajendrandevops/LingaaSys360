import uuid

import pytest
from sqlalchemy import func, select

from app.cli.create_employee_smoke_fixture import (
    SMOKE_DEPARTMENT_NAME,
    SMOKE_DEVICE_UID,
    SMOKE_EMPLOYEE_CODE,
    SMOKE_EMPLOYEE_NAME,
    SmokeFixtureError,
    create_employee_smoke_fixture,
    ensure_local_environment,
    telemetry_row_count,
)
from app.models.entities import Department, Device, DeviceAssignment, Employee


def count_rows(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_employee_smoke_fixture_creates_local_records(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        result = create_employee_smoke_fixture(db, environment="test")
        db.commit()
        employee_id = result.employee_id

    with session_factory() as db:
        department = db.scalar(
            select(Department).where(Department.name == SMOKE_DEPARTMENT_NAME)
        )
        employee = db.scalar(
            select(Employee).where(Employee.employee_code == SMOKE_EMPLOYEE_CODE)
        )
        device = db.scalar(select(Device).where(Device.device_uid == SMOKE_DEVICE_UID))
        assignment = db.scalar(
            select(DeviceAssignment).where(
                DeviceAssignment.employee_id == employee.id,
                DeviceAssignment.device_id == device.id,
                DeviceAssignment.unassigned_at.is_(None),
            )
        )

        assert department is not None
        assert employee is not None
        assert device is not None
        assert assignment is not None
        assert department.name == "Tech Infra"
        assert employee.display_name == SMOKE_EMPLOYEE_NAME
        assert employee.status == "active"
        assert employee.department_id == department.id
        assert device.hostname == "test-device-001"
        assert device.enrollment_status == "assigned"
        assert telemetry_row_count(db) == 0

    response = client.get(f"/api/v1/employees/id/{employee_id}", headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["employee_code"] == SMOKE_EMPLOYEE_CODE
    assert data["display_name"] == SMOKE_EMPLOYEE_NAME
    assert data["department_name"] == SMOKE_DEPARTMENT_NAME
    assert data["status"] == "active"
    assert data["assignment"]["device_hostname"] == "test-device-001"
    assert [item["device_uid"] for item in data["devices"]] == [SMOKE_DEVICE_UID]


def test_employee_smoke_fixture_is_idempotent(authenticated):
    _, session_factory, _ = authenticated
    with session_factory() as db:
        first = create_employee_smoke_fixture(db, environment="test")
        db.commit()
        second = create_employee_smoke_fixture(db, environment="test")
        db.commit()

        assert first.department_id == second.department_id
        assert first.employee_id == second.employee_id
        assert first.device_id == second.device_id
        assert first.assignment_id == second.assignment_id
        assert not second.created_department
        assert not second.created_employee
        assert not second.created_device
        assert not second.created_assignment
        assert count_rows(db, Department) == 1
        assert count_rows(db, Employee) == 1
        assert count_rows(db, Device) == 1
        assert count_rows(db, DeviceAssignment) == 1
        assert telemetry_row_count(db) == 0


def test_employee_smoke_fixture_employee_is_assigned_only_to_test_device(authenticated):
    _, session_factory, _ = authenticated
    with session_factory() as db:
        result = create_employee_smoke_fixture(db, environment="test")
        db.commit()

        employee = db.get(Employee, uuid.UUID(result.employee_id))
        assignments = list(
            db.scalars(
                select(DeviceAssignment).where(
                    DeviceAssignment.employee_id == employee.id,
                    DeviceAssignment.unassigned_at.is_(None),
                )
            ).all()
        )

        assert len(assignments) == 1
        assert assignments[0].device.device_uid == SMOKE_DEVICE_UID


def test_employee_smoke_fixture_refuses_production_environment():
    with pytest.raises(SmokeFixtureError):
        ensure_local_environment("production")
    with pytest.raises(SmokeFixtureError):
        ensure_local_environment("prod")


def test_employee_smoke_fixture_unknown_employee_api_still_returns_404(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        create_employee_smoke_fixture(db, environment="test")
        db.commit()

    response = client.get(f"/api/v1/employees/id/{uuid.uuid4()}", headers=headers)
    assert response.status_code == 404
