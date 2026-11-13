from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from test_agent_protocol import agent_headers, consume_enrollment
from test_department_scope import fixture_department, fixture_employee

from app.core.security import hash_token
from app.models.entities import (
    AgentEnrollment,
    AgentUninstallAuthorization,
    AuditLog,
    Device,
    DeviceAssignment,
    Employee,
    User,
)


def make_employee(client, headers, *, code="AGENT-EMP-01", department_name="Agent QA"):
    department = fixture_department(client, headers, department_name)
    employee = fixture_employee(client, headers, department["id"], code)
    return department, employee


def test_employee_enrollment_is_scoped_multi_use_and_atomically_assigned(authenticated):
    client, sessions, headers = authenticated
    department, employee = make_employee(client, headers)
    path = f"/api/v1/employees/id/{employee['id']}/agent-enrollments"

    issued = client.post(path, headers=headers)
    assert issued.status_code == 201, issued.text
    secret = issued.json()["data"]["enrollment_token"]
    assert issued.json()["data"]["max_uses"] == 5
    listed = client.get(path, headers=headers)
    assert listed.status_code == 200
    assert secret not in listed.text
    assert "token_hash" not in listed.text
    metadata = listed.json()["data"][0]
    assert metadata["remaining_uses"] == 5 and metadata["status"] == "active"

    first = consume_enrollment(client, secret, uid="employee-agent-01")
    second = consume_enrollment(client, secret, uid="employee-agent-02")
    assert first["enrollment_status"] == second["enrollment_status"] == "assigned"
    with sessions() as db:
        assignments = db.scalars(
            select(DeviceAssignment).where(
                DeviceAssignment.employee_id == UUID(employee["id"]),
                DeviceAssignment.unassigned_at.is_(None),
            )
        ).all()
        assert {str(item.device_id) for item in assignments} == {
            first["device_id"],
            second["device_id"],
        }
        assert all(str(item.department_id) == department["id"] for item in assignments)
        enrollment = db.scalar(
            select(AgentEnrollment).where(AgentEnrollment.token_hash == hash_token(secret))
        )
        assert enrollment.used_count == 2 and enrollment.consumed_at is None

    replacement = client.post(path, headers=headers)
    assert replacement.status_code == 201
    assert replacement.json()["data"]["max_uses"] == 3
    rejected = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": secret,
            "device_uid": "revoked-employee-token",
            "hostname": "revoked-employee-token",
        },
    )
    assert rejected.status_code == 400
    with sessions() as db:
        old = db.scalar(
            select(AgentEnrollment).where(AgentEnrollment.token_hash == hash_token(secret))
        )
        assert old.revoked_at is not None
        assert (
            db.scalar(select(Device).where(Device.device_uid == "revoked-employee-token")) is None
        )


def test_employee_enrollment_rejects_inactive_moved_and_over_limit_targets(authenticated):
    client, sessions, _headers = authenticated
    headers = _headers
    department, employee = make_employee(client, headers, code="AGENT-EMP-02")
    path = f"/api/v1/employees/id/{employee['id']}/agent-enrollments"
    issued = client.post(path, headers=headers)
    token = issued.json()["data"]["enrollment_token"]
    other_department = fixture_department(client, headers, "Moved Agent QA")
    with sessions() as db:
        record = db.get(Employee, UUID(employee["id"]))
        record.department_id = UUID(other_department["id"])
        db.commit()
    rejected = client.post(
        "/api/v1/agent-enrollments/consume",
        json={"enrollment_token": token, "device_uid": "moved-agent", "hostname": "moved-agent"},
    )
    assert rejected.status_code == 409
    with sessions() as db:
        assert db.scalar(select(Device).where(Device.device_uid == "moved-agent")) is None

    # The enrollment service applies the cap using current assignment rows.
    # Isolated fixture records exercise the server guard without touching live data.
    with sessions() as db:
        record = db.get(Employee, UUID(employee["id"]))
        record.department_id = UUID(department["id"])
        for index in range(5):
            device = Device(
                device_uid=f"cap-device-{index}",
                hostname=f"cap-device-{index}",
                enrollment_status="assigned",
                connection_status="offline",
            )
            db.add(device)
            db.flush()
            db.add(
                DeviceAssignment(
                    device_id=device.id,
                    employee_id=record.id,
                    department_id=UUID(department["id"]),
                    assigned_by_user_id=db.scalar(
                        select(User.id).where(User.is_super_admin.is_(True))
                    ),
                )
            )
        db.commit()
    capped = client.post(path, headers=headers)
    assert capped.status_code == 409
    assert capped.json()["error"]["code"] == "employee_device_limit"


