"""Phase 3 writes run exclusively in the isolated API fixtures."""

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from test_department_scope import fixture_department, fixture_device, fixture_employee, fixture_user

from app.core.audit import record_audit
from app.core.config import get_settings
from app.domains.auth.service import absolute_session_deadline
from app.models.entities import (
    AlertEvent,
    AuditLog,
    AuthSession,
    Device,
    OrganizationProfile,
    User,
)


def test_roles_protection_edit_invalidation_assignment_and_delete(authenticated):
    client, sessions, root = authenticated
    built_in = client.get("/api/v1/admin/roles", headers=root).json()["data"][0]
    assert (
        client.put(
            f"/api/v1/governance/roles/{built_in['id']}",
            headers=root,
            json={"name": "Changed", "permission_keys": []},
        ).status_code
        == 409
    )
    response = client.post(
        "/api/v1/governance/roles",
        headers=root,
        json={"name": "Fixture Custom", "permission_keys": ["dashboard:view"]},
    )
    assert response.status_code == 201
    identity = response.json()["data"]["id"]
    user_id, user_headers = fixture_user(
        client, sessions, username="custom-governance", role_name="Fixture Custom"
    )
    assert client.delete(f"/api/v1/governance/roles/{identity}", headers=root).status_code == 409
    edited = client.put(
        f"/api/v1/governance/roles/{identity}",
        headers=root,
        json={"name": "Fixture Custom", "permission_keys": ["dashboard:view", "devices:edit"]},
    )
    assert edited.status_code == 200
    assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 401
    with sessions() as db:
        user = db.get(User, uuid.UUID(user_id))
        assert user.password_change_required
        assert db.scalar(select(AuditLog).where(AuditLog.action == "role.updated"))
    spare = client.post(
        "/api/v1/governance/roles",
        headers=root,
        json={"name": "Disposable Role", "permission_keys": []},
    ).json()["data"]
    assert client.delete(f"/api/v1/governance/roles/{spare['id']}", headers=root).status_code == 204
    assert (
        client.post(
            "/api/v1/governance/roles",
            headers=root,
            json={"name": "super admin", "permission_keys": []},
        ).status_code
        == 409
    )


def test_role_escalation_is_denied(authenticated):
    client, sessions, root = authenticated
    _, headers = fixture_user(
        client, sessions, username="security-governance", role_name="Security Administrator"
    )
    # A non-MFA session is rejected before any mutation, even with role permissions.
    assert (
        client.post(
            "/api/v1/governance/roles",
            headers=headers,
            json={"name": "Escalation", "permission_keys": ["devices:edit"]},
        ).status_code
        == 403
    )
    from fastapi import HTTPException

    from app.domains.admin.router import validate_role_grant
    from app.models.entities import Permission

    with sessions() as db:
        actor = db.scalar(select(User).where(User.username == "security-governance"))
        permission = db.scalar(select(Permission).where(Permission.key == "devices:edit"))
        try:
            validate_role_grant(actor, [permission])
        except HTTPException as error:
            assert error.status_code == 403
        else:
            raise AssertionError("Escalation must be denied")


def test_freshly_verified_role_manager_cannot_grant_unowned_permissions(authenticated):
    from auth_helpers import finish_fixture_mfa

    from app.models.entities import Role

    client, sessions, root = authenticated
    identity, _ = fixture_user(
        client, sessions, username="verified-role-manager", role_name="Security Administrator"
    )
    target, _ = fixture_user(
        client, sessions, username="role-assignment-target", role_name="Auditor / Read Only"
    )
    with sessions() as db:
        db.get(User, uuid.UUID(identity)).two_factor_required = True
        privileged_role = db.scalar(select(Role).where(Role.name == "Administrator")).id
        db.commit()
    verified = finish_fixture_mfa(
        client,
        client.post(
            "/api/v1/auth/login",
            json={"username": "verified-role-manager", "password": "Fixture!Password42"},
        ),
    )
    headers = {"Authorization": "Bearer " + verified.json()["data"]["access_token"]}
    assert (
        client.post(
            "/api/v1/governance/roles",
            headers=headers,
            json={"name": "Escalating Role", "permission_keys": ["devices:edit"]},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/admin/users/{target}",
            headers=headers,
            json={"role_ids": [str(privileged_role)]},
        ).status_code
        == 403
    )
    with sessions() as db:
        assert db.scalar(select(Role).where(Role.name == "Escalating Role")) is None
        assert [role.name for role in db.get(User, uuid.UUID(target)).roles] == [
            "Auditor / Read Only"
        ]


