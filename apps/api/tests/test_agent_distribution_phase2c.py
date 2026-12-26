"""Distribution and unassigned workflow against real API, synthetic memory data."""

import hashlib
import json
from uuid import UUID, uuid4

from sqlalchemy import func, select
from test_agent_artifacts import (
    configure_artifacts,
    create_user_with_permissions,
    login_headers,
    published_record,
)
from test_agent_protocol import (
    agent_headers,
    consume_enrollment,
    create_enrollment_token,
    heartbeat_payload,
)
from test_department_scope import fixture_department, fixture_employee

from app.domains.agent_artifacts import service
from app.models.entities import AuditLog, Device, DeviceAssignment, Employee


def test_device_view_alone_cannot_download_agent_bytes(api, monkeypatch, tmp_path):
    client, sessions = api
    record = published_record()
    root = configure_artifacts(monkeypatch, tmp_path, [record])
    (root / record["filename"]).write_bytes(b"SYNTHETIC NOT AN INSTALLER")
    with sessions() as db:
        create_user_with_permissions(db, username="distribution-viewer", keys={"devices:view"})
    headers = login_headers(client, "distribution-viewer")
    assert (
        client.get(f"/api/v1/agent-artifacts/{record['id']}/download", headers=headers).status_code
        == 403
    )


def test_pinned_release_digest_cannot_silently_follow_changed_bytes(
    authenticated, monkeypatch, tmp_path
):
    client, _, headers = authenticated
    content = b"SYNTHETIC DOWNLOAD FIXTURE - NOT AN INSTALLER"
    record = published_record(sha256=hashlib.sha256(content).hexdigest())
    root = configure_artifacts(monkeypatch, tmp_path, [record])
    file = root / record["filename"]
    file.write_bytes(content)
    from test_release_approval_phase2i import approve_synthetic_release
    approve_synthetic_release(monkeypatch, root, record)
    path = f"/api/v1/agent-artifacts/{record['id']}/download"
    response = client.get(path, headers=headers)
    assert response.status_code == 200 and response.content == content
    assert (
        response.headers["x-lingaasys360-agent-sha256"]
        == hashlib.sha256(response.content).hexdigest()
    )
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    file.write_bytes(b"SYNTHETIC MODIFIED CONTENT")
    assert client.get(path, headers=headers).status_code == 404
    assert client.get("/api/v1/agent-artifacts", headers=headers).json()["data"] == []


def test_change_after_lookup_cannot_send_unchecked_download(authenticated, monkeypatch, tmp_path):
    client, _, headers = authenticated
    record = published_record()
    root = configure_artifacts(monkeypatch, tmp_path, [record])
    file = root / record["filename"]
    file.write_bytes(b"SYNTHETIC ORIGINAL CONTENT")
    from test_release_approval_phase2i import approve_synthetic_release
    approve_synthetic_release(monkeypatch, root, record)
    original = service.get_published_artifact

    def replace_after_lookup(artifact_id):
        item = original(artifact_id)
        file.write_bytes(b"SYNTHETIC CHANGED CONTENT!")
        return item

    monkeypatch.setattr(service, "get_published_artifact", replace_after_lookup)
    response = client.get(f"/api/v1/agent-artifacts/{record['id']}/download", headers=headers)
    assert response.status_code == 404
    assert b"CHANGED CONTENT" not in response.content


def test_malformed_catalog_members_and_invalid_pin_are_not_published(
    authenticated, monkeypatch, tmp_path
):
    client, _, headers = authenticated
    record = published_record(sha256="not-a-digest")
    root = configure_artifacts(monkeypatch, tmp_path, [record])
    (root / record["filename"]).write_bytes(b"SYNTHETIC")
    (root / "manifest.json").write_text(json.dumps({"artifacts": [None, [], "invalid", record]}))
    assert client.get("/api/v1/agent-artifacts", headers=headers).json()["data"] == []


def test_general_enrollment_heartbeat_unassigned_assignment_and_audit(authenticated):
    client, sessions, headers = authenticated
    device = consume_enrollment(client, create_enrollment_token(client, headers))
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Employee)) == 0
    heartbeat = client.post(
        "/api/v1/agent/heartbeat",
        headers=agent_headers(device["agent_credential"]),
        json=heartbeat_payload(local_ip_addresses=["192.0.2.51"]),
    )
    assert heartbeat.status_code == 200
    directory = client.get(
        "/api/v1/devices/directory",
        headers=headers,
        params={"view": "Unassigned", "q": "192.0.2.51"},
    ).json()["data"]
    item = directory["items"][0]
    assert directory["total"] == 1 and item["employee_id"] is None
    assert item["enrollment_status"] == "unassigned" and item["connection_status"] == "online"
    assert item["last_seen_at"] and item["local_ip_addresses"] == ["192.0.2.51"]
    department = fixture_department(client, headers, "Synthetic Distribution")
    employee = fixture_employee(client, headers, department["id"], "SYN-DIST-001")
    path = f"/api/v1/devices/{device['device_id']}/assignment"
    with sessions() as db:
        original = db.get(Device, UUID(device["device_id"])).agent_credential_hash
    for payload, status in [
        ({}, 422),
        ({"employee_id": "ambiguous-name-not-a-uuid"}, 422),
        ({"employee_id": str(uuid4())}, 400),
    ]:
        assert client.post(path, headers=headers, json=payload).status_code == status
    assigned = client.post(path, headers=headers, json={"employee_id": employee["id"]})
    assert assigned.status_code == 201
    assert assigned.json()["data"]["employee_id"] == employee["id"]
    assert (
        client.post(path, headers=headers, json={"employee_id": employee["id"]}).status_code == 409
    )
    assert (
        client.get(
            "/api/v1/devices/directory", headers=headers, params={"view": "Unassigned"}
        ).json()["data"]["total"]
        == 0
    )
    assigned_devices = client.get(
        f"/api/v1/employees/id/{employee['id']}/devices", headers=headers
    ).json()["data"]
    assert assigned_devices[0]["id"] == device["device_id"]
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(DeviceAssignment)) == 1
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "device.assigned")
            )
            == 1
        )
        assert db.get(Device, UUID(device["device_id"])).agent_credential_hash == original
    assert client.delete(path, headers=headers).status_code == 204
    detail = client.get(f"/api/v1/devices/{device['device_id']}", headers=headers).json()["data"]
    assert detail["employee_id"] is None and detail["assignment_history"][0]["unassigned_at"]
