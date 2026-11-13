"""All writes use isolated fixture databases, never the Windows development DB."""

import base64
import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image
from sqlalchemy import event, func, select
from test_department_scope import fixture_department, fixture_device, fixture_employee, fixture_user

from app.core.config import get_settings
from app.domains.monitoring.models import (
    AttendanceEntry,
    AttendanceRevision,
    LiveViewSession,
    Observation,
    PrivateScreenshot,
    ReadAuthorization,
)
from app.models.entities import (
    AuditLog,
    DeviceAssignment,
    Employee,
    ProductivityCategory,
    User,
)


@pytest.fixture
def foundation(authenticated, monkeypatch):
    client, sessions, root = authenticated
    monkeypatch.setattr(get_settings(), "monitoring_foundation_enabled", True)
    monkeypatch.setattr(get_settings(), "monitoring_import_enabled", True)
    north = fixture_department(client, root, "North")
    south = fixture_department(client, root, "South")
    employee = fixture_employee(client, root, north["id"], "NORTH-01")
    device = fixture_device(client, root, "foundation-device", employee["id"])
    with sessions() as db:
        db.scalar(select(DeviceAssignment)).assigned_at = datetime.now(UTC) - timedelta(days=10)
        db.commit()
    return client, sessions, root, north, south, employee, device


def grant(client, headers, module, action="read", object_id=None):
    result = client.post(
        "/api/v1/monitoring/access-grants",
        headers=headers,
        json={
            "module": module,
            "action": action,
            "object_id": object_id,
            "reason": "Isolated verification",
        },
    )
    assert result.status_code == 201
    return {**headers, "X-Monitoring-Access": result.json()["data"]["id"]}


def observation(device, kind="activity", **changes):
    start = datetime.now(UTC) - timedelta(minutes=5)
    return {
        "event_id": str(uuid.uuid4()),
        "device_id": device,
        "kind": kind,
        "occurred_at": start.isoformat(),
        "ended_at": (start + timedelta(minutes=1)).isoformat(),
        "state": "ACTIVE",
        **changes,
    }


def send(client, root, *rows):
    return client.post(
        "/api/v1/monitoring/observations",
        headers=root,
        json={"observations": list(rows), "reason": "Authorized isolated import"},
    )


def attendance(employee, **changes):
    day = (datetime.now(UTC) - timedelta(days=1)).date()
    start = datetime.combine(day, datetime.min.time(), UTC) + timedelta(hours=9)
    return {
        "employee_id": employee["id"],
        "work_date": day.isoformat(),
        "time_zone": "UTC",
        "clock_in_at": start.isoformat(),
        "clock_out_at": (start + timedelta(hours=8)).isoformat(),
        "status": "present",
        "correction_reason": "Authorized manual correction",
        **changes,
    }


def scoped_user(
    client, sessions, root, department, role="Monitoring Manager", username="scoped-reader"
):
    identity, _ = fixture_user(client, sessions, username=username, role_name=role)
    assert (
        client.put(
            f"/api/v1/admin/users/{identity}/departments",
            headers=root,
            json={"department_ids": [department["id"]]},
        ).status_code
        == 200
    )
    login = client.post(
        "/api/v1/auth/login", json={"username": username, "password": "Fixture!Password42"}
    )
    return {"Authorization": "Bearer " + login.json()["data"]["access_token"]}


def test_foundation_disabled_is_safe_on_legacy_schema(authenticated):
    client, _, root = authenticated
    assert client.get("/api/v1/attendance/records").status_code == 401
    assert client.get("/api/v1/attendance/records", headers=root).status_code == 409
    assert (
        client.get("/api/v1/monitoring/capabilities", headers=root).json()["data"]["modules"][
            "activity"
        ]["read_status"]
        == "disabled"
    )
    data = client.get("/api/v1/monitoring/usage", headers=root).json()["data"]
    assert data["total"] is None and data["read_status"] == "disabled"