def test_audit_scoped_event_time_metadata_paging_and_redaction(authenticated):
    client, sessions, root = authenticated
    north = fixture_department(client, root, "North")
    south = fixture_department(client, root, "South")
    identity, _ = fixture_user(
        client, sessions, username="audit-scope", role_name="Auditor / Read Only"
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
        "/api/v1/auth/login", json={"username": "audit-scope", "password": "Fixture!Password42"}
    )
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    data = client.get("/api/v1/governance/audit", headers=headers).json()["data"]
    assert data["total"] == 1 and data["items"][0]["target_id"] == north["id"]
    assert not any(row["target_id"] == south["id"] for row in data["items"])
    with sessions() as db:
        record_audit(
            db,
            action="fixture.redaction",
            metadata={
                "token": "synthetic-secret",
                "nested": {"password": "synthetic-secret", "reason": "safe"},
            },
        )
        db.commit()
    result = client.get("/api/v1/governance/audit?q=fixture.redaction", headers=root)
    assert result.status_code == 200 and "synthetic-secret" not in result.text
    assert (
        client.get("/api/v1/governance/audit?page_size=1", headers=root).json()["data"]["total"] > 1
    )
    assert (
        client.get(
            "/api/v1/governance/audit?date_from=2026-10-17&date_to=2026-10-16", headers=root
        ).status_code
        == 422
    )
    assert client.delete("/api/v1/governance/audit", headers=root).status_code == 405


def test_settings_get_is_non_mutating_and_validation_persists(authenticated):
    client, sessions, root = authenticated
    with sessions() as db:
        before = db.scalar(select(func.count()).select_from(OrganizationProfile))
    assert client.get("/api/v1/public/organization").status_code == 200
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(OrganizationProfile)) == before
    assert (
        client.put(
            "/api/v1/settings/organization",
            headers=root,
            json={"name": " ", "timezone": "Asia/Kolkata"},
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/settings/organization",
            headers=root,
            json={"name": "Fixture Org", "timezone": "Invalid/Zone"},
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/settings/organization",
            headers=root,
            json={"name": "Fixture Org", "timezone": "UTC"},
        ).status_code
        == 200
    )
    assert (
        client.get("/api/v1/settings/organization", headers=root).json()["data"]["name"]
        == "Fixture Org"
    )


def test_alert_evaluation_uses_real_fixture_heartbeat_and_preserves_history(authenticated):
    client, sessions, root = authenticated
    department = fixture_department(client, root, "North")
    employee = fixture_employee(client, root, department["id"], "A-01")
    fixture_device(client, root, "ALERT-PC", employee["id"])
    payload = {
        "name": "Offline Fixture",
        "policy_type": "device_status",
        "action": "alert",
        "scope_type": "department",
        "department_id": department["id"],
        "alert_enabled": True,
    }
    assert client.post("/api/v1/policies", headers=root, json=payload).status_code == 201
    assert (
        client.post("/api/v1/governance/alerts/evaluate", headers=root).json()["data"]["created"]
        == 1
    )
    assert (
        client.post("/api/v1/governance/alerts/evaluate", headers=root).json()["data"]["created"]
        == 0
    )
    data = client.get("/api/v1/governance/alerts?status=open&q=Offline", headers=root).json()[
        "data"
    ]
    assert data["total"] == 1 and data["items"][0]["severity"] == "warning"
    identity = data["items"][0]["id"]
    for state in ("acknowledged", "resolved", "resolved"):
        assert (
            client.patch(
                f"/api/v1/governance/alerts/{identity}", headers=root, json={"status": state}
            ).status_code
            == 200
        )
    assert (
        client.patch(
            f"/api/v1/governance/alerts/{identity}", headers=root, json={"status": "acknowledged"}
        ).status_code
        == 409
    )
    assert (
        len(
            client.get(f"/api/v1/governance/alerts/{identity}/history", headers=root).json()["data"]
        )
        == 3
    )
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(AlertEvent)) == 3


