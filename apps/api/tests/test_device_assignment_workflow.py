"""Assignment directory filtering and lifecycle against isolated fixture records."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from test_agent_protocol import (
    agent_headers,
    consume_enrollment,
    create_enrollment_token,
    heartbeat_payload,
)
from test_department_scope import fixture_department, fixture_employee, fixture_user

from app.core.config import get_settings
from app.domains.devices.service import observed_connection_status
from app.models.entities import AuditLog, Device, DeviceAssignment


def test_department_employee_lookup_enforces_scope(authenticated):
    client, sessions, root = authenticated
    north = fixture_department(client, root, "North")
    south = fixture_department(client, root, "South")
    employee = fixture_employee(client, root, north["id"], "N-001")
    fixture_employee(client, root, south["id"], "S-001")
    assert client.get("/api/v1/admin/roles", headers=root).status_code == 200
    assert [
        row["id"]
        for row in client.get(
            f"/api/v1/employees?department_id={north['id']}", headers=root
        ).json()["data"]
    ] == [employee["id"]]
    identity, _ = fixture_user(
        client, sessions, username="scoped-directory", role_name="Department Manager"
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
        "/api/v1/auth/login",
        json={"username": "scoped-directory", "password": "Fixture!Password42"},
    )
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    assert (
        client.get(f"/api/v1/employees?department_id={north['id']}", headers=headers).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/employees?department_id={south['id']}", headers=headers).status_code
        == 404
    )


def test_assignment_reassignment_unassignment_preserve_device_and_history(authenticated):
    client, sessions, headers = authenticated
    department = fixture_department(client, headers, "Engineering")
    first = fixture_employee(client, headers, department["id"], "E-001")
    second = fixture_employee(client, headers, department["id"], "E-002")
    enrolled = consume_enrollment(client, create_enrollment_token(client, headers))
    path = f"/api/v1/devices/{enrolled['device_id']}/assignment"
    with sessions() as db:
        credential = db.scalar(select(Device)).agent_credential_hash
    assert client.post(path, headers=headers, json={"employee_id": first["id"]}).status_code == 201
    assert client.post(path, headers=headers, json={"employee_id": first["id"]}).status_code == 409
    assert client.put(path, headers=headers, json={"employee_id": second["id"]}).status_code == 200
    assert client.put(path, headers=headers, json={"employee_id": second["id"]}).status_code == 200
    with sessions() as db:
        assert len(list(db.scalars(select(DeviceAssignment)))) == 2
        assert db.scalar(select(Device)).agent_credential_hash == credential
    detail = client.get(f"/api/v1/devices/{enrolled['device_id']}", headers=headers).json()["data"]
    assert detail["employee_id"] == second["id"] and detail["department_id"] == department["id"]
    assert client.delete(path, headers=headers).status_code == 204
    assert (
        client.get(f"/api/v1/devices/{enrolled['device_id']}", headers=headers).json()["data"][
            "employee_id"
        ]
        is None
    )
    assert (
        client.post(
            "/api/v1/agent/heartbeat",
            headers=agent_headers(enrolled["agent_credential"]),
            json=heartbeat_payload(),
        ).status_code
        == 200
    )
    with sessions() as db:
        assert len(list(db.scalars(select(DeviceAssignment)))) == 2
        assert all(row.unassigned_at for row in db.scalars(select(DeviceAssignment)))
        assert db.scalar(select(AuditLog).where(AuditLog.action == "device.unassigned"))


@pytest.mark.parametrize(
    "factor,expected",
    [
        (0, "online"),
        (1, "online"),
        (1.001, "stale"),
        (2, "stale"),
        (2.001, "offline"),
        (-1, "online"),
        (-1.001, "stale"),
    ],
)
def test_server_connectivity_boundaries_unchanged(factor, expected):
    now = datetime.now(UTC)
    threshold = get_settings().agent_offline_threshold_seconds
    assert (
        observed_connection_status(
            Device(last_seen_at=now - timedelta(seconds=threshold * factor)), now=now
        )
        == expected
    )
    assert observed_connection_status(Device(last_seen_at=None), now=now) == "never_connected"