def test_manual_attendance_revision_persistence_and_conflicts(foundation):
    client, sessions, root, north, _, employee, _ = foundation
    body = attendance(employee)
    response = client.post("/api/v1/attendance/records", headers=root, json=body)
    assert response.status_code == 201
    identity = response.json()["data"]["id"]
    assert client.post("/api/v1/attendance/records", headers=root, json=body).status_code == 409
    updated = client.patch(
        f"/api/v1/attendance/records/{identity}",
        headers=root,
        json={
            **body,
            "expected_revision": 1,
            "correction_reason": "Verified corrected finish time",
        },
    )
    assert updated.status_code == 200 and updated.json()["data"]["revision"] == 2
    assert (
        client.patch(
            f"/api/v1/attendance/records/{identity}",
            headers=root,
            json={**body, "expected_revision": 1},
        ).status_code
        == 409
    )
    access = grant(client, root, "attendance")
    data = client.get("/api/v1/attendance/records?status=present&q=NORTH", headers=access).json()[
        "data"
    ]
    assert data["total"] == 1 and data["items"][0]["department_id"] == north["id"]
    history = client.get(f"/api/v1/attendance/records/{identity}/history", headers=access).json()[
        "data"
    ]
    assert [item["revision"] for item in history["items"]] == [1, 2]
    export = grant(client, root, "attendance", "export")
    assert "manual" in client.get("/api/v1/attendance/export", headers=export).text
    with sessions() as db:
        assert db.get(AttendanceEntry, uuid.UUID(identity)).revision == 2
        assert db.scalar(select(func.count()).select_from(AttendanceRevision)) == 2
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "attendance.corrected")
            )
            == 1
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "absent"},
        {"time_zone": "Not/AZone"},
        {"clock_out_at": "2020-01-01T00:00:00"},
        {"clock_in_at": None},
    ],
)
def test_attendance_validation(foundation, changes):
    client, _, root, _, _, employee, _ = foundation
    assert (
        client.post(
            "/api/v1/attendance/records", headers=root, json=attendance(employee, **changes)
        ).status_code
        == 422
    )


def test_event_validation_idempotency_and_atomic_batch(foundation):
    client, sessions, root, _, _, _, device = foundation
    row = observation(device)
    first = send(client, root, row)
    assert first.status_code == 201 and first.json()["data"]["created"] == 1
    assert send(client, root, row).json()["data"]["duplicate_count"] == 1
    assert send(client, root, {**row, "state": "IDLE"}).status_code == 409
    other = observation(device)
    bad = observation(str(uuid.uuid4()))
    assert send(client, root, other, bad).status_code == 404
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Observation)) == 1
    assert (
        send(client, root, observation(device, occurred_at="2026-01-01T00:00:00")).status_code
        == 422
    )
    assert (
        send(
            client,
            root,
            observation(
                device,
                kind="domain",
                state=None,
                identity="https://example.com/private?token=fixture-sensitive",
            ),
        ).status_code
        == 422
    )
    with sessions() as db:
        assert "fixture-sensitive" not in str(list(db.scalars(select(AuditLog.metadata_json))))


def test_event_time_scoping_after_transfer_and_cross_department_denial(foundation):
    client, sessions, root, north, south, employee, device = foundation
    row = observation(device)
    assert send(client, root, row).status_code == 201
    with sessions() as db:
        original = db.scalar(select(DeviceAssignment))
        original.unassigned_at = datetime.now(UTC) - timedelta(minutes=1)
        db.get(Employee, uuid.UUID(employee["id"])).department_id = uuid.UUID(south["id"])
        db.add(
            DeviceAssignment(
                device_id=uuid.UUID(device),
                employee_id=uuid.UUID(employee["id"]),
                department_id=uuid.UUID(south["id"]),
                assigned_by_user_id=db.scalar(select(User.id).where(User.is_super_admin.is_(True))),
                assigned_at=original.unassigned_at,
            )
        )
        db.commit()
    n = scoped_user(client, sessions, root, north, username="north-monitor")
    s = scoped_user(client, sessions, root, south, username="south-monitor")
    for headers, total in ((n, 1), (s, 0)):
        access = grant(client, headers, "activity")
        assert (
            client.get("/api/v1/monitoring/activity", headers=access).json()["data"]["total"]
            == total
        )
        assert (
            client.get(
                f"/api/v1/monitoring/activity?department_id={north['id']}", headers=access
            ).json()["data"]["total"]
            == total
        )
    boundary = observation(
        device,
        occurred_at=(datetime.now(UTC) - timedelta(minutes=2)).isoformat(),
        ended_at=datetime.now(UTC).isoformat(),
    )
    assert send(client, root, boundary).status_code == 409
    # Replaying old event still resolves to its original event-time assignment.
    assert send(client, root, row).json()["data"]["duplicate_count"] == 1


