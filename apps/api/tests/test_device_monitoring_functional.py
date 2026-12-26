"""Synthetic device data through real auth, existing encrypted storage and scoped reads."""

import base64
import io
import time
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from PIL import Image
from sqlalchemy import func, select
from test_department_scope import fixture_department, fixture_employee
from test_phase4b_monitoring import grant, scoped_user

from app.core.config import get_settings
from app.domains.auth import service as auth_service
from app.domains.monitoring import device_ingestion as ingestion
from app.domains.monitoring.foundation import decrypt_image
from app.domains.monitoring.models import DeviceTelemetryReceipt, Observation, PrivateScreenshot
from app.models.entities import DeviceAssignment, SystemSetting

ACTIVITY = "/api/v1/agent/monitoring/activity"
SCREENSHOTS = "/api/v1/agent/monitoring/screenshots"


@pytest.fixture
def telemetry(authenticated, monkeypatch):
    client, sessions, root = authenticated
    monkeypatch.setattr(get_settings(), "monitoring_foundation_enabled", True)
    monkeypatch.setattr(get_settings(), "monitoring_device_ingestion_enabled", True)
    ingestion._requests.clear()
    north = fixture_department(client, root, "North Functional")
    south = fixture_department(client, root, "South Functional")
    employee = fixture_employee(client, root, north["id"], "FUNCTION-01")
    issued = client.post("/api/v1/agent-enrollments", headers=root).json()["data"]
    result = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": issued["enrollment_token"],
            "device_uid": "synthetic-functional-device",
            "hostname": "SYNTHETIC-FUNCTIONAL",
        },
    )
    assert result.status_code == 201
    enrolled = result.json()["data"]
    device_id = enrolled["device_id"]
    assert (
        client.post(
            f"/api/v1/devices/{device_id}/assignment",
            headers=root,
            json={"employee_id": employee["id"]},
        ).status_code
        == 201
    )
    with sessions() as db:
        db.scalar(select(DeviceAssignment)).assigned_at = datetime.now(UTC) - timedelta(days=2)
        db.add(
            SystemSetting(
                key=ingestion.POLICY_KEY,
                value_json={
                    "enabled": True,
                    "epoch": 1,
                    "disclosure_revision": "synthetic-disclosure-v1",
                    "approved_device_ids": [device_id],
                    "screenshots": True,
                },
            )
        )
        db.commit()
    return dict(
        client=client,
        sessions=sessions,
        root=root,
        north=north,
        south=south,
        employee=employee,
        device_id=device_id,
        uid=enrolled["device_uid"],
        headers={"Authorization": "LingaaSys360-Agent " + enrolled["agent_credential"]},
    )


def event(state="ACTIVE", **changes):
    start = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=5)
    return {
        "event_id": str(uuid.uuid4()),
        "session_ref": str(uuid.uuid4()),
        "policy_epoch": 1,
        "occurred_at": start.isoformat(),
        "ended_at": (start + timedelta(seconds=60)).isoformat(),
        "state": state,
        **changes,
    }


def send(t, *events):
    return t["client"].post(
        ACTIVITY, headers=t["headers"], json={"device_uid": t["uid"], "events": list(events)}
    )


def image_payload(t, **changes):
    output = io.BytesIO()
    Image.new("RGB", (32, 24), "navy").save(output, format="PNG")
    return {
        "device_uid": t["uid"],
        "event_id": str(uuid.uuid4()),
        "session_ref": str(uuid.uuid4()),
        "policy_epoch": 1,
        "captured_at": (datetime.now(UTC) - timedelta(minutes=2)).isoformat(),
        "image_type": "image/png",
        "image_base64": base64.b64encode(output.getvalue()).decode(),
        **changes,
    }


def upload(t, payload):
    return t["client"].post(SCREENSHOTS, headers=t["headers"], json=payload)


