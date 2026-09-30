from app.core.security import hash_token
from app.models.entities import AgentEnrollment, Device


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

    with session_factory() as db:
        enrollment = db.query(AgentEnrollment).one()
        device = db.query(Device).one()
        assert enrollment.token_hash == hash_token(enrollment_token)
        assert enrollment.token_hash != enrollment_token
        assert device.agent_credential_hash == hash_token(credential)
        assert device.agent_credential_hash != credential

    assignment = {
        "employee_code": "EMP-001",
        "display_name": "Asha Rao",
        "department_id": department["id"],
    }
    assigned = client.post(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json=assignment,
    )
    assert assigned.status_code == 201
    assert assigned.json()["data"]["employee_code"] == "EMP-001"
    duplicate = client.post(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json=assignment,
    )
    assert duplicate.status_code == 409
    updated = client.put(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json={**assignment, "display_name": "Asha Rao Updated"},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["employee_name"] == "Asha Rao Updated"
    employees = client.get("/api/v1/employees", headers=headers).json()["data"]
    assert [item["employee_code"] for item in employees] == ["EMP-001"]

    assert (
        client.delete(f"/api/v1/devices/{device_id}/assignment", headers=headers).status_code == 204
    )
    device = client.get(f"/api/v1/devices/{device_id}", headers=headers).json()["data"]
    assert device["enrollment_status"] == "unassigned"
    assert device["assignment_history"][0]["unassigned_at"] is not None
    assert client.get("/api/v1/employees", headers=headers).json()["data"] == []


def test_productivity_resolution_hierarchy(authenticated):
    client, _, headers = authenticated
    department = create_department(client, headers)
    categories = client.get("/api/v1/productivity/categories", headers=headers)
    assert categories.status_code == 200
    records = categories.json()["data"]
    assert {"developer-tools", "cloud-storage", "database-tools", "meetings", "gaming", "video"}.issubset({item["key"] for item in records})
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