def test_access_grants_are_session_bound_and_expiring(foundation):
    client, sessions, root, _, _, _, _ = foundation
    assert client.get("/api/v1/monitoring/activity", headers=root).status_code == 403
    access = grant(client, root, "activity")
    assert client.get("/api/v1/monitoring/usage/directory", headers=access).status_code == 403
    with sessions() as db:
        row = db.get(ReadAuthorization, uuid.UUID(access["X-Monitoring-Access"]))
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert client.get("/api/v1/monitoring/activity", headers=access).status_code == 403


def test_get_endpoints_never_write_and_empty_totals_are_honest(foundation):
    client, sessions, root, _, _, _, _ = foundation
    accesses = {
        module: grant(client, root, module)
        for module in ("attendance", "activity", "usage", "productivity", "usb", "screenshots")
    }
    writes = []
    with sessions() as db:
        engine = db.get_bind()

    def capture(conn, cursor, statement, parameters, context, executemany):
        if (
            statement.lstrip()
            .upper()
            .startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP"))
        ):
            writes.append(statement.split()[0])

    event.listen(engine, "before_cursor_execute", capture)
    try:
        for module, path in (
            ("attendance", "/attendance/records"),
            ("activity", "/monitoring/activity"),
            ("usage", "/monitoring/usage/directory"),
            ("usage", "/monitoring/usage/summary"),
            ("productivity", "/productivity/analytics"),
            ("usb", "/monitoring/usb-events"),
            ("screenshots", "/monitoring/screenshots"),
        ):
            response = client.get("/api/v1" + path, headers=accesses[module])
            assert response.status_code == 200
            assert response.json()["data"]["total"] == 0
        for path in ("/productivity/categories", "/productivity/rules", "/monitoring/capabilities"):
            assert client.get("/api/v1" + path, headers=root).status_code == 200
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert writes == []


def test_usage_normalization_aggregates_and_csv(foundation):
    client, sessions, root, _, _, _, device = foundation
    a = observation(device, kind="application", state=None, identity="=Fixture app")
    b = observation(
        device,
        kind="domain",
        state=None,
        identity="EXAMPLE.COM.",
        occurred_at=a["occurred_at"],
        ended_at=a["ended_at"],
    )
    assert send(client, root, a, b).status_code == 201
    access = grant(client, root, "usage")
    data = client.get("/api/v1/monitoring/usage/directory?page_size=1", headers=access).json()[
        "data"
    ]
    assert data["total"] == 2 and len(data["items"]) == 1
    page = client.get(
        "/api/v1/monitoring/usage/directory?kind=domain&q=example", headers=access
    ).json()["data"]
    assert page["total"] == 1 and page["items"][0]["identity"] == "example.com"
    compat = client.get("/api/v1/monitoring/usage", headers=access).json()["data"]
    assert compat["total"] == 2 and len(compat["records"]) == 2
    dashboard = client.get("/api/v1/monitoring/summary", headers=root).json()["data"]
    assert (
        dashboard["usage_observations"] == 2
        and dashboard["usage_source"] == "validated_operator_import"
    )
    summary = client.get("/api/v1/monitoring/usage/summary", headers=access).json()["data"]
    assert summary["observed_seconds"] == 60 and summary["overlap_seconds"] == 60
    assert summary["coverage_percent"] is None and summary["employee_productivity_score"] is None
    export = client.get(
        "/api/v1/monitoring/usage/export", headers=grant(client, root, "usage", "export")
    )
    assert "'=fixture app" in export.text