def test_activity_persists_and_reads_all_states(telemetry):
    t = telemetry
    rows = []
    for i, state in enumerate(("ACTIVE", "IDLE", "LOCKED")):
        start = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=5 - i)
        rows.append(
            event(
                state,
                occurred_at=start.isoformat(),
                ended_at=(start + timedelta(seconds=60)).isoformat(),
            )
        )
    result = send(t, *rows)
    assert result.status_code == 200
    assert result.json()["data"]["accepted_event_ids"] == [r["event_id"] for r in rows]
    read = t["client"].get(
        "/api/v1/monitoring/activity", headers=grant(t["client"], t["root"], "activity")
    )
    assert read.status_code == 200
    items = read.json()["data"]["items"]
    assert {r["state"] for r in items} == {"ACTIVE", "IDLE", "LOCKED"}
    assert all(
        r["source"] == "device_agent"
        and r["duration_seconds"] == 60
        and r["employee_id"] == t["employee"]["id"]
        for r in items
    )


def test_idempotence_conflict_overlap_and_atomic_failure(telemetry):
    t = telemetry
    original = event()
    assert send(t, original).status_code == 200
    assert send(t, original).status_code == 200
    assert send(t, {**original, "state": "IDLE"}).status_code == 409
    assert send(t, event(session_ref=original["session_ref"])).status_code == 409
    start = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=10)
    first = event(
        occurred_at=start.isoformat(), ended_at=(start + timedelta(seconds=60)).isoformat()
    )
    future = event(
        occurred_at=(start + timedelta(hours=1)).isoformat(),
        ended_at=(start + timedelta(hours=1, seconds=60)).isoformat(),
    )
    assert send(t, first, future).status_code == 422
    with t["sessions"]() as db:
        assert db.scalar(select(func.count()).select_from(Observation)) == 1
        assert db.scalar(select(func.count()).select_from(DeviceTelemetryReceipt)) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"state": "UNKNOWN"},
        {"employee_id": str(uuid.uuid4())},
        {"user_sid": "S-1-5-18"},
        {"policy_epoch": True},
        {"occurred_at": "2026-12-01T00:00:00"},
        {"session_ref": "../../state.json"},
        {"policy_epoch": 2**40},
    ],
)
def test_strict_event_fields(telemetry, change):
    assert send(telemetry, event(**change)).status_code == 422


def test_authentication_uid_policy_expiry_and_production_gate(telemetry, monkeypatch):
    t = telemetry
    body = {"device_uid": t["uid"], "events": [event()]}
    assert t["client"].post(ACTIVITY, headers=t["root"], json=body).status_code == 401
    assert (
        t["client"]
        .post(ACTIVITY, headers=t["headers"], json={**body, "device_uid": "other-device"})
        .status_code
        == 403
    )
    assert send(t, event(policy_epoch=2)).status_code == 403
    start = datetime.now(UTC) - timedelta(hours=25)
    assert (
        send(
            t,
            event(
                occurred_at=start.isoformat(), ended_at=(start + timedelta(seconds=60)).isoformat()
            ),
        ).status_code
        == 422
    )
    monkeypatch.setattr(get_settings(), "environment", "development")
    assert send(t, event()).status_code == 503


