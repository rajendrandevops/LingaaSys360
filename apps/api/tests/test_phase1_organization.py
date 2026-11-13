"""Phase 1 organization workflows; all writes use isolated in-memory fixtures."""

import uuid

import pytest
from sqlalchemy import select
from test_department_scope import fixture_department, fixture_device, fixture_employee, fixture_user

from app.models.entities import AuditLog, Employee, Policy, PolicyScope


def test_directory_paging_literal_search_and_counts(authenticated):
    client, _, headers = authenticated
    north = fixture_department(client, headers, "North")
    south = fixture_department(client, headers, "South")
    for index in range(23):
        fixture_employee(client, headers, north["id"], f"N_{index:02}")
    other = fixture_employee(client, headers, south["id"], "S-01")
    assert (
        client.patch(
            f"/api/v1/employees/id/{other['id']}", headers=headers, json={"status": "inactive"}
        ).status_code
        == 200
    )
    path = f"/api/v1/employees/directory?department_id={north['id']}"
    first = client.get(path, headers=headers).json()["data"]
    second = client.get(path + "&page=2", headers=headers).json()["data"]
    assert len(first["items"]) == 20 and len(second["items"]) == 3
    assert first["total"] == first["counts"]["active"] == 23
    assert not {row["id"] for row in first["items"]} & {row["id"] for row in second["items"]}
    assert (
        client.get("/api/v1/employees/directory?q=%25", headers=headers).json()["data"]["total"]
        == 0
    )
    assert (
        client.get(
            "/api/v1/employees/directory?q=N_&status=active&category=Employee", headers=headers
        ).json()["data"]["total"]
        == 23
    )
    assert (
        client.get("/api/v1/employees/directory?status=inactive", headers=headers).json()["data"][
            "total"
        ]
        == 1
    )
    assert client.get(path + "&page=0", headers=headers).status_code == 422
    assert client.get(path + "&page_size=101", headers=headers).status_code == 422
    departments = client.get("/api/v1/departments/directory?page_size=1", headers=headers).json()[
        "data"
    ]
    assert departments["total"] == 2 and len(departments["items"]) == 1
    assert (
        client.get("/api/v1/departments/directory?q=north", headers=headers).json()["data"][
            "items"
        ][0]["employee_count"]
        == 23
    )


def test_department_validation_dependencies_delete_and_audit(authenticated):
    client, sessions, headers = authenticated
    north = fixture_department(client, headers, "North")
    path = f"/api/v1/departments/{north['id']}"
    for payload in ({"name": "  "}, {"name": None}, {"description": None}, {"name": 17}):
        assert client.patch(path, headers=headers, json=payload).status_code == 422
    assert (
        client.post("/api/v1/departments", headers=headers, json={"name": " north "}).status_code
        == 409
    )
    assert (
        client.post("/api/v1/departments", headers=headers, json={"name": " "}).status_code == 422
    )
    employee = fixture_employee(client, headers, north["id"], "EMP-01")
    dependency = client.get(path + "/dependencies", headers=headers).json()["data"]
    assert (
        not dependency["can_delete"]
        and {"name": "employees", "count": 1} in dependency["dependencies"]
    )
    assert client.delete(path, headers=headers).status_code == 409
    assert client.get(f"/api/v1/employees/id/{employee['id']}", headers=headers).status_code == 200
    empty = fixture_department(client, headers, "Empty")
    empty_path = f"/api/v1/departments/{empty['id']}"
    assert client.get(empty_path + "/dependencies", headers=headers).json()["data"]["can_delete"]
    assert client.delete(empty_path, headers=headers).status_code == 204
    assert client.get(empty_path, headers=headers).status_code == 404
    with sessions() as db:
        assert db.scalar(
            select(AuditLog).where(
                AuditLog.action == "department.deleted", AuditLog.target_id == empty["id"]
            )
        )