def test_usb_root_only_masking_and_audited_export(foundation):
    client, sessions, root, north, _, _, device = foundation
    payload = observation(
        device,
        kind="usb",
        ended_at=None,
        state="attached",
        serial_number="SyntheticSensitiveSerialOnly",
    )
    assert send(client, root, payload).status_code == 201
    scoped = scoped_user(client, sessions, root, north)
    assert (
        client.post(
            "/api/v1/monitoring/access-grants",
            headers=scoped,
            json={"module": "usb", "reason": "Fixture authorization"},
        ).status_code
        == 403
    )
    access = grant(client, root, "usb", "export")
    response = client.get("/api/v1/monitoring/usb-events/export", headers=access)
    assert response.status_code == 200 and "[redacted]" in response.text
    assert "SyntheticSensitiveSerialOnly" not in response.text
    with sessions() as db:
        assert "SyntheticSensitiveSerialOnly" not in str(
            list(db.scalars(select(AuditLog.metadata_json)))
        )
        assert db.scalar(select(Observation)).serial_present


def fixture_image():
    image = Image.new("RGB", (8, 8), (10, 20, 30))
    target = io.BytesIO()
    image.save(target, format="PNG")
    return base64.b64encode(target.getvalue()).decode()


def upload(client, root, device):
    return client.post(
        "/api/v1/monitoring/screenshots",
        headers=root,
        json={
            "event_id": str(uuid.uuid4()),
            "device_id": device,
            "captured_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
            "image_base64": fixture_image(),
            "authorization_reason": "Synthetic raster fixture only",
        },
    )


def test_private_media_encryption_content_authorization_and_deletion(foundation):
    client, sessions, root, _, _, _, device = foundation
    response = upload(client, root, device)
    assert response.status_code == 201
    identity = response.json()["data"]["id"]
    assert "object_key" not in response.text and "ciphertext" not in response.text
    assert (
        client.get(f"/api/v1/monitoring/screenshots/{identity}/content", headers=root).status_code
        == 403
    )
    access = grant(client, root, "screenshots", "content", identity)
    content = client.get(
        f"/api/v1/monitoring/screenshots/{identity}/content?variant=thumbnail", headers=access
    )
    assert (
        content.status_code == 200
        and content.content.startswith(b"\x89PNG")
        and content.headers["cache-control"] == "no-store"
    )
    assert (
        client.get(
            f"/api/v1/monitoring/screenshots/{uuid.uuid4()}/content", headers=access
        ).status_code
        == 404
    )
    with sessions() as db:
        row = db.get(PrivateScreenshot, uuid.UUID(identity))
        assert not row.content_ciphertext.startswith(b"\x89PNG")
    assert (
        client.delete(f"/api/v1/monitoring/screenshots/{identity}", headers=root).status_code == 204
    )
    assert (
        client.get(f"/api/v1/monitoring/screenshots/{identity}/content", headers=access).status_code
        == 404
    )
    with sessions() as db:
        assert db.get(PrivateScreenshot, uuid.UUID(identity)).content_ciphertext is None


def test_media_scope_and_retention(foundation):
    client, sessions, root, _, south, _, device = foundation
    response = upload(client, root, device)
    identity = response.json()["data"]["id"]
    headers = scoped_user(client, sessions, root, south)
    # Ordinary session cannot mint sensitive media access without fresh MFA.
    assert (
        client.post(
            "/api/v1/monitoring/access-grants",
            headers=headers,
            json={
                "module": "screenshots",
                "action": "content",
                "object_id": identity,
                "reason": "Isolated cross scope",
            },
        ).status_code
        == 403
    )
    assert send(client, root, observation(device)).status_code == 201
    with sessions() as db:
        db.get(PrivateScreenshot, uuid.UUID(identity)).expires_at = datetime.now(UTC) - timedelta(
            seconds=1
        )
        db.scalar(select(Observation)).expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    data = client.get(
        "/api/v1/monitoring/activity", headers=grant(client, root, "activity")
    ).json()["data"]
    assert data["total"] == 0
    result = client.post("/api/v1/monitoring/retention/run?limit=1", headers=root).json()["data"]
    assert result["observations_purged"] == 1 and result["media_purged"] == 1
    with sessions() as db:
        assert db.get(PrivateScreenshot, uuid.UUID(identity)).content_ciphertext is None