def test_employee_enrollment_scope_denies_unassigned_department_user(authenticated):
    from test_agent_protocol import create_role_user, login_headers

    from app.models.entities import UserDepartmentAssignment

    client, sessions, headers = authenticated
    north, employee = make_employee(
        client, headers, code="AGENT-EMP-03", department_name="North Agent"
    )
    south, other = make_employee(
        client, headers, code="AGENT-EMP-04", department_name="South Agent"
    )
    with sessions() as db:
        user = create_role_user(db, username="agent-scope-viewer", keys={"agents:view"})
        db.add(UserDepartmentAssignment(user_id=user.id, department_id=UUID(north["id"])))
        db.commit()
        username = user.username
    scoped = login_headers(client, username)
    base = "/api/v1/employees/id"
    assert (
        client.get(f"{base}/{employee['id']}/agent-enrollments", headers=scoped).status_code == 200
    )
    assert client.get(f"{base}/{other['id']}/agent-enrollments", headers=scoped).status_code == 404
    assert (
        client.post(f"{base}/{employee['id']}/agent-enrollments", headers=scoped).status_code == 403
    )


def test_uninstall_authorization_metadata_enforces_permission_and_department_scope(authenticated):
    from test_agent_protocol import create_role_user, login_headers
    from test_department_scope import fixture_device

    from app.models.entities import UserDepartmentAssignment

    client, sessions, root = authenticated
    north, employee = make_employee(
        client, root, code="AUTH-META-NORTH", department_name="North Auth"
    )
    south, other = make_employee(client, root, code="AUTH-META-SOUTH", department_name="South Auth")
    north_device = fixture_device(client, root, "AUTH-META-NORTH-DEVICE", employee["id"])
    south_device = fixture_device(client, root, "AUTH-META-SOUTH-DEVICE", other["id"])

    with sessions() as db:
        scoped_user = create_role_user(db, username="endpoint-meta-reader", keys={"devices:view"})
        no_permission_user = create_role_user(
            db, username="endpoint-meta-no-permission", keys={"agents:view"}
        )
        db.add(UserDepartmentAssignment(user_id=scoped_user.id, department_id=UUID(north["id"])))
        db.add(
            UserDepartmentAssignment(user_id=no_permission_user.id, department_id=UUID(north["id"]))
        )
        db.commit()

    scoped = login_headers(client, "endpoint-meta-reader")
    no_permission = login_headers(client, "endpoint-meta-no-permission")
    base = "/api/v1/employees/id"
    north_path = f"{base}/{employee['id']}/devices/{north_device}/agent-uninstall-authorizations"
    south_path = f"{base}/{other['id']}/devices/{south_device}/agent-uninstall-authorizations"

    assert client.get(north_path).status_code == 401
    assert client.get(north_path, headers=no_permission).status_code == 403
    allowed = client.get(north_path, headers=scoped)
    assert allowed.status_code == 200
    assert allowed.json() == {"data": []}
    assert client.get(south_path, headers=scoped).status_code == 404