def test_employee_optional_clear_is_audited_and_omission_preserves(authenticated):
    client, sessions, headers = authenticated
    north = fixture_department(client, headers, "North")
    employee = fixture_employee(client, headers, north["id"], "EMP-01")
    path = f"/api/v1/employees/id/{employee['id']}"
    assert (
        client.patch(
            path, headers=headers, json={"display_name": "Fixture Person", "ec_number": "EC-01"}
        ).status_code
        == 200
    )
    assert (
        client.patch(path, headers=headers, json={"display_name": None}).json()["data"]["ec_number"]
        == "EC-01"
    )
    cleared = client.patch(path, headers=headers, json={"ec_number": None})
    assert cleared.status_code == 200 and cleared.json()["data"]["display_name"] is None
    with sessions() as db:
        assert db.get(Employee, uuid.UUID(employee["id"])).ec_number is None
        assert (
            len(
                list(
                    db.scalars(
                        select(AuditLog).where(
                            AuditLog.action == "employee.updated",
                            AuditLog.target_id == employee["id"],
                        )
                    )
                )
            )
            == 3
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"category": "Not Configured"},
        {"status": "deleted"},
        {"status": None},
        {"employee_code": None},
        {"employee_code": "bad id"},
        {"display_name": "x"},
        {"department_id": None},
    ],
)
def test_employee_invalid_update_is_atomic(authenticated, payload):
    client, _, headers = authenticated
    north = fixture_department(client, headers, "North")
    employee = fixture_employee(client, headers, north["id"], "EMP-01")
    assert (
        client.patch(
            f"/api/v1/employees/id/{employee['id']}", headers=headers, json=payload
        ).status_code
        == 422
    )
    actual = client.get(f"/api/v1/employees/id/{employee['id']}", headers=headers).json()["data"]
    assert actual["employee_code"] == "EMP-01" and actual["status"] == "active"


def test_assigned_employee_requires_unassignment_for_transfer_and_deactivation(authenticated):
    client, _, headers = authenticated
    north = fixture_department(client, headers, "North")
    south = fixture_department(client, headers, "South")
    employee = fixture_employee(client, headers, north["id"], "EMP-01")
    device_id = fixture_device(client, headers, "PHASE1-PC", employee["id"])
    path = f"/api/v1/employees/id/{employee['id']}"
    assert (
        client.patch(path, headers=headers, json={"department_id": south["id"]}).status_code == 409
    )
    assert client.patch(path, headers=headers, json={"status": "inactive"}).status_code == 409
    assert (
        client.get("/api/v1/employees/directory?q=PHASE1-PC", headers=headers).json()["data"][
            "counts"
        ]["assigned_devices"]
        == 1
    )
    assert (
        client.delete(f"/api/v1/devices/{device_id}/assignment", headers=headers).status_code == 204
    )
    assert (
        client.patch(
            path, headers=headers, json={"department_id": south["id"], "status": "inactive"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/devices/{device_id}/assignment",
            headers=headers,
            json={"employee_id": employee["id"]},
        ).status_code
        == 400
    )


def test_department_policy_dependency_preserves_records(authenticated):
    client, sessions, headers = authenticated
    department = fixture_department(client, headers, "Protected")
    with sessions() as db:
        policy = Policy(name="Fixture Policy", policy_type="application", action="alert")
        db.add(policy)
        db.flush()
        scope = PolicyScope(
            policy_id=policy.id, scope_type="department", department_id=uuid.UUID(department["id"])
        )
        db.add(scope)
        db.commit()
        policy_id, scope_id = policy.id, scope.id
    path = f"/api/v1/departments/{department['id']}"
    assert {"name": "policy_scopes", "count": 1} in client.get(
        path + "/dependencies", headers=headers
    ).json()["data"]["dependencies"]
    assert client.delete(path, headers=headers).status_code == 409
    with sessions() as db:
        assert db.get(Policy, policy_id) and db.get(PolicyScope, scope_id)


def test_directory_scope_and_permission_are_enforced(authenticated):
    client, sessions, root = authenticated
    north = fixture_department(client, root, "North")
    south = fixture_department(client, root, "South")
    fixture_employee(client, root, north["id"], "N-01")
    fixture_employee(client, root, south["id"], "S-01")
    assert client.get("/api/v1/admin/roles", headers=root).status_code == 200
    identity, manager = fixture_user(
        client, sessions, username="phase1-manager", role_name="Department Manager"
    )
    assert (
        client.put(
            f"/api/v1/admin/users/{identity}/departments",
            headers=root,
            json={"department_ids": [north["id"]]},
        ).status_code
        == 200
    )
    login = client.post(
        "/api/v1/auth/login", json={"username": "phase1-manager", "password": "Fixture!Password42"}
    )
    manager = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    assert client.get("/api/v1/employees/directory", headers=manager).json()["data"]["total"] == 1
    assert client.get("/api/v1/departments/directory", headers=manager).json()["data"]["total"] == 1
    assert (
        client.get(
            f"/api/v1/employees/directory?department_id={south['id']}", headers=manager
        ).status_code
        == 404
    )
    assert client.get(
        f"/api/v1/departments/{south['id']}/dependencies", headers=manager
    ).status_code in (403, 404)
    assert client.get("/api/v1/departments/directory").status_code == 401
    assert client.get("/api/v1/employees/directory").status_code == 401
