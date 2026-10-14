"""Independent employee creation uses only the isolated in-memory test database."""

import uuid

from sqlalchemy import select

from app.core.security import hash_password
from app.models.entities import Department, Employee, Permission, Role, User


def test_employee_department_assignment_survives_new_session(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        department = Department(name="Tech Infra", manager_name="Santhosh")
        db.add(department)
        db.commit()
        department_id = str(department.id)

    before = client.get("/api/v1/departments", headers=headers)
    assert before.status_code == 200
    assert (
        next(item for item in before.json()["data"] if item["id"] == department_id)[
            "employee_count"
        ]
        == 0
    )

    response = client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "employee_code": "TEST-001",
            "display_name": "Test Employee 01",
            "department_id": department_id,
        },
    )
    assert response.status_code == 201
    employee = response.json()["data"]
    assert employee["department_id"] == department_id
    assert employee["department_name"] == "Tech Infra"
    assert employee["status"] == "active"
    assert employee["device_ids"] == []

    # These separate requests and session prove that neither directory nor
    # profile relies on a browser cache or a device assignment.
    listed = client.get("/api/v1/employees", headers=headers)
    assert listed.status_code == 200
    assert any(
        item["id"] == employee["id"]
        and item["employee_code"] == "TEST-001"
        and item["display_name"] == "Test Employee 01"
        for item in listed.json()["data"]
    )
    profile = client.get(f"/api/v1/employees/id/{employee['id']}", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["data"]["department_name"] == "Tech Infra"
    assert profile.json()["data"]["employee_code"] == "TEST-001"
    assert profile.json()["data"]["devices"] == []
    directory = client.get("/api/v1/departments", headers=headers)
    assert directory.status_code == 200
    assert directory.json()["data"][0]["employee_count"] == 1
    with session_factory() as db:
        saved = db.scalar(select(Employee).where(Employee.id == uuid.UUID(employee["id"])))
        assert saved is not None
        assert str(saved.department_id) == department_id


def test_employee_create_rejects_invalid_department_and_duplicate(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        department = Department(name="Active Team")
        inactive = Department(name="Inactive Team", status="inactive")
        db.add_all([department, inactive])
        db.commit()
    payload = {
        "employee_code": "EMP-002",
        "display_name": "Second Fixture",
        "department_id": str(department.id),
    }
    assert client.post("/api/v1/employees", headers=headers, json=payload).status_code == 201
    assert client.post("/api/v1/employees", headers=headers, json=payload).status_code == 409
    assert (
        client.post(
            "/api/v1/employees",
            headers=headers,
            json={**payload, "department_id": str(inactive.id)},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/employees",
            headers=headers,
            json={**payload, "department_id": str(uuid.uuid4())},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/employees", headers=headers, json={**payload, "employee_code": "bad code"}
        ).status_code
        == 422
    )
    with session_factory() as db:
        assert len(db.scalars(select(Employee)).all()) == 1


def test_employee_create_requires_permission(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        department = Department(name="Team")
        permission = db.scalar(select(Permission).where(Permission.key == "employees:view"))
        role = Role(name="Employee Viewer", permissions=[permission])
        user = User(
            username="employee-viewer",
            display_name="Employee Viewer",
            password_hash=hash_password("FixtureOnly!Passphrase42"),
            roles=[role],
        )
        db.add_all([department, user])
        db.commit()
    payload = {
        "employee_code": "EMP-003",
        "display_name": "Third Fixture",
        "department_id": str(department.id),
    }
    assert client.post("/api/v1/employees", json=payload).status_code == 401
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "employee-viewer", "password": "FixtureOnly!Passphrase42"},
    )
    assert login.status_code == 200
    viewer_headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
    assert client.post("/api/v1/employees", headers=viewer_headers, json=payload).status_code == 403
    assert (
        client.put(
            "/api/v1/employee-categories",
            headers=viewer_headers,
            json={"values": ["Employee", "L1"]},
        ).status_code
        == 403
    )
    assert client.post("/api/v1/employees", headers=headers, json=payload).status_code == 201
