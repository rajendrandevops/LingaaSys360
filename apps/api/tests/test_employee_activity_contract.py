"""Employee activity contract uses only isolated in-memory SQLite fixtures."""

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.security import hash_password
from app.domains.monitoring.schemas import ActivityIntervalRead
from app.models.entities import Department, Employee, Permission, Role, User


def test_activity_schema_requires_aware_ordered_timestamps():
    valid = {
        "id": "fixture",
        "state": "ACTIVE",
        "started_at": datetime(2026, 1, 15, 9, tzinfo=UTC),
        "ended_at": datetime(2026, 1, 15, 10, tzinfo=UTC),
    }
    assert ActivityIntervalRead(**valid).state == "ACTIVE"
    with pytest.raises(ValidationError):
        ActivityIntervalRead(**{**valid, "started_at": datetime(2026, 1, 15, 9)})
    with pytest.raises(ValidationError):
        ActivityIntervalRead(**{**valid, "ended_at": valid["started_at"]})


def test_employee_activity_is_empty_and_bound_to_employee_and_day(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        department = Department(name="Tech Infra", manager_name="Santhosh")
        db.add(department)
        db.flush()
        first = Employee(
            employee_code="TEST-001", display_name="Test Employee 01", department_id=department.id
        )
        second = Employee(
            employee_code="TEST-002", display_name="Other Fixture", department_id=department.id
        )
        db.add_all([first, second])
        db.commit()
        first_id, second_id = str(first.id), str(second.id)

    for employee_id in (first_id, second_id):
        response = client.get(
            f"/api/v1/monitoring/employees/{employee_id}/activity?date=2026-01-15",
            headers=headers,
        )
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["employee_id"] == employee_id
        assert data["date"] == "2026-01-15"
        assert data["time_zone"] == "UTC"
        assert data["collection_status"] == "not_implemented"
        assert data["intervals"] == []
        assert data["system_boot_at"] is None
        assert data["session_login_at"] is None
        assert data["first_activity_at"] is None
        assert data["last_activity_at"] is None
        other_id = second_id if employee_id == first_id else first_id
        assert other_id not in response.text
    with session_factory() as db:
        assert db.scalar(select(Employee).where(Employee.employee_code == "TEST-001")) is not None
        assert len(db.scalars(select(Employee)).all()) == 2


def test_employee_activity_requires_auth_permission_and_real_employee(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        department = Department(name="Permission Fixture")
        db.add(department)
        db.flush()
        employee = Employee(
            employee_code="PERM-001", display_name="Permission Fixture", department_id=department.id
        )
        permission = db.scalar(select(Permission).where(Permission.key == "employees:view"))
        viewer = User(
            username="profile-viewer",
            display_name="Profile Viewer",
            password_hash=hash_password("FixtureOnly!Passphrase42"),
            roles=[Role(name="Profile Viewer Role", permissions=[permission])],
        )
        db.add_all([employee, viewer])
        db.commit()
        employee_id = str(employee.id)
    path = f"/api/v1/monitoring/employees/{employee_id}/activity?date=2026-01-15"
    assert client.get(path).status_code == 401
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "profile-viewer", "password": "FixtureOnly!Passphrase42"},
    )
    viewer_headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
    assert client.get(path, headers=viewer_headers).status_code == 403
    assert client.get(path, headers=headers).status_code == 200
    assert (
        client.get(
            f"/api/v1/monitoring/employees/{uuid.uuid4()}/activity?date=2026-01-15",
            headers=headers,
        ).status_code
        == 404
    )