def test_live_view_approval_cannot_forge_consent_or_stream(foundation):
    client, sessions, root, _, _, _, device = foundation
    body = {
        "device_id": device,
        "request_id": str(uuid.uuid4()),
        "purpose": "Authorized fixture session",
    }
    response = client.post("/api/v1/live-view/sessions", headers=root, json=body)
    assert response.status_code == 201
    identity = response.json()["data"]["id"]
    assert (
        client.post("/api/v1/live-view/sessions", headers=root, json=body).json()["data"]["id"]
        == identity
    )
    assert (
        client.post(
            "/api/v1/live-view/sessions",
            headers=root,
            json={**body, "request_id": str(uuid.uuid4())},
        ).status_code
        == 409
    )
    approved = client.post(f"/api/v1/live-view/sessions/{identity}/approval", headers=root).json()[
        "data"
    ]
    assert (
        approved["operator_approved"]
        and approved["state"] == "pending_consent"
        and approved["endpoint_consent"] == "not_implemented"
    )
    assert (
        client.post(
            f"/api/v1/live-view/sessions/{identity}/consent",
            headers=root,
            json={"consent": "approve"},
        ).status_code
        == 409
    )
    assert (
        client.post(f"/api/v1/live-view/sessions/{identity}/start", headers=root).status_code == 409
    )
    with sessions() as db:
        row = db.get(LiveViewSession, uuid.UUID(identity))
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert (
        client.get(f"/api/v1/live-view/sessions/{identity}", headers=root).json()["data"]["state"]
        == "expired"
    )
    with sessions() as db:
        assert db.get(LiveViewSession, uuid.UUID(identity)).state == "pending_consent"
    assert (
        client.post(f"/api/v1/live-view/sessions/{identity}/approval", headers=root).status_code
        == 409
    )
    assert client.delete(f"/api/v1/live-view/sessions/{identity}", headers=root).status_code == 204
    assert client.delete(f"/api/v1/live-view/sessions/{identity}", headers=root).status_code == 204


def test_productivity_get_does_not_seed_catalog(authenticated):
    from sqlalchemy import delete

    client, sessions, root = authenticated
    with sessions() as db:
        db.execute(delete(ProductivityCategory))
        db.commit()
    response = client.get("/api/v1/productivity/categories", headers=root)
    assert response.status_code == 200 and response.json()["data"] == []
    assert client.get("/api/v1/productivity/rules", headers=root).json()["data"] == []
    assert (
        client.get(f"/api/v1/productivity/resolve/{uuid.uuid4()}", headers=root).status_code == 404
    )
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(ProductivityCategory)) == 0


def test_session_binding_logout_terminates_live_requests_and_access(foundation):
    from auth_helpers import finish_fixture_mfa

    client, sessions, root, _, _, _, device = foundation
    access = grant(client, root, "activity")
    response = client.post(
        "/api/v1/live-view/sessions",
        headers=root,
        json={
            "request_id": str(uuid.uuid4()),
            "device_id": device,
            "purpose": "Isolated logout test",
        },
    )
    identity = response.json()["data"]["id"]
    login = finish_fixture_mfa(
        client,
        client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": "CorrectHorse!2345"}
        ),
    )
    second = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    assert (
        client.get(
            "/api/v1/monitoring/activity",
            headers={**second, "X-Monitoring-Access": access["X-Monitoring-Access"]},
        ).status_code
        == 403
    )
    assert client.post("/api/v1/auth/logout", headers=root).status_code == 204
    assert client.get("/api/v1/monitoring/activity", headers=access).status_code == 401
    effective = client.get(f"/api/v1/live-view/sessions/{identity}", headers=second).json()["data"]
    assert effective["state"] == "ended" and effective["end_reason"] == "requester_session_invalid"


def test_tenant_spoofing_invalid_filters_and_body_limits(foundation):
    client, _, root, _, _, _, device = foundation
    access = grant(client, root, "activity")
    assert (
        client.get(
            "/api/v1/monitoring/activity?tenant_id=another-organization", headers=access
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/monitoring/activity", headers={**access, "X-Tenant-ID": "another-organization"}
        ).status_code
        == 403
    )
    assert (
        send(client, root, {**observation(device), "tenant_id": "another-organization"}).status_code
        == 422
    )
    assert (
        client.get("/api/v1/monitoring/activity?page_size=101", headers=access).status_code == 422
    )
    assert (
        client.get(
            "/api/v1/monitoring/activity?date_from=2026-02-01&date_to=2026-01-01", headers=access
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/monitoring/observations",
            headers={**root, "Content-Type": "application/json"},
            content=b" " * 262145,
        ).status_code
        == 413
    )

    async def chunks():
        yield b" " * 131072
        yield b" " * 131073

    assert (
        client.post(
            "/api/v1/monitoring/observations",
            headers={**root, "Content-Type": "application/json"},
            content=chunks(),
        ).status_code
        == 413
    )


