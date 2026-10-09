"""Employee 360 workspace — stable identity and data isolation.

Employee Detail is keyed by the database primary key so identity never depends
on a mutable employee code or a display name. Responses must carry only the
requested employee's own assignments; another employee's devices must never
leak into a neighbour's workspace.

No monitoring telemetry is created here. These tests exercise employee,
department, and device-assignment relationships only.
"""

import uuid

from sqlalchemy import select

from app.core.security import hash_password
from app.domains.auth.service import BASE_PERMISSIONS
from app.models.entities import (
    Department,
    Device,
    DeviceAssignment,
    Employee,
    Permission,
    Role,
    User,
)

PASSWORD = "Local!EmployeeDetailPassphrase91"


def build_user(db, *, username, keys):
    permissions = {item.key: item for item in db.scalars(select(Permission)).all()}
    for key in keys:
        if key not in permissions:
            permissions[key] = Permission(key=key, description=BASE_PERMISSIONS[key])
            db.add(permissions[key])
    role = Role(name=f"{username} role", permissions=[permissions[key] for key in keys])
    user = User(
        username=username,
        display_name=username.title(),
        email=f"{username}@example.com",
        password_hash=hash_password(PASSWORD),
        roles=[role],
    )
    db.add(user)
    db.commit()
    return user


def build_employee(db, *, code, name, department):
    employee = Employee(
        employee_code=code,
        display_name=name,
        department_id=department.id,
        status="active",
    )
    db.add(employee)
    db.commit()
    return employee


def build_device(db, *, uid, hostname, employee, department):
    device = Device(
        device_uid=uid,
        hostname=hostname,
        enrollment_status="assigned",
        connection_status="offline",
    )
    db.add(device)
    db.flush()
    assignment = DeviceAssignment(
        device_id=device.id,
        employee_id=employee.id,
        department_id=department.id,
        assigned_by_user_id=employee.id,
    )
    db.add(assignment)
    db.commit()
    return device


def login_headers(client, username):
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": PASSWORD},
    )
    token = response.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def two_departments(db):
    alpha = Department(name="Tech Infra", code="TI")
    beta = Department(name="Operations", code="OPS")
    db.add_all([alpha, beta])
    db.commit()
    return alpha, beta