def test_reports_csv_scope_dates_pagination_and_formula_safety(authenticated):
    client, sessions, root = authenticated
    with sessions() as db:
        db.add(Device(device_uid="report-fixture", hostname="=SUM(1,2)"))
        db.commit()
    result = client.get("/api/v1/governance/reports?kind=inventory", headers=root).json()["data"]
    assert result["total"] == 1 and "unavailable" in result["notice"]
    exported = client.get("/api/v1/governance/reports?kind=inventory&format=csv", headers=root)
    assert exported.status_code == 200 and exported.headers["cache-control"] == "no-store"
    rows = list(csv.DictReader(io.StringIO(exported.text)))
    assert rows[0]["hostname"].startswith("'=")
    _, headers = fixture_user(
        client, sessions, username="reports-readonly", role_name="Auditor / Read Only"
    )
    assert client.get("/api/v1/governance/reports", headers=headers).json()["data"]["total"] == 0
    assert client.get("/api/v1/governance/reports?format=csv", headers=headers).status_code == 403
    assert (
        client.get("/api/v1/governance/reports?kind=screenshots", headers=root).status_code == 422
    )
    assert (
        client.get("/api/v1/governance/reports?kind=alerts&format=csv", headers=root).text.count(
            "\n"
        )
        == 1
    )


def test_windows_absolute_session_deadline_is_opt_in_and_non_renewable(authenticated, monkeypatch):
    client, sessions, headers = authenticated
    cfg = get_settings()
    monkeypatch.setattr(cfg, "environment", "development")
    monkeypatch.setattr(
        cfg, "database_url", "postgresql+psycopg://lingaasys360_app@127.0.0.1:5432/lingaasys360"
    )
    monkeypatch.setattr(cfg, "windows_local_absolute_sessions", True)
    monkeypatch.setattr("platform.system", lambda: "Windows")
    with sessions() as db:
        user = db.scalar(select(User).where(User.is_super_admin.is_(True)))
        session = db.scalar(select(AuthSession).where(AuthSession.user_id == user.id))
        session.created_at = datetime.now(UTC) - timedelta(hours=4)
        session.last_activity_at = datetime.now(UTC)
        session.expires_at = datetime.now(UTC) + timedelta(hours=12)
        original = session.created_at
        assert absolute_session_deadline(user, session) == original + timedelta(hours=4)
        db.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/activity", headers=headers).status_code == 401
    with sessions() as db:
        assert db.scalar(select(AuthSession)).created_at.replace(tzinfo=UTC) == original
    monkeypatch.setattr(cfg, "environment", "production")
    with sessions() as db:
        assert absolute_session_deadline(user, db.scalar(select(AuthSession))) is None