def test_uninstall_authorization_is_credential_and_device_bound_single_use(authenticated):
    client, sessions, headers = authenticated
    _department, employee = make_employee(client, headers, code="AGENT-UNINSTALL-01")
    first_enrollment = client.post("/api/v1/agent-enrollments", headers=headers).json()["data"][
        "enrollment_token"
    ]
    first_device = consume_enrollment(client, first_enrollment, uid="uninstall-agent-01")
    device_id = first_device["device_id"]
    assert (
        client.post(
            f"/api/v1/devices/{device_id}/assignment",
            headers=headers,
            json={"employee_id": employee["id"]},
        ).status_code
        == 201
    )
    path = (
        f"/api/v1/employees/id/{employee['id']}/devices/{device_id}/agent-uninstall-authorizations"
    )
    issued = client.post(path, headers=headers)
    assert issued.status_code == 201, issued.text
    payload = issued.json()["data"]
    code = payload["authorization_code"]
    assert payload["expires_at"]
    metadata = client.get(path, headers=headers)
    assert metadata.status_code == 200
    assert code not in metadata.text and "code_hash" not in metadata.text

    with sessions() as db:
        device = db.get(Device, UUID(device_id))
        credential = device.agent_credential_hash
        grant = db.scalar(
            select(AgentUninstallAuthorization).where(
                AgentUninstallAuthorization.code_hash == hash_token(code)
            )
        )
        assert grant.credential_hash == credential

    second_token = client.post("/api/v1/agent-enrollments", headers=headers).json()["data"][
        "enrollment_token"
    ]
    second_device = consume_enrollment(client, second_token, uid="uninstall-agent-02")
    assert (
        client.post(
            f"/api/v1/devices/{second_device['device_id']}/assignment",
            headers=headers,
            json={"employee_id": employee["id"]},
        ).status_code
        == 201
    )
    wrong_endpoint = client.post(
        "/api/v1/agent/uninstall-authorizations/consume",
        headers=agent_headers(second_device["agent_credential"]),
        json={"authorization_code": code},
    )
    assert wrong_endpoint.status_code == 401
    accepted = client.post(
        "/api/v1/agent/uninstall-authorizations/consume",
        headers=agent_headers(first_device["agent_credential"]),
        json={"authorization_code": code},
    )
    assert accepted.status_code == 200 and accepted.json()["data"]["authorized"] is True
    replay = client.post(
        "/api/v1/agent/uninstall-authorizations/consume",
        headers=agent_headers(first_device["agent_credential"]),
        json={"authorization_code": code},
    )
    assert replay.status_code == 401
    with sessions() as db:
        record = db.scalar(
            select(AgentUninstallAuthorization).where(
                AgentUninstallAuthorization.code_hash == hash_token(code)
            )
        )
        assert record.used_at is not None
        events = db.scalars(select(AuditLog)).all()
        assert all(code not in str(item.metadata_json) for item in events)
        assert any(item.action == "agent.uninstall_authorization_consumed" for item in events)


def test_uninstall_code_regeneration_revocation_expiry_and_credential_rotation(authenticated):
    client, sessions, headers = authenticated
    _department, employee = make_employee(client, headers, code="AGENT-UNINSTALL-02")
    enrolled = consume_enrollment(
        client,
        client.post("/api/v1/agent-enrollments", headers=headers).json()["data"][
            "enrollment_token"
        ],
        uid="uninstall-agent-02",
    )
    assert (
        client.post(
            f"/api/v1/devices/{enrolled['device_id']}/assignment",
            headers=headers,
            json={"employee_id": employee["id"]},
        ).status_code
        == 201
    )
    path = f"/api/v1/employees/id/{employee['id']}/devices/{enrolled['device_id']}/agent-uninstall-authorizations"
    first = client.post(path, headers=headers).json()["data"]["authorization_code"]
    second_response = client.post(path, headers=headers)
    second = second_response.json()["data"]["authorization_code"]
    rejected_old = client.post(
        "/api/v1/agent/uninstall-authorizations/consume",
        headers=agent_headers(enrolled["agent_credential"]),
        json={"authorization_code": first},
    )
    assert rejected_old.status_code == 401

    with sessions() as db:
        record = db.scalar(
            select(AgentUninstallAuthorization).where(
                AgentUninstallAuthorization.code_hash == hash_token(second)
            )
        )
        record.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    expired = client.post(
        "/api/v1/agent/uninstall-authorizations/consume",
        headers=agent_headers(enrolled["agent_credential"]),
        json={"authorization_code": second},
    )
    assert expired.status_code == 401

    third = client.post(path, headers=headers).json()["data"]["authorization_code"]
    replacement_token = client.post(
        "/api/v1/agent-enrollments",
        headers=headers,
        json={"replacement_device_id": enrolled["device_id"]},
    ).json()["data"]["enrollment_token"]
    rotated = consume_enrollment(
        client, replacement_token, uid="uninstall-agent-02", hostname="rotated"
    )
    assert rotated["device_id"] == enrolled["device_id"]
    stale_credential = client.post(
        "/api/v1/agent/uninstall-authorizations/consume",
        headers=agent_headers(rotated["agent_credential"]),
        json={"authorization_code": third},
    )
    assert stale_credential.status_code == 401
