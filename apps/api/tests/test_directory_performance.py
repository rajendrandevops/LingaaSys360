"""Scoped paginated reads and assignment refresh against synthetic memory data."""

from uuid import UUID

import pytest
from sqlalchemy import select
from test_agent_protocol import create_role_user, login_headers
from test_department_scope import (
    fixture_department,
    fixture_device,
    fixture_employee,
    fixture_login,
    fixture_user,
)

from app.models.entities import AuditLog, Employee

PATH = "/api/v1/employees/directory"


def populated(authenticated, count=65):
    client, sessions, root = authenticated
    department = fixture_department(client, root, "Synthetic North")
    with sessions() as db:
        rows = [
            Employee(
                employee_code=f"SYN-{i:04}",
                display_name=f"Member {i}",
                ec_number=f"EC-{i:04}",
                department_id=UUID(department["id"]),
                category="Employee",
                status="active",
            )
            for i in range(count)
        ]
        db.add_all(rows)
        db.commit()
        ids = [str(row.id) for row in rows]
    return department, ids


def test_paged_department_employees_counts_and_device_summaries(authenticated):
    client, _, root = authenticated
    department, ids = populated(authenticated)
    device = fixture_device(client, root, "SYNTHETIC-NORTH", ids[0])
    options = {"department_id": department["id"], "page_size": 12, "include_devices": True}
    first = client.get(PATH, headers=root, params=options).json()["data"]
    second = client.get(PATH, headers=root, params={**options, "page": 2}).json()["data"]
    assert first["total"] == second["total"] == first["counts"]["total"] == 65
    assert len(first["items"]) == len(second["items"]) == 12
    assert not ({item["id"] for item in first["items"]} & {item["id"] for item in second["items"]})
    assert first["items"][0]["id"] == ids[0]
    assert first["items"][0]["device_summary"]["id"] == device
    assert first["items"][0]["device_summary"]["hostname"] == "SYNTHETIC-NORTH"
    assert first["counts"]["assigned_devices"] == 1
    assigned = client.get(PATH, headers=root, params={**options, "assignment": "assigned"}).json()[
        "data"
    ]
    unassigned = client.get(
        PATH, headers=root, params={**options, "assignment": "unassigned"}
    ).json()["data"]
    assert assigned["total"] == 1 and assigned["items"][0]["id"] == ids[0]
    assert unassigned["total"] == 64 and all(item["id"] != ids[0] for item in unassigned["items"])
    plain = client.get(PATH, headers=root, params={"department_id": department["id"]}).json()[
        "data"
    ]
    assert all("device_summary" not in item for item in plain["items"])


@pytest.mark.parametrize("query", ["EC-0031", "Member 31", "SYN-0031"])
def test_employee_lookup_combines_scope_search_category_and_assignment(authenticated, query):
    client, _, root = authenticated
    department, ids = populated(authenticated)
    result = client.get(
        PATH,
        headers=root,
        params={
            "q": query,
            "department_id": department["id"],
            "category": "Employee",
            "assignment": "unassigned",
        },
    ).json()["data"]
    assert result["total"] == 1 and result["items"][0]["id"] == ids[31]
    assert result["counts"]["total"] == 65


def test_device_summary_requires_existing_device_permission_and_department_scope(authenticated):
    client, sessions, root = authenticated
    north, ids = populated(authenticated, 1)
    south = fixture_department(client, root, "South Synthetic")
    fixture_employee(client, root, south["id"], "SOUTH-PRIVATE")
    user_id, manager = fixture_user(
        client, sessions, username="paged-manager", role_name="Department Manager"
    )
    assert (
        client.put(
            f"/api/v1/admin/users/{user_id}/departments",
            headers=root,
            json={"department_ids": [north["id"]]},
        ).status_code
        == 200
    )
    assert client.get(PATH, headers=manager).status_code == 401
    _, manager = fixture_login(client, "paged-manager")
    result = client.get(PATH, headers=manager, params={"include_devices": True}).json()["data"]
    assert result["total"] == 1 and result["items"][0]["id"] == ids[0]
    assert (
        client.get(
            PATH, headers=manager, params={"department_id": south["id"], "include_devices": True}
        ).status_code
        == 404
    )
    assert (
        client.get(PATH, headers=manager, params={"q": "SOUTH-PRIVATE"}).json()["data"]["total"]
        == 0
    )
    with sessions() as db:
        create_role_user(db, username="employee-only", keys={"employees:view"})
    restricted = login_headers(client, "employee-only")
    assert client.get(PATH, headers=restricted).status_code == 200
    assert client.get(PATH, headers=restricted, params={"include_devices": True}).status_code == 403
    assert client.get(PATH).status_code == 401
    assert client.get(PATH, headers=root, params={"assignment": "invented"}).status_code == 422


def test_assignment_conflict_history_and_paginated_views_refresh(authenticated):
    client, sessions, root = authenticated
    department, ids = populated(authenticated, 2)
    device = fixture_device(client, root, "SYNTHETIC-ASSIGN", ids[0])
    path = f"/api/v1/devices/{device}/assignment"
    assert client.post(path, headers=root, json={"employee_id": ids[1]}).status_code == 409
    assert client.delete(path, headers=root).status_code == 204
    assert client.post(path, headers=root, json={"employee_id": ids[1]}).status_code == 201
    result = client.get(
        PATH,
        headers=root,
        params={
            "department_id": department["id"],
            "assignment": "assigned",
            "include_devices": True,
        },
    ).json()["data"]
    assert result["total"] == 1 and result["items"][0]["id"] == ids[1]
    assert result["items"][0]["device_summary"]["id"] == device
    detail = client.get(f"/api/v1/departments/{department['id']}", headers=root).json()["data"]
    assert detail["employee_count"] == 2 and detail["device_count"] == 1
    history = client.get(f"/api/v1/devices/{device}", headers=root).json()["data"][
        "assignment_history"
    ]
    assert len(history) == 2 and sum(item["unassigned_at"] is None for item in history) == 1
    with sessions() as db:
        actions = list(db.scalars(select(AuditLog.action).where(AuditLog.target_id == device)))
    assert actions.count("device.assigned") == 2 and "device.unassigned" in actions