def test_employee_detail_by_stable_id_is_scoped(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        alpha, beta = two_departments(db)
        employee_a = build_employee(
            db, code="EMP-A360", name="Alpha Employee", department=alpha
        )
        employee_b = build_employee(
            db, code="EMP-B360", name="Bravo Employee", department=beta
        )
        device_a = build_device(
            db,
            uid="endpoint-alpha-360",
            hostname="ALPHA-LT-360",
            employee=employee_a,
            department=alpha,
        )
        build_device(
            db,
            uid="endpoint-bravo-360",
            hostname="BRAVO-LT-360",
            employee=employee_b,
            department=beta,
        )

    response = client.get(f"/api/v1/employees/id/{employee_a.id}", headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]

    assert data["id"] == str(employee_a.id)
    assert data["employee_code"] == "EMP-A360"
    assert data["display_name"] == "Alpha Employee"
    assert data["department_id"] == str(alpha.id)
    assert data["department_name"] == "Tech Infra"
    assert data["status"] == "active"
    assert data["assignment"]["device_id"] == str(device_a.id)
    assert data["assignment"]["device_hostname"] == "ALPHA-LT-360"
    assert len(data["devices"]) == 1
    assert data["devices"][0]["hostname"] == "ALPHA-LT-360"

    serialized = str(data)
    assert "BRAVO-LT-360" not in serialized
    assert "EMP-B360" not in serialized
    assert str(employee_b.id) not in serialized

    neighbour = client.get(f"/api/v1/employees/id/{employee_b.id}", headers=headers)
    assert neighbour.status_code == 200
    neighbour_data = neighbour.json()["data"]
    assert neighbour_data["id"] == str(employee_b.id)
    assert neighbour_data["employee_code"] == "EMP-B360"
    assert neighbour_data["department_name"] == "Operations"
    assert "ALPHA-LT-360" not in str(neighbour_data)


def test_employee_detail_unknown_id_returns_404(authenticated):
    client, _, headers = authenticated
    response = client.get(f"/api/v1/employees/id/{uuid.uuid4()}", headers=headers)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "employee_not_found"


def test_employee_detail_requires_employees_view(api):
    client, session_factory = api
    with session_factory() as db:
        permissions = {
            key: Permission(key=key, description=description)
            for key, description in BASE_PERMISSIONS.items()
            if key.startswith("departments:")
        }
        role = Role(name="Departments only", permissions=list(permissions.values()))
        user = User(
            username="no-employees-view",
            display_name="No Employees View",
            email="no-employees-view@example.com",
            password_hash=hash_password(PASSWORD),
            roles=[role],
        )
        db.add(user)
        db.commit()
        department = Department(name="Tech Infra", code="TI")
        db.add(department)
        db.commit()
        employee = Employee(
            employee_code="EMP-V360",
            display_name="Victor Employee",
            department_id=department.id,
            status="active",
        )
        db.add(employee)
        db.commit()
        employee_id = employee.id

    headers = login_headers(client, "no-employees-view")
    assert (
        client.get(f"/api/v1/employees/id/{employee_id}", headers=headers).status_code
        == 403
    )


def test_employee_detail_without_an_assignment(api, authenticated):
    """The workspace resolves even when no device is assigned yet."""
    client, session_factory, headers = authenticated
    with session_factory() as db:
        alpha = Department(name="Tech Infra", code="TI")
        db.add(alpha)
        db.commit()
        employee = build_employee(
            db, code="EMP-FREE", name="Unassigned Employee", department=alpha
        )
        employee_id = employee.id

    response = client.get(f"/api/v1/employees/id/{employee_id}", headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["assignment"] is None
    assert data["devices"] == []
    assert data["department_name"] == "Tech Infra"


def test_employee_devices_endpoint_is_employee_scoped(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        alpha, beta = two_departments(db)
        employee_a = build_employee(
            db, code="EMP-DEV-A", name="Device Alpha", department=alpha
        )
        employee_b = build_employee(
            db, code="EMP-DEV-B", name="Device Bravo", department=beta
        )
        build_device(
            db,
            uid="dev-alpha-360",
            hostname="DEV-ALPHA-360",
            employee=employee_a,
            department=alpha,
        )
        build_device(
            db,
            uid="dev-bravo-360",
            hostname="DEV-BRAVO-360",
            employee=employee_b,
            department=beta,
        )
        employee_a_id = employee_a.id
        employee_b_id = employee_b.id

    response = client.get(
        f"/api/v1/employees/id/{employee_a_id}/devices", headers=headers
    )
    assert response.status_code == 200
    records = response.json()["data"]
    assert [item["hostname"] for item in records] == ["DEV-ALPHA-360"]

    neighbour = client.get(
        f"/api/v1/employees/id/{employee_b_id}/devices", headers=headers
    )
    assert [item["hostname"] for item in neighbour.json()["data"]] == ["DEV-BRAVO-360"]


def test_employee_detail_code_route_still_works(authenticated):
    """The existing employee_code route must not be broken by the new route."""
    client, session_factory, headers = authenticated
    with session_factory() as db:
        alpha = Department(name="Tech Infra", code="TI")
        db.add(alpha)
        db.commit()
        employee = build_employee(
            db, code="EMP-CODE", name="Code Employee", department=alpha
        )
        build_device(
            db,
            uid="code-endpoint-360",
            hostname="CODE-LT-360",
            employee=employee,
            department=alpha,
        )

    response = client.get("/api/v1/employees/EMP-CODE", headers=headers)
    assert response.status_code == 200
    assert response.json()["data"]["employee_code"] == "EMP-CODE"


def test_department_relationship_resolves_from_employee_detail(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        alpha, _ = two_departments(db)
        first = build_employee(
            db, code="EMP-REL-1", name="Related One", department=alpha
        )
        second = build_employee(
            db, code="EMP-REL-2", name="Related Two", department=alpha
        )

    first_data = client.get(
        f"/api/v1/employees/id/{first.id}", headers=headers
    ).json()["data"]
    second_data = client.get(
        f"/api/v1/employees/id/{second.id}", headers=headers
    ).json()["data"]

    assert first_data["department_id"] == second_data["department_id"]
    assert first_data["department_name"] == "Tech Infra"
    assert second_data["department_name"] == "Tech Infra"
    assert first_data["id"] != second_data["id"]