def test_activity_daily_projection_includes_cross_midnight_intervals(foundation):
    client, _, root, _, _, employee, device = foundation
    today = datetime.now(UTC).date()
    midnight = datetime.combine(today, datetime.min.time(), UTC)
    # Use a complete past midnight to avoid a future event if tests run at UTC midnight.
    if datetime.now(UTC) - midnight < timedelta(minutes=2):
        midnight -= timedelta(days=1)
    payload = observation(
        device,
        occurred_at=(midnight - timedelta(seconds=30)).isoformat(),
        ended_at=(midnight + timedelta(seconds=30)).isoformat(),
    )
    assert send(client, root, payload).status_code == 201
    access = grant(client, root, "activity")
    response = client.get(
        f"/api/v1/monitoring/employees/{employee['id']}/activity?date={midnight.date().isoformat()}",
        headers=access,
    )
    assert response.status_code == 200 and len(response.json()["data"]["intervals"]) == 1


def test_classification_snapshot_and_conflicting_overlap_are_not_scores(foundation):
    from app.models.entities import ApplicationIdentity, ProductivityRule

    client, sessions, root, north, _, _, device = foundation
    with sessions() as db:
        category = db.scalar(
            select(ProductivityCategory).where(ProductivityCategory.key == "developer-tools")
        )
        actor = db.scalar(select(User).where(User.is_super_admin.is_(True)))
        db.add(ApplicationIdentity(canonical_name="Fixture Productive", category_id=category.id))
        db.add(
            ProductivityRule(
                category_id=category.id,
                department_id=uuid.UUID(north["id"]),
                classification="productive",
                created_by_user_id=actor.id,
            )
        )
        db.commit()
    a = observation(device, kind="application", state=None, identity="Fixture Productive")
    assert send(client, root, a).status_code == 201
    with sessions() as db:
        db.scalar(select(ProductivityRule)).classification = "unproductive"
        db.commit()
        assert db.scalar(select(Observation)).classification == "productive"
    b = observation(
        device,
        kind="application",
        state=None,
        identity="Fixture Productive",
        occurred_at=a["occurred_at"],
        ended_at=a["ended_at"],
    )
    assert send(client, root, b).status_code == 201
    response = client.get(
        "/api/v1/productivity/analytics", headers=grant(client, root, "productivity")
    ).json()["data"]
    assert response["classification_seconds"] == {"productive": 0, "neutral": 60, "unproductive": 0}
    assert response["matched_observations"] == 2 and response["employee_productivity_score"] is None


def test_media_rejects_invalid_data_and_strips_metadata(foundation):
    from PIL.PngImagePlugin import PngInfo

    client, _, root, _, _, _, device = foundation
    info = PngInfo()
    info.add_text("fixture", "private-fixture-metadata")
    target = io.BytesIO()
    Image.new("RGB", (8, 8)).save(target, format="PNG", pnginfo=info)
    body = {
        "event_id": str(uuid.uuid4()),
        "device_id": device,
        "captured_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
        "image_base64": base64.b64encode(target.getvalue()).decode(),
        "authorization_reason": "Synthetic raster metadata test",
    }
    response = client.post("/api/v1/monitoring/screenshots", headers=root, json=body)
    assert response.status_code == 201
    identity = response.json()["data"]["id"]
    content = client.get(
        f"/api/v1/monitoring/screenshots/{identity}/content",
        headers=grant(client, root, "screenshots", "content", identity),
    )
    assert b"private-fixture-metadata" not in content.content
    bad = client.post(
        "/api/v1/monitoring/screenshots",
        headers=root,
        json={**body, "event_id": str(uuid.uuid4()), "image_base64": "not-image-data"},
    )
    assert bad.status_code == 422 and "not-image-data" not in bad.text


