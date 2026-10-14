from sqlalchemy import select

from app.core.security import hash_password, hash_token
from app.models.entities import AgentEnrollment, Device, Permission, Role, User


def create_department(client, headers, name="Engineering", code="ENG"):
    response = client.post(
        "/api/v1/departments",
        headers=headers,
        json={
            "name": name,
            "code": code,
            "description": "",
            "manager_name": "",
            "status": "active",
        },
    )
    assert response.status_code == 201
    return response.json()["data"]


def test_department_validation_and_conflicts(authenticated):
    client, _, headers = authenticated
    department = create_department(client, headers)
    assert department["employee_count"] == 0
    duplicate = client.post(
        "/api/v1/departments",
        headers=headers,
        json={"name": "Engineering", "code": "OTHER"},
    )
    assert duplicate.status_code == 409
    invalid = client.post(
        "/api/v1/departments",
        headers=headers,
        json={"name": "x", "code": "BAD CODE"},
    )
    assert invalid.status_code == 422


def test_device_enrollment_assignment_and_history(authenticated):
    client, session_factory, headers = authenticated
    department = create_department(client, headers)

    authorization = client.post("/api/v1/agent-enrollments", headers=headers)
    assert authorization.status_code == 201
    enrollment_token = authorization.json()["data"]["enrollment_token"]

    consumed = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": enrollment_token,
            "device_uid": "endpoint-001",
            "hostname": "ENG-LAPTOP-01",
            "ip_address": "10.0.0.10",
            "operating_system": "Windows 11",
            "agent_version": "future-contract-1",
        },
    )
    assert consumed.status_code == 201
    data = consumed.json()["data"]
    device_id = data["device_id"]
    credential = data["agent_credential"]
    assert credential != enrollment_token
    inventory = client.get("/api/v1/devices", headers=headers).json()["data"]
    assert inventory[0]["id"] == device_id
    assert inventory[0]["employee_id"] is None
    assert client.get("/api/v1/employees", headers=headers).json()["data"] == []
    second_auth = client.post("/api/v1/agent-enrollments", headers=headers)
    assert second_auth.status_code == 201
    second_device = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": second_auth.json()["data"]["enrollment_token"],
            "device_uid": "endpoint-002",
            "hostname": "ENG-LAPTOP-01",
            "ip_address": "10.0.0.10",
            "operating_system": "Windows 11",
            "agent_version": "future-contract-1",
        },
    )
    assert second_device.status_code == 201
    assert second_device.json()["data"]["device_id"] != device_id
    heartbeat = client.post(
        "/api/v1/agent/heartbeat",
        headers={"Authorization": f"LingaaSys360-Agent {credential}"},
        json={
            "device_uid": "endpoint-001",
            "hostname": "RENAMED-LAPTOP",
            "operating_system": "Windows",
            "os_version": "11",
            "architecture": "x64",
            "agent_version": "future-contract-2",
        },
    )
    assert heartbeat.status_code == 200
    refreshed = client.get(f"/api/v1/devices/{device_id}", headers=headers).json()["data"]
    assert refreshed["hostname"] == "RENAMED-LAPTOP"
    assert refreshed["device_uid"] == "endpoint-001"
    assert refreshed["ip_address"] != "10.0.0.10"
    assert refreshed["os_version"] == "11"

    with session_factory() as db:
        enrollment = (
            db.query(AgentEnrollment)
            .filter(AgentEnrollment.token_hash == hash_token(enrollment_token))
            .one()
        )
        device = db.query(Device).filter(Device.device_uid == "endpoint-001").one()
        assert enrollment.token_hash == hash_token(enrollment_token)
        assert enrollment.token_hash != enrollment_token
        assert device.agent_credential_hash == hash_token(credential)
        assert device.agent_credential_hash != credential

    created_employee = client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "employee_code": "EMP-001",
            "display_name": "Asha Rao",
            "department_id": department["id"],
        },
    )
    assert created_employee.status_code == 201
    employee_id = created_employee.json()["data"]["id"]
    assignment = {"employee_id": employee_id}
    with session_factory() as db:
        permissions = list(
            db.scalars(
                select(Permission).where(Permission.key.in_(["devices:view", "devices:edit"]))
            ).all()
        )
        manager = User(
            username="fixture-manager",
            display_name="Fixture Manager",
            password_hash=hash_password("FixtureOnly!Passphrase42"),
            roles=[Role(name="Fixture Device Editor", permissions=permissions)],
        )
        db.add(manager)
        db.commit()
    manager_login = client.post(
        "/api/v1/auth/login",
        json={"username": "fixture-manager", "password": "FixtureOnly!Passphrase42"},
    )
    assert manager_login.status_code == 200
    manager_headers = {"Authorization": f"Bearer {manager_login.json()['data']['access_token']}"}
    assert (
        client.post(
            f"/api/v1/devices/{device_id}/assignment", headers=manager_headers, json=assignment
        ).status_code
        == 404
    )
    unknown = client.post(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json={"employee_id": "00000000-0000-0000-0000-000000000001"},
    )
    assert unknown.status_code == 400
    assigned = client.post(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json=assignment,
    )
    assert assigned.status_code == 201
    assert assigned.json()["data"]["employee_code"] == "EMP-001"
    assert (
        len(
            client.get(
                "/api/v1/devices", headers=headers, params={"employee_id": employee_id}
            ).json()["data"]
        )
        == 1
    )
    assert (
        client.get(
            "/api/v1/devices",
            headers=headers,
            params={"employee_id": "00000000-0000-0000-0000-000000000001"},
        ).json()["data"]
        == []
    )
    assert (
        len(
            client.get(
                "/api/v1/devices",
                headers=headers,
                params={"department_id": department["id"], "q": "endpoint-001"},
            ).json()["data"]
        )
        == 1
    )
    duplicate = client.post(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json=assignment,
    )
    assert duplicate.status_code == 409
    updated = client.put(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json=assignment,
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["employee_name"] == "Asha Rao"
    second = client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "employee_code": "EMP-002",
            "display_name": "Second Employee",
            "department_id": department["id"],
        },
    )
    assert second.status_code == 201
    second_id = second.json()["data"]["id"]
    reassigned = client.put(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json={"employee_id": second_id},
    )
    assert reassigned.status_code == 200
    history = reassigned.json()["data"]["assignment_history"]
    assert len(history) == 2
    assert sum(item["unassigned_at"] is None for item in history) == 1
    assert history[0]["employee_code"] == "EMP-002"
    assert (
        client.get(f"/api/v1/employees/id/{employee_id}/devices", headers=headers).json()["data"]
        == []
    )
    assert (
        len(client.get(f"/api/v1/employees/id/{second_id}/devices", headers=headers).json()["data"])
        == 1
    )
    employees = client.get("/api/v1/employees", headers=headers).json()["data"]
    assert [item["employee_code"] for item in employees] == ["EMP-001", "EMP-002"]

    assert (
        client.delete(f"/api/v1/devices/{device_id}/assignment", headers=headers).status_code == 204
    )
    device = client.get(f"/api/v1/devices/{device_id}", headers=headers).json()["data"]
    assert device["enrollment_status"] == "unassigned"
    assert device["assignment_history"][0]["unassigned_at"] is not None
    remaining = client.get("/api/v1/employees", headers=headers).json()["data"]
    assert len(remaining) == 2
    assert all(item["device_ids"] == [] for item in remaining)


