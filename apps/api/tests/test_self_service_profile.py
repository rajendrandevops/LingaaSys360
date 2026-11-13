"""Browser account editing uses real authentication and isolated fixture databases."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.domains.auth import profile
from app.domains.auth.schemas import ProfileUpdateRequest
from app.domains.auth.service import create_pending_authentication
from app.models.entities import AuditLog, AuthSession, RecoveryCode, TotpEnrollment, User

PASSWORD = "CorrectHorse!2345"
CHANGE = {"username": "new-admin", "display_name": "Super Admin", "current_password": PASSWORD}


def test_profile_requires_authentication(api):
    assert api[0].patch("/api/v1/auth/profile", json=CHANGE).status_code == 401


def test_agent_credential_and_device_survive_profile_rename(authenticated):
    from test_agent_protocol import (
        agent_headers,
        consume_enrollment,
        create_enrollment_token,
        heartbeat_payload,
    )

    client, _, headers = authenticated
    enrolled = consume_enrollment(client, create_enrollment_token(client, headers))
    assert client.patch("/api/v1/auth/profile", headers=headers, json=CHANGE).status_code == 200
    heartbeat = client.post(
        "/api/v1/agent/heartbeat",
        headers=agent_headers(enrolled["agent_credential"]),
        json=heartbeat_payload(),
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json()["data"]["device_id"] == enrolled["device_id"]


def test_display_name_persists_without_revoking_session(authenticated):
    client, sessions, headers = authenticated
    with sessions() as db:
        user = db.scalar(select(User))
        identity, original_hash, generation = user.id, user.password_hash, user.security_generation
        db.scalar(select(AuthSession)).created_at = datetime.now(UTC) - timedelta(minutes=6)
        db.commit()
    result = client.patch(
        "/api/v1/auth/profile",
        headers=headers,
        json={"username": "admin", "display_name": " Super Admin "},
    )
    assert result.status_code == 200
    assert result.json()["data"]["sessions_revoked"] is False
    assert result.json()["data"]["user"]["display_name"] == "Super Admin"
    with sessions() as db:
        user = db.get(User, identity)
        assert user.username == "admin" and user.display_name == "Super Admin"
        assert user.password_hash == original_hash and user.security_generation == generation
        assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.profile_updated"))
    assert (
        client.get("/api/v1/auth/me", headers=headers).json()["data"]["display_name"]
        == "Super Admin"
    )


def test_username_change_is_atomic_preserves_mfa_and_revokes_all_sessions(authenticated, caplog):
    client, sessions, headers = authenticated
    with sessions() as db:
        user = db.scalar(select(User))
        identity, password_hash = user.id, user.password_hash
        role_ids = [role.id for role in user.roles]
        enrollment = db.scalar(select(TotpEnrollment))
        factor = (enrollment.id, enrollment.secret_ciphertext, enrollment.verified_at)
        recovery = {
            (row.id, row.code_hash, row.used_at) for row in db.scalars(select(RecoveryCode))
        }
        create_pending_authentication(
            db,
            user,
            required_action="second_factor",
            method="totp",
            source_ip=None,
            user_agent=None,
        )
        db.commit()
    result = client.patch("/api/v1/auth/profile", headers=headers, json=CHANGE)
    assert result.status_code == 200 and result.json()["data"]["sessions_revoked"]
    assert "Max-Age=0" in result.headers["set-cookie"]
    assert result.headers["cache-control"] == "no-store"
    with sessions() as db:
        user = db.get(User, identity)
        assert user.username == "new-admin" and user.display_name == "Super Admin"
        assert user.password_hash == password_hash and [role.id for role in user.roles] == role_ids
        assert user.is_super_admin and user.two_factor_required
        assert db.scalar(select(func.count()).select_from(User)) == 1
        enrollment = db.scalar(select(TotpEnrollment))
        assert (enrollment.id, enrollment.secret_ciphertext, enrollment.verified_at) == factor
        assert {
            (row.id, row.code_hash, row.used_at) for row in db.scalars(select(RecoveryCode))
        } == recovery
        assert all(row.revoked_at for row in db.scalars(select(AuthSession)))
        event = db.scalar(select(AuditLog).where(AuditLog.action == "auth.profile_updated"))
        assert event.actor_user_id == identity and event.target_id == str(identity)
        assert set(event.metadata_json["changes"]) == {"username", "display_name"}
        assert PASSWORD not in str(event.metadata_json) and PASSWORD not in caplog.text
        assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.bootstrap_completed"))
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
        ).status_code
        == 401
    )
    login = client.post("/api/v1/auth/login", json={"username": "new-admin", "password": PASSWORD})
    assert login.json()["data"]["authentication_state"] == "second_factor_required"


@pytest.mark.parametrize("password", [None, "incorrect"])
def test_username_requires_current_password(authenticated, password):
    client, sessions, headers = authenticated
    result = client.patch(
        "/api/v1/auth/profile", headers=headers, json={**CHANGE, "current_password": password}
    )
    assert result.status_code == 400
    with sessions() as db:
        assert db.scalar(select(User)).username == "admin"
        assert db.scalar(select(AuthSession)).verification_attempt_count == 1
        assert not db.scalar(select(AuditLog).where(AuditLog.action == "auth.profile_updated"))


def test_password_confirmation_attempts_are_bounded(authenticated):
    client, sessions, headers = authenticated
    for _ in range(5):
        assert (
            client.patch(
                "/api/v1/auth/profile",
                headers=headers,
                json={**CHANGE, "current_password": "incorrect"},
            ).status_code
            == 400
        )
    assert client.patch("/api/v1/auth/profile", headers=headers, json=CHANGE).status_code == 401
    with sessions() as db:
        assert db.scalar(select(User)).username == "admin"
        assert db.scalar(select(User)).locked_until is None


def test_username_requires_recent_mfa(authenticated):
    client, sessions, headers = authenticated
    with sessions() as db:
        db.scalar(select(AuthSession)).created_at = datetime.now(UTC) - timedelta(minutes=6)
        db.commit()
    result = client.patch("/api/v1/auth/profile", headers=headers, json=CHANGE)
    assert result.status_code == 403 and result.json()["error"]["code"] == "fresh_mfa_required"


@pytest.mark.parametrize("state", ["inactive", "deleted", "locked", "password_only"])
def test_profile_rejects_invalid_account_or_session(authenticated, state):
    client, sessions, headers = authenticated
    with sessions() as db:
        user = db.scalar(select(User))
        if state == "inactive":
            user.is_active = False
        elif state == "deleted":
            user.deleted_at = datetime.now(UTC)
        elif state == "locked":
            user.locked_until = datetime.now(UTC) + timedelta(minutes=5)
        else:
            db.scalar(select(AuthSession)).authentication_strength = "password"
        db.commit()
    assert client.patch("/api/v1/auth/profile", headers=headers, json=CHANGE).status_code == 401


@pytest.mark.parametrize("deleted", [False, True])
def test_username_collision_is_case_insensitive_and_preserves_both_fields(authenticated, deleted):
    client, sessions, headers = authenticated
    with sessions() as db:
        db.add(
            User(
                username="NEW-ADMIN",
                display_name="Other User",
                password_hash="unused",
                deleted_at=datetime.now(UTC) if deleted else None,
            )
        )
        original_display = db.scalar(select(User).where(User.username == "admin")).display_name
        db.commit()
    assert client.patch("/api/v1/auth/profile", headers=headers, json=CHANGE).status_code == 409
    with sessions() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        assert user.display_name == original_display
        assert db.scalar(select(AuthSession)).revoked_at is None


@pytest.mark.parametrize(
    "updates",
    [
        {"username": "ab"},
        {"username": "a b"},
        {"username": "<admin>"},
        {"username": "a@b.com"},
        {"username": "a" * 81},
        {"display_name": "  "},
        {"display_name": "x" * 121},
        {"user_id": "someone-else"},
        {"is_super_admin": False},
        {"role_ids": []},
    ],
)
def test_profile_validates_fields_without_echoing_password(authenticated, updates):
    client, _, headers = authenticated
    response = client.patch("/api/v1/auth/profile", headers=headers, json={**CHANGE, **updates})
    assert response.status_code == 422
    assert PASSWORD not in response.text


def test_optional_mfa_account_can_change_own_username_with_recent_password(optional_authenticated):
    client, _, headers = optional_authenticated
    result = client.patch("/api/v1/auth/profile", headers=headers, json=CHANGE)
    assert result.status_code == 200 and result.json()["data"]["sessions_revoked"]
    assert not result.json()["data"]["user"]["is_super_admin"]


def test_cookie_profile_mutations_keep_csrf_protection(authenticated):
    from auth_helpers import finish_fixture_mfa

    client, _, _ = authenticated
    browser = {"Origin": "http://127.0.0.1:5173", "X-LingaaSys-Request": "browser"}
    login = client.post(
        "/api/v1/auth/login", headers=browser, json={"username": "admin", "password": PASSWORD}
    )
    login = finish_fixture_mfa(client, login, browser)
    assert (
        client.patch("/api/v1/auth/profile", cookies=login.cookies, json=CHANGE).status_code == 403
    )
    result = client.patch(
        "/api/v1/auth/profile", headers=browser, cookies=login.cookies, json=CHANGE
    )
    assert result.status_code == 200
    assert client.get("/api/v1/auth/me", cookies=login.cookies).status_code == 401


@pytest.mark.parametrize("failure", ["audit", "concurrent_unique"])
def test_profile_failure_rolls_back_names_audit_and_revocation(authenticated, monkeypatch, failure):
    _, sessions, headers = authenticated
    with sessions() as db:
        original_display = db.scalar(select(User)).display_name

    def fail(*args, **kwargs):
        if failure == "concurrent_unique":
            raise IntegrityError("fixture conflict", {}, Exception("duplicate fixture username"))
        raise RuntimeError("fixture audit unavailable")

    monkeypatch.setattr(profile, "record_audit", fail)
    with pytest.raises((RuntimeError, IntegrityError)), sessions() as db, db.begin():
        user = db.scalar(select(User))
        session = db.scalar(select(AuthSession))
        profile.update_own_profile(db, user, session, ProfileUpdateRequest(**CHANGE), None)
    with sessions() as db:
        assert db.scalar(select(User)).username == "admin"
        assert db.scalar(select(User)).display_name == original_display
        assert db.scalar(select(AuthSession)).revoked_at is None
        assert not db.scalar(select(AuditLog).where(AuditLog.action == "auth.profile_updated"))