def test_access_grant_cookie_mutation_requires_existing_csrf_headers(foundation):
    from test_browser_sessions import browser_login

    client, _, _, _, _, _, _ = foundation
    login = browser_login(client)
    assert (
        client.post(
            "/api/v1/monitoring/access-grants",
            cookies=login.cookies,
            json={"module": "activity", "reason": "Isolated cookie test"},
        ).status_code
        == 403
    )


def test_fresh_mfa_cannot_cross_department_media_or_attendance_scope(foundation):
    from auth_helpers import finish_fixture_mfa

    client, sessions, root, _, south, employee, device = foundation
    media = upload(client, root, device).json()["data"]["id"]
    entry_body = attendance(employee)
    entry = client.post("/api/v1/attendance/records", headers=root, json=entry_body).json()["data"][
        "id"
    ]
    scoped_user(client, sessions, root, south, username="south-verified")
    with sessions() as db:
        db.scalar(select(User).where(User.username == "south-verified")).two_factor_required = True
        db.commit()
    verified = finish_fixture_mfa(
        client,
        client.post(
            "/api/v1/auth/login",
            json={"username": "south-verified", "password": "Fixture!Password42"},
        ),
    )
    scoped = {"Authorization": "Bearer " + verified.json()["data"]["access_token"]}
    response = client.post(
        "/api/v1/monitoring/access-grants",
        headers=scoped,
        json={
            "module": "screenshots",
            "action": "content",
            "object_id": media,
            "reason": "Isolated cross scope test",
        },
    )
    assert response.status_code == 404
    access = grant(client, scoped, "screenshots")
    assert client.get("/api/v1/monitoring/screenshots", headers=access).json()["data"]["total"] == 0
    assert (
        client.patch(
            f"/api/v1/attendance/records/{entry}",
            headers=scoped,
            json={**entry_body, "expected_revision": 1},
        ).status_code
        == 404
    )


def test_openapi_documents_typed_contracts_and_errors(authenticated):
    client, _, _ = authenticated
    schema = client.get("/openapi.json").json()
    for path in (
        "/api/v1/attendance/records",
        "/api/v1/monitoring/activity",
        "/api/v1/monitoring/usage/directory",
        "/api/v1/monitoring/screenshots",
        "/api/v1/productivity/analytics",
    ):
        response = schema["paths"][path]["get"]["responses"]
        assert "$ref" in response["200"]["content"]["application/json"]["schema"]
        assert response["422"]["content"]["application/json"]["schema"]["$ref"].endswith(
            "/ErrorEnvelope"
        )
    assert (
        "text/csv"
        in schema["paths"]["/api/v1/monitoring/usage/export"]["get"]["responses"]["200"]["content"]
    )


def test_live_request_loses_authorization_after_assignment_change(foundation):
    client, sessions, root, _, _, _, device = foundation
    response = client.post(
        "/api/v1/live-view/sessions",
        headers=root,
        json={
            "request_id": str(uuid.uuid4()),
            "device_id": device,
            "purpose": "Isolated assignment binding",
        },
    )
    identity = response.json()["data"]["id"]
    with sessions() as db:
        db.scalar(select(DeviceAssignment)).unassigned_at = datetime.now(UTC)
        db.commit()
    effective = client.get(f"/api/v1/live-view/sessions/{identity}", headers=root).json()["data"]
    assert effective["state"] == "ended" and effective["end_reason"] == "assignment_changed"
    assert (
        client.post(f"/api/v1/live-view/sessions/{identity}/approval", headers=root).status_code
        == 409
    )


def test_application_identity_normalization_prevents_duplicate_groups(foundation):
    client, _, root, _, _, _, device = foundation
    first = observation(device, kind="application", state=None, identity="  Fixture   EDITOR  ")
    assert send(client, root, first).status_code == 201
    assert (
        send(client, root, {**first, "identity": "fixture editor"}).json()["data"][
            "duplicate_count"
        ]
        == 1
    )
    second = {**first, "event_id": str(uuid.uuid4()), "identity": "Fixture Editor"}
    assert send(client, root, second).status_code == 201
    data = client.get(
        "/api/v1/monitoring/usage/summary", headers=grant(client, root, "usage")
    ).json()["data"]
    assert data["total"] == 1 and data["items"][0]["identity"] == "fixture editor"