@pytest.mark.parametrize("privileged,hours", [(False, 8), (True, 4)])
def test_absolute_cap_survives_activity_and_does_not_replace_idle_or_revocation(
    authenticated, monkeypatch, privileged, hours
):
    client, sessions, headers = authenticated
    cfg = get_settings()
    monkeypatch.setattr(cfg, "environment", "development")
    monkeypatch.setattr(
        cfg, "database_url", "postgresql+psycopg://lingaasys360_app@127.0.0.1:5432/lingaasys360"
    )
    monkeypatch.setattr(cfg, "windows_local_absolute_sessions", True)
    monkeypatch.setattr("platform.system", lambda: "Windows")
    if not privileged:
        _, headers = fixture_user(
            client, sessions, username="ordinary-absolute", role_name="Auditor / Read Only"
        )
    with sessions() as db:
        username = "admin" if privileged else "ordinary-absolute"
        user = db.scalar(select(User).where(User.username == username))
        session = db.scalar(
            select(AuthSession).where(
                AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
            )
        )
        session.created_at = datetime.now(UTC) - timedelta(hours=hours) + timedelta(seconds=45)
        session.last_activity_at = datetime.now(UTC)
        session.expires_at = datetime.now(UTC) + timedelta(minutes=30)
        identity = session.id
        created = session.created_at
        db.commit()
    state = client.get("/api/v1/auth/session", headers=headers)
    assert state.status_code == 200 and 0 < state.json()["data"]["remaining_seconds"] <= 45
    assert client.post("/api/v1/auth/activity", headers=headers).status_code == 200
    with sessions() as db:
        session = db.get(AuthSession, identity)
        assert session.created_at.replace(tzinfo=UTC) == created
        user = db.get(User, session.user_id)
        assert absolute_session_deadline(user, session) == created + timedelta(hours=hours)
        session.last_activity_at = datetime.now(UTC) - timedelta(days=1)
        db.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    with sessions() as db:
        session = db.get(AuthSession, identity)
        session.last_activity_at = datetime.now(UTC)
        session.revoked_at = datetime.now(UTC)
        db.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_policy_directory_conflicts_scoping_and_protected_alert_history(authenticated):
    client, sessions, headers = authenticated
    north = fixture_department(client, headers, "North Policy")
    south = fixture_department(client, headers, "South Policy")
    payload = {
        "name": "Offline North",
        "policy_type": "device_status",
        "action": "alert",
        "scope_type": "department",
        "department_id": north["id"],
        "alert_enabled": True,
    }
    response = client.post("/api/v1/policies", headers=headers, json=payload)
    assert response.status_code == 201
    identity = response.json()["data"]["id"]
    assert (
        client.post(
            "/api/v1/policies", headers=headers, json={**payload, "name": "Conflicting North"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/v1/policies",
            headers=headers,
            json={**payload, "name": "Offline South", "department_id": south["id"]},
        ).status_code
        == 201
    )
    data = client.get(
        "/api/v1/policies/directory?q=North%20Policy&scope=department&page_size=1", headers=headers
    ).json()["data"]
    assert data["total"] == 1 and data["items"][0]["id"] == identity
    assert (
        client.put(
            f"/api/v1/policies/{identity}", headers=headers, json={**payload, "is_active": False}
        ).status_code
        == 200
    )
    assert (
        client.get("/api/v1/policies/directory?status=disabled", headers=headers).json()["data"][
            "total"
        ]
        == 1
    )
    assert (
        client.post(
            "/api/v1/policies",
            headers=headers,
            json={**payload, "name": "Invalid Target", "target": "arbitrary"},
        ).status_code
        == 422
    )


def test_governance_pagination_empty_dates_and_alert_authorization(authenticated):
    from app.models.entities import Alert

    client, sessions, headers = authenticated
    with sessions() as db:
        for index in range(23):
            db.add(
                Alert(
                    rule_name=f"Fixture {index:02}",
                    event_summary="Persisted only",
                    severity="warning",
                    occurred_at=datetime.now(UTC),
                )
            )
        db.commit()
        identity = db.scalar(select(Alert.id))
    data = client.get(
        "/api/v1/governance/alerts?page=2&page_size=20&severity=warning", headers=headers
    ).json()["data"]
    assert data["total"] == 23 and len(data["items"]) == 3
    assert (
        client.get("/api/v1/governance/reports?kind=alerts&page=2", headers=headers).json()["data"][
            "total"
        ]
        == 23
    )
    assert (
        client.get("/api/v1/governance/alerts?date_from=2099-01-01", headers=headers).json()[
            "data"
        ]["total"]
        == 0
    )
    assert (
        client.get(
            "/api/v1/governance/alerts?date_from=2026-02-01&date_to=2026-01-01", headers=headers
        ).status_code
        == 422
    )
    _, scoped = fixture_user(
        client, sessions, username="alerts-scoped", role_name="Auditor / Read Only"
    )
    assert (
        client.get(f"/api/v1/governance/alerts/{identity}/history", headers=scoped).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/governance/alerts/{identity}", headers=scoped, json={"status": "resolved"}
        ).status_code
        == 403
    )