def test_productivity_resolution_hierarchy(authenticated):
    client, _, headers = authenticated
    department = create_department(client, headers)
    categories = client.get("/api/v1/productivity/categories", headers=headers)
    assert categories.status_code == 200
    records = categories.json()["data"]
    assert {
        "developer-tools",
        "cloud-storage",
        "database-tools",
        "meetings",
        "gaming",
        "video",
    }.issubset({item["key"] for item in records})
    category_id = next(item["id"] for item in records if item["key"] == "developer-tools")

    organization = client.put(
        f"/api/v1/productivity/rules/{category_id}",
        headers=headers,
        json={"classification": "productive", "department_id": None},
    )
    assert organization.status_code == 200
    resolved = client.get(
        f"/api/v1/productivity/resolve/{category_id}",
        headers=headers,
        params={"department_id": department["id"]},
    ).json()["data"]
    assert resolved["classification"] == "productive"
    assert resolved["source"] == "organization_default"

    override = client.put(
        f"/api/v1/productivity/rules/{category_id}",
        headers=headers,
        json={
            "classification": "neutral",
            "department_id": department["id"],
        },
    )
    assert override.status_code == 200
    resolved = client.get(
        f"/api/v1/productivity/resolve/{category_id}",
        headers=headers,
        params={"department_id": department["id"]},
    ).json()["data"]
    assert resolved["classification"] == "neutral"
    assert resolved["source"] == "department_override"