def test_encrypted_screenshot_retries_and_cross_department_isolation(telemetry):
    t = telemetry
    payload = image_payload(t)
    result = upload(t, payload)
    assert result.status_code == 200
    assert upload(t, payload).json() == result.json()
    assert upload(t, {**payload, "session_ref": str(uuid.uuid4())}).status_code == 409
    identity = result.json()["data"]["screenshot_id"]
    with t["sessions"]() as db:
        row = db.get(PrivateScreenshot, uuid.UUID(identity))
        assert not row.content_ciphertext.startswith(b"\x89PNG")
        clear = decrypt_image(row.content_ciphertext)
        assert clear.startswith(b"\x89PNG") and row.width == 32 and row.height == 24
    path = f"/api/v1/monitoring/screenshots/{identity}/content"
    content = t["client"].get(
        path, headers=grant(t["client"], t["root"], "screenshots", "content", identity)
    )
    assert content.status_code == 200 and content.content == clear
    south = scoped_user(t["client"], t["sessions"], t["root"], t["south"])
    request = {
        "module": "screenshots",
        "action": "content",
        "object_id": identity,
        "reason": "Synthetic isolation verification",
    }
    assert (
        t["client"]
        .post("/api/v1/monitoring/access-grants", headers=south, json=request)
        .status_code
        == 403
    )
    setup = t["client"].post("/api/v1/auth/totp/start", headers=south)
    assert setup.status_code == 200
    secret = parse_qs(urlparse(setup.json()["data"]["otpauth_uri"]).query)["secret"][0]
    code = auth_service._totp_code(secret, int(time.time()) // 30)
    assert (
        t["client"].post("/api/v1/auth/totp/verify", headers=south, json={"code": code}).status_code
        == 200
    )
    assert (
        t["client"]
        .post("/api/v1/monitoring/access-grants", headers=south, json=request)
        .status_code
        == 404
    )
    root_access = grant(t["client"], t["root"], "screenshots", "content", identity)
    assert (
        t["client"]
        .get(path, headers={**south, "X-Monitoring-Access": root_access["X-Monitoring-Access"]})
        .status_code
        == 403
    )
    assert "storage_path" not in result.text and "image_base64" not in result.text


@pytest.mark.parametrize(
    "change",
    [
        {"image_base64": "not-an-image"},
        {"image_type": "image/jpeg"},
        {"image_type": "image/svg+xml"},
        {"storage_path": "../../private"},
        {"employee_id": str(uuid.uuid4())},
    ],
)
def test_invalid_images_and_paths(telemetry, change):
    assert upload(telemetry, image_payload(telemetry, **change)).status_code == 422


def test_expired_media_retry_and_retention(telemetry):
    t = telemetry
    payload = image_payload(t)
    identity = upload(t, payload).json()["data"]["screenshot_id"]
    with t["sessions"]() as db:
        db.get(PrivateScreenshot, uuid.UUID(identity)).expires_at = datetime.now(UTC) - timedelta(
            seconds=1
        )
        db.commit()
    assert upload(t, payload).status_code == 410
    assert (
        t["client"].post("/api/v1/monitoring/retention/run", headers=t["root"]).status_code == 200
    )
    with t["sessions"]() as db:
        assert db.get(PrivateScreenshot, uuid.UUID(identity)).content_ciphertext is None
    assert upload(t, payload).status_code == 410


def test_rate_content_type_and_streaming_size_budgets(telemetry):
    t = telemetry
    assert (
        t["client"]
        .post(ACTIVITY, content=b"{}", headers={**t["headers"], "Content-Type": "text/plain"})
        .status_code
        == 415
    )
    assert (
        t["client"]
        .post(
            SCREENSHOTS,
            content=b"x" * (3 * 1024 * 1024 + 1),
            headers={**t["headers"], "Content-Type": "application/json"},
        )
        .status_code
        == 413
    )
    item = event()
    for _ in range(60):
        assert send(t, item).status_code == 200
    assert send(t, item).status_code == 429


def test_daily_report_splits_midnight_and_excludes_locked_from_work(telemetry):
    t = telemetry
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        seconds=30
    )
    item = event(
        "LOCKED",
        occurred_at=start.isoformat(),
        ended_at=(start + timedelta(seconds=60)).isoformat(),
    )
    assert send(t, item).status_code == 200
    query = f"?date_from={start.date()}&date_to={(start + timedelta(seconds=60)).date()}"
    response = t["client"].get(
        "/api/v1/monitoring/activity/daily" + query,
        headers=grant(t["client"], t["root"], "activity"),
    )
    assert response.status_code == 200
    items = response.json()["data"]["items"]
    assert len(items) == 2 and all(
        i["state_seconds"]["LOCKED"] == 30 and i["observed_seconds"] == 0 for i in items
    )


def test_screenshot_storage_quota_and_server_policy_revocation(telemetry):
    t = telemetry
    with t["sessions"]() as db:
        policy = db.scalar(select(SystemSetting).where(SystemSetting.key == ingestion.POLICY_KEY))
        policy.value_json = {**policy.value_json, "screenshot_quota_bytes": 1024}
        db.commit()
    statuses = []
    for _ in range(20):
        statuses.append(upload(t, image_payload(t)).status_code)
        if statuses[-1] == 429:
            break
    assert statuses[0] == 200 and statuses[-1] == 429
    with t["sessions"]() as db:
        policy = db.scalar(select(SystemSetting).where(SystemSetting.key == ingestion.POLICY_KEY))
        policy.value_json = {**policy.value_json, "enabled": False}
        db.commit()
    assert send(t, event()).status_code == 403
