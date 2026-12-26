import json
import smtplib
import ssl
import uuid
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from app.cli.reset_super_admin_2fa import RecoveryError, reset_bootstrap_super_admin_two_factor
from app.core.config import get_settings
from app.core.security import hash_password, hash_token, protect_secret, reveal_secret
from app.domains.auth.service import _totp_code, create_pending_authentication
from app.domains.notifications.service import (
    EffectiveSmtpConfiguration,
    SmtpTlsPinningError,
    send_smtp_message,
    server_smtp_configuration,
)
from app.models.entities import (
    AuditLog,
    AuthSession,
    NotificationConfiguration,
    PendingAuthentication,
    Permission,
    RecoveryCode,
    Role,
    SystemSetting,
    TotpEnrollment,
    User,
)


def test_admin_user_without_email_has_audit_username(authenticated):
    client, _, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "no-email-auditor",
            "display_name": "No Email Auditor",
            "temporary_password": "Valid!Password42",
            "role_ids": [viewer["id"]],
            "two_factor_required": True,
        },
    )
    assert created.status_code == 201
    assert created.json()["data"]["email"] is None
    assert created.json()["data"]["two_factor_required"] is True

    events = client.get("/api/v1/admin/audit", headers=headers)
    assert events.status_code == 200
    event = next(item for item in events.json()["data"] if item["action"] == "user.created")
    assert event["actor_user_id"]
    assert event["actor_username"]


@pytest.fixture(autouse=True)
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def configure_server_smtp(monkeypatch, *, password="<server-smtp-secret>", tls_mode="system"):
    values = {
        "LINGAASYS_SMTP_HOST": "mail.example.com",
        "LINGAASYS_SMTP_PORT": "587",
        "LINGAASYS_SMTP_USERNAME": "notifications@example.com",
        "LINGAASYS_SMTP_PASSWORD": password,
        "LINGAASYS_SMTP_FROM_EMAIL": "notifications@example.com",
        "LINGAASYS_SMTP_FROM_NAME": "LingaaSys360",
        "LINGAASYS_SMTP_SECURITY_MODE": "starttls",
        "LINGAASYS_SMTP_TIMEOUT_SECONDS": "10",
        "LINGAASYS_SMTP_TLS_MODE": tls_mode,
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    return password


def configure_server_smtp_ca(monkeypatch, ca_file="/etc/ssl/certs/company-zimbra-ca.pem"):
    configure_server_smtp(monkeypatch, tls_mode="custom_ca")
    monkeypatch.setenv("LINGAASYS_SMTP_CA_FILE", ca_file)
    get_settings.cache_clear()
    return ca_file


def configure_server_smtp_pin(monkeypatch, certificate: bytes = b"peer-certificate"):
    configure_server_smtp(monkeypatch, tls_mode="pinned")
    fingerprint = sha256(certificate).hexdigest()
    colon_fingerprint = ":".join(
        fingerprint[index : index + 2].upper() for index in range(0, len(fingerprint), 2)
    )
    monkeypatch.setenv("LINGAASYS_SMTP_CERT_SHA256", colon_fingerprint)
    get_settings.cache_clear()
    return certificate, colon_fingerprint


def assert_secret_absent(payload, secret):
    assert secret not in json.dumps(payload)


def enroll_totp(client, session_factory, headers):
    started = client.post("/api/v1/auth/totp/start", headers=headers)
    assert started.status_code == 200
    with session_factory() as db:
        enrollment = db.query(TotpEnrollment).one()
        secret = reveal_secret(enrollment.pending_secret_ciphertext or enrollment.secret_ciphertext)
    code = _totp_code(secret, int(__import__("time").time() // 30))
    verified = client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": code})
    assert verified.status_code == 200
    return secret


def secret_from_otpauth_uri(uri: str) -> str:
    values = parse_qs(urlparse(uri).query)
    return values["secret"][0]


def test_login_requires_totp_before_new_session(authenticated):
    client, session_factory, headers = authenticated
    secret = enroll_totp(client, session_factory, headers)
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204

    primary = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "CorrectHorse!2345"},
    )
    assert primary.status_code == 200
    data = primary.json()["data"]
    assert data["authentication_state"] == "second_factor_required"
    assert data["access_token"] is None
    assert data["pending_token"]
    assert client.get("/api/v1/departments").status_code == 401

    code = _totp_code(secret, int(__import__("time").time() // 30) + 1)
    completed = client.post(
        "/api/v1/auth/challenge/verify",
        json={"pending_token": data["pending_token"], "code": code},
    )
    assert completed.status_code == 200
    access_token = completed.json()["data"]["access_token"]
    assert access_token
    assert (
        client.get(
            "/api/v1/departments",
            headers={"Authorization": f"Bearer {access_token}"},
        ).status_code
        == 200
    )

    reused = client.post(
        "/api/v1/auth/challenge/verify",
        json={"pending_token": data["pending_token"], "code": code},
    )
    assert reused.status_code == 401


def test_user_lifecycle_password_change_and_final_admin_guard(authenticated):
    client, _, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "auditor",
            "display_name": "Audit User",
            "email": "auditor@example.com",
            "temporary_password": "Initial!SecurePassphrase47",
            "role_ids": [viewer["id"]],
            "two_factor_required": True,
        },
    )
    assert created.status_code == 201
    user = created.json()["data"]
    assert user["account_status"] == "password_change_required"

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "auditor", "password": "Initial!SecurePassphrase47"},
    ).json()["data"]
    assert login["authentication_state"] == "password_change_required"
    changed = client.post(
        "/api/v1/auth/challenge/password",
        json={
            "pending_token": login["pending_token"],
            "new_password": "Longer!SecurePassphrase82",
            "confirm_password": "Longer!SecurePassphrase82",
        },
    )
    assert changed.status_code == 200
    assert changed.json()["data"]["authentication_state"] == "two_factor_enrollment_required"
    assert changed.json()["data"]["access_token"] is None

    current_admin = client.get("/api/v1/auth/me", headers=headers).json()["data"]
    blocked = client.patch(
        f"/api/v1/admin/users/{current_admin['id']}",
        headers=headers,
        json={"is_active": False},
    )
    assert blocked.status_code == 409


def test_server_rbac_is_authoritative(api):
    client, session_factory = api
    with session_factory() as db:
        dashboard = Permission(key="dashboard:view", description="View dashboard")
        role = Role(name="Dashboard Only", permissions=[dashboard])
        user = User(
            username="limited",
            display_name="Limited User",
            email="limited@example.com",
            password_hash=hash_password("Limited!LongPassphrase77"),
            roles=[role],
        )
        db.add(user)
        db.commit()
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "limited", "password": "Limited!LongPassphrase77"},
    )
    token = login.json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/monitoring/summary", headers=headers).status_code == 200
    assert client.get("/api/v1/departments", headers=headers).status_code == 403
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 403


def test_branding_and_department_policy_persist(authenticated):
    client, session_factory, headers = authenticated
    department = client.post(
        "/api/v1/departments",
        headers=headers,
        json={"name": "Security", "code": "SEC"},
    ).json()["data"]
    import io

    from PIL import Image

    encoded = io.BytesIO()
    Image.new("RGB", (16, 16), (20, 80, 140)).save(encoded, format="PNG")
    logo = encoded.getvalue()
    uploaded = client.post(
        "/api/v1/settings/organization/logo",
        headers=headers,
        files={"image": ("brand.png", logo, "image/png")},
    )
    assert uploaded.status_code == 200
    assert client.get("/api/v1/public/organization/logo").content == logo

    policy = client.post(
        "/api/v1/policies",
        headers=headers,
        json={
            "name": "Security training domains",
            "description": "Department-scoped visibility rule",
            "policy_type": "domain",
            "target": "training.example",
            "action": "monitor",
            "scope_type": "department",
            "department_id": department["id"],
            "alert_enabled": True,
            "notification_enabled": False,
            "is_active": True,
        },
    )
    assert policy.status_code == 201
    assert policy.json()["data"]["department_name"] == "Security"
    with session_factory() as db:
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert "settings.branding_updated" in actions
        assert "policy.created" in actions


def test_totp_reenrollment_preserves_verified_factor_until_replacement(authenticated):
    client, session_factory, headers = authenticated
    original = enroll_totp(client, session_factory, headers)
    restarted = client.post("/api/v1/auth/totp/start", headers=headers)
    assert restarted.status_code == 200
    with session_factory() as db:
        enrollment = db.query(TotpEnrollment).one()
        assert reveal_secret(enrollment.secret_ciphertext) == original
        assert enrollment.pending_secret_ciphertext is not None
        assert enrollment.verified_at is not None
    assert (
        client.get("/api/v1/auth/totp/status", headers=headers).json()["data"]["status"]
        == "enabled"
    )


def test_totp_pending_status_does_not_leak_provisioning_uri(optional_authenticated):
    client, _, headers = optional_authenticated
    started = client.post("/api/v1/auth/totp/start", headers=headers)
    assert started.status_code == 200
    setup = started.json()["data"]
    assert setup["status"] == "verification_required"
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    assert secret_from_otpauth_uri(setup["otpauth_uri"])

    pending = client.get("/api/v1/auth/totp/status", headers=headers)
    assert pending.status_code == 200
    data = pending.json()["data"]
    assert data == {"status": "verification_required", "verified_at": None}
    serialized = json.dumps(data)
    assert "otpauth" not in serialized
    assert "secret" not in serialized.lower()
    assert secret_from_otpauth_uri(setup["otpauth_uri"]) not in serialized


def test_totp_restart_replaces_stale_pending_enrollment(optional_authenticated):
    client, session_factory, headers = optional_authenticated
    first = client.post("/api/v1/auth/totp/start", headers=headers).json()["data"]
    first_secret = secret_from_otpauth_uri(first["otpauth_uri"])
    assert client.get("/api/v1/auth/totp/status", headers=headers).json()["data"]["status"] == "verification_required"

    restarted = client.post("/api/v1/auth/totp/start", headers=headers).json()["data"]
    restarted_secret = secret_from_otpauth_uri(restarted["otpauth_uri"])
    assert restarted_secret != first_secret

    old_code = _totp_code(first_secret, int(__import__("time").time() // 30))
    rejected = client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": old_code})
    assert rejected.status_code == 400

    new_code = _totp_code(restarted_secret, int(__import__("time").time() // 30))
    verified = client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": new_code})
    assert verified.status_code == 200
    with session_factory() as db:
        enrollment = db.query(TotpEnrollment).one()
        assert reveal_secret(enrollment.secret_ciphertext) == restarted_secret


def test_totp_cancel_pending_setup_invalidates_unverified_secret(optional_authenticated):
    client, session_factory, headers = optional_authenticated
    started = client.post("/api/v1/auth/totp/start", headers=headers).json()["data"]
    secret = secret_from_otpauth_uri(started["otpauth_uri"])
    cancel = client.post("/api/v1/auth/totp/cancel", headers=headers)
    assert cancel.status_code == 200
    assert cancel.json()["data"]["status"] == "not_configured"
    assert client.get("/api/v1/auth/totp/status", headers=headers).json()["data"]["status"] == "not_configured"

    old_code = _totp_code(secret, int(__import__("time").time() // 30))
    rejected = client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": old_code})
    assert rejected.status_code == 409
    with session_factory() as db:
        enrollment = db.query(TotpEnrollment).one()
        assert enrollment.disabled_at is not None
        assert enrollment.verified_at is None


def test_totp_cancel_replacement_preserves_active_enrollment(optional_authenticated):
    client, session_factory, headers = optional_authenticated
    active_secret = enroll_totp(client, session_factory, headers)
    replacement = client.post("/api/v1/auth/totp/start", headers=headers).json()["data"]
    replacement_secret = secret_from_otpauth_uri(replacement["otpauth_uri"])
    assert replacement_secret != active_secret

    canceled = client.post("/api/v1/auth/totp/cancel", headers=headers)
    assert canceled.status_code == 200
    assert canceled.json()["data"]["status"] == "enabled"
    status_response = client.get("/api/v1/auth/totp/status", headers=headers).json()["data"]
    assert status_response["status"] == "enabled"

    replacement_code = _totp_code(replacement_secret, int(__import__("time").time() // 30))
    assert (
        client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": replacement_code}).status_code
        == 409
    )
    active_code = _totp_code(active_secret, int(__import__("time").time() // 30) + 1)
    assert client.post("/api/v1/auth/totp/disable", headers=headers, json={"code": active_code}).status_code == 200


def test_totp_reenrollment_preserves_recovery_codes_until_verified(optional_authenticated):
    client, session_factory, headers = optional_authenticated
    started = client.post("/api/v1/auth/totp/start", headers=headers).json()["data"]
    with session_factory() as db:
        enrollment = db.query(TotpEnrollment).one()
        original_secret = reveal_secret(enrollment.secret_ciphertext)
    verified = client.post(
        "/api/v1/auth/totp/verify",
        headers=headers,
        json={"code": _totp_code(original_secret, int(__import__("time").time() // 30))},
    )
    assert started["status"] == "verification_required"
    assert verified.status_code == 200
    old_codes = verified.json()["data"]["recovery_codes"]
    old_hashes = {hash_token(code.upper()) for code in old_codes}

    restarted = client.post("/api/v1/auth/totp/start", headers=headers)
    assert restarted.status_code == 200
    with session_factory() as db:
        assert db.query(RecoveryCode).filter(RecoveryCode.code_hash.in_(old_hashes)).count() == 10

    failed = client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": "000000"})
    assert failed.status_code == 400
    with session_factory() as db:
        assert db.query(RecoveryCode).filter(RecoveryCode.code_hash.in_(old_hashes)).count() == 10
        token, _ = create_pending_authentication(
            db,
            db.scalar(select(User).where(User.username == "admin")),
            required_action="second_factor",
            method="totp",
            source_ip=None,
            user_agent=None,
        )
    assert (
        client.post(
            "/api/v1/auth/challenge/verify",
            json={"pending_token": token, "code": old_codes[0]},
        ).status_code
        == 200
    )

    with session_factory() as db:
        enrollment = db.query(TotpEnrollment).one()
        replacement_secret = reveal_secret(enrollment.pending_secret_ciphertext)
    replaced = client.post(
        "/api/v1/auth/totp/verify",
        headers=headers,
        json={"code": _totp_code(replacement_secret, int(__import__("time").time() // 30))},
    )
    assert replaced.status_code == 200
    new_codes = replaced.json()["data"]["recovery_codes"]
    assert set(new_codes).isdisjoint(old_codes)
    with session_factory() as db:
        assert db.query(RecoveryCode).filter(RecoveryCode.code_hash.in_(old_hashes)).count() == 0
        token, _ = create_pending_authentication(
            db,
            db.scalar(select(User).where(User.username == "admin")),
            required_action="second_factor",
            method="totp",
            source_ip=None,
            user_agent=None,
        )
    assert (
        client.post(
            "/api/v1/auth/challenge/verify",
            json={"pending_token": token, "code": new_codes[0]},
        ).status_code
        == 200
    )
    with session_factory() as db:
        token, _ = create_pending_authentication(
            db,
            db.scalar(select(User).where(User.username == "admin")),
            required_action="second_factor",
            method="totp",
            source_ip=None,
            user_agent=None,
        )
    assert (
        client.post(
            "/api/v1/auth/challenge/verify",
            json={"pending_token": token, "code": new_codes[0]},
        ).status_code
        == 400
    )


def test_smtp_secret_is_encrypted_masked_and_retest_is_required(authenticated):
    client, session_factory, headers = authenticated
    password = "Local-SMTP-Secret-Only"
    saved = client.put(
        "/api/v1/settings/notifications/email",
        headers=headers,
        json={
            "host": "zimbra.example.test",
            "port": 587,
            "security_mode": "starttls",
            "sender_address": "no-reply@example.com",
            "sender_display_name": "LingaaSys360",
            "auth_username": "smtp-user",
            "password": password,
            "test_recipient": "admin@example.com",
            "timeout_seconds": 10,
            "is_enabled": True,
        },
    )
    assert saved.status_code == 200
    data = saved.json()["data"]
    assert data["password_configured"] is True
    assert data["is_enabled"] is False
    assert "password" not in data
    with session_factory() as db:
        configuration = db.query(NotificationConfiguration).one()
        assert configuration.password_ciphertext != password.encode()
        assert configuration.test_status == "not_tested"


def test_smtp_can_change_when_no_active_email_otp_users(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        db.add(
            NotificationConfiguration(
                provider="smtp",
                host="smtp.example.test",
                port=587,
                security_mode="starttls",
                sender_address="no-reply@example.com",
                test_recipient="admin@example.com",
                test_status="passed",
                is_enabled=True,
            )
        )
        db.commit()

    changed = client.put(
        "/api/v1/settings/notifications/email",
        headers=headers,
        json={
            "host": "smtp2.example.test",
            "port": 587,
            "security_mode": "starttls",
            "sender_address": "no-reply@example.com",
            "sender_display_name": "LingaaSys360",
            "auth_username": None,
            "password": None,
            "test_recipient": "admin@example.com",
            "timeout_seconds": 10,
            "is_enabled": True,
        },
    )
    assert changed.status_code == 200
    data = changed.json()["data"]
    assert data["host"] == "smtp2.example.test"
    assert data["test_status"] == "not_tested"
    assert data["is_enabled"] is False
    assert "password" not in data


def test_smtp_disable_rejected_when_active_email_otp_user_depends_on_it(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        db.add_all(
            [
                User(
                    username="email-dependent",
                    display_name="Email Dependent",
                    email="email-dependent@example.com",
                    password_hash=hash_password("Email!DependentPassphrase88"),
                    two_factor_required=True,
                    two_factor_method="email",
                ),
                NotificationConfiguration(
                    provider="smtp",
                    host="smtp.example.test",
                    port=587,
                    security_mode="starttls",
                    sender_address="no-reply@example.com",
                    test_recipient="admin@example.com",
                    test_status="passed",
                    is_enabled=True,
                ),
            ]
        )
        db.commit()

    rejected = client.put(
        "/api/v1/settings/notifications/email",
        headers=headers,
        json={
            "host": "smtp.example.test",
            "port": 587,
            "security_mode": "starttls",
            "sender_address": "no-reply@example.com",
            "sender_display_name": "LingaaSys360",
            "auth_username": None,
            "password": None,
            "test_recipient": "admin@example.com",
            "timeout_seconds": 10,
            "is_enabled": False,
        },
    )
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "active_email_otp_users"
    with session_factory() as db:
        configuration = db.query(NotificationConfiguration).one()
        assert configuration.is_enabled is True
        assert configuration.test_status == "passed"
        assert db.scalar(
            select(AuditLog).where(AuditLog.action == "settings.notification_update_rejected")
        )


def test_smtp_transport_change_rejected_when_active_email_otp_user_depends_on_it(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        db.add_all(
            [
                User(
                    username="email-dependent",
                    display_name="Email Dependent",
                    email="email-dependent@example.com",
                    password_hash=hash_password("Email!DependentPassphrase88"),
                    two_factor_required=True,
                    two_factor_method="email",
                ),
                NotificationConfiguration(
                    provider="smtp",
                    host="smtp.example.test",
                    port=587,
                    security_mode="starttls",
                    sender_address="no-reply@example.com",
                    test_recipient="admin@example.com",
                    test_status="passed",
                    is_enabled=True,
                ),
            ]
        )
        db.commit()

    rejected = client.put(
        "/api/v1/settings/notifications/email",
        headers=headers,
        json={
            "host": "smtp2.example.test",
            "port": 587,
            "security_mode": "starttls",
            "sender_address": "no-reply@example.com",
            "sender_display_name": "LingaaSys360",
            "auth_username": None,
            "password": None,
            "test_recipient": "admin@example.com",
            "timeout_seconds": 10,
            "is_enabled": True,
        },
    )
    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "active_email_otp_users"
    with session_factory() as db:
        configuration = db.query(NotificationConfiguration).one()
        assert configuration.host == "smtp.example.test"
        assert configuration.is_enabled is True
        assert configuration.test_status == "passed"


def test_server_smtp_configuration_is_recognized(authenticated, monkeypatch):
    client, _, headers = authenticated
    secret = configure_server_smtp(monkeypatch)
    response = client.get("/api/v1/settings/notifications/email", headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["configured"] is True
    assert data["source"] == "server"
    assert data["host"] == "mail.example.com"
    assert data["port"] == 587
    assert data["security_mode"] == "starttls"
    assert data["sender_address"] == "notifications@example.com"
    assert data["authentication_configured"] is True
    assert data["password_configured"] is True
    assert "auth_username" not in data
    assert "password" not in data
    assert_secret_absent(response.json(), secret)


def test_server_smtp_takes_precedence_over_database_smtp(authenticated, monkeypatch):
    client, session_factory, headers = authenticated
    configure_server_smtp(monkeypatch)
    with session_factory() as db:
        db.add(
            NotificationConfiguration(
                provider="smtp",
                host="database-smtp.example.test",
                port=587,
                security_mode="starttls",
                sender_address="db-no-reply@example.com",
                test_recipient="admin@example.com",
                test_status="passed",
                is_enabled=True,
            )
        )
        db.commit()
    data = client.get("/api/v1/settings/notifications/email", headers=headers).json()["data"]
    assert data["source"] == "server"
    assert data["host"] == "mail.example.com"


def test_missing_server_smtp_falls_back_to_database_configuration(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        db.add(
            NotificationConfiguration(
                provider="smtp",
                host="database-smtp.example.test",
                port=587,
                security_mode="starttls",
                sender_address="db-no-reply@example.com",
                test_recipient="admin@example.com",
                test_status="passed",
                is_enabled=True,
            )
        )
        db.commit()
    data = client.get("/api/v1/settings/notifications/email", headers=headers).json()["data"]
    assert data["source"] == "database"
    assert data["host"] == "database-smtp.example.test"


def test_incomplete_server_smtp_does_not_expose_secret(authenticated, monkeypatch):
    client, _, headers = authenticated
    secret = "<incomplete-server-smtp-secret>"
    monkeypatch.setenv("LINGAASYS_SMTP_HOST", "mail.example.com")
    monkeypatch.setenv("LINGAASYS_SMTP_PASSWORD", secret)
    get_settings.cache_clear()
    response = client.get("/api/v1/settings/notifications/email", headers=headers)
    assert response.status_code == 200
    assert response.json()["data"]["configured"] is False
    assert response.json()["data"]["source"] == "database"
    assert "auth_username" not in response.json()["data"]
    assert_secret_absent(response.json(), secret)


def test_test_email_uses_server_smtp_and_supplied_recipient(authenticated, monkeypatch):
    client, _, headers = authenticated
    configure_server_smtp(monkeypatch)
    delivered = {}

    def fake_send(configuration, *, recipient, subject, body):
        delivered["source"] = configuration.source
        delivered["host"] = configuration.host
        delivered["recipient"] = recipient
        delivered["subject"] = subject

    monkeypatch.setattr("app.domains.settings.router.send_smtp_message", fake_send)
    response = client.post(
        "/api/v1/settings/notifications/email/test",
        headers=headers,
        json={"test_recipient": "owner@example.com"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["source"] == "server"
    assert delivered == {
        "source": "server",
        "host": "mail.example.com",
        "recipient": "owner@example.com",
        "subject": "LingaaSys360 email configuration test",
    }


def test_database_smtp_test_still_uses_saved_recipient(authenticated, monkeypatch):
    client, session_factory, headers = authenticated
    delivered = {}

    def fake_send(configuration, *, recipient, subject, body):
        delivered["source"] = configuration.source
        delivered["host"] = configuration.host
        delivered["recipient"] = recipient

    monkeypatch.setattr("app.domains.settings.router.send_smtp_message", fake_send)
    with session_factory() as db:
        db.add(
            NotificationConfiguration(
                provider="smtp",
                host="database-smtp.example.test",
                port=587,
                security_mode="starttls",
                sender_address="db-no-reply@example.com",
                test_recipient="admin@example.com",
                test_status="not_tested",
                is_enabled=False,
            )
        )
        db.commit()
    response = client.post("/api/v1/settings/notifications/email/test", headers=headers)
    assert response.status_code == 200
    assert response.json()["data"]["source"] == "database"
    assert delivered == {
        "source": "database",
        "host": "database-smtp.example.test",
        "recipient": "admin@example.com",
    }


def test_starttls_uses_verified_ssl_context(monkeypatch):
    context = object()
    events = {}

    class FakeSmtp:
        def __init__(self, host, port, timeout):
            events["host"] = host
            events["port"] = port
            events["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def starttls(self, *, context):
            events["starttls_context"] = context

        def login(self, username, password):
            events["login"] = (username, password)

        def send_message(self, message):
            events["to"] = message["To"]

    monkeypatch.setattr(
        "app.domains.notifications.service.ssl.create_default_context", lambda: context
    )
    monkeypatch.setattr("app.domains.notifications.service.smtplib.SMTP", FakeSmtp)
    configuration = EffectiveSmtpConfiguration(
        source="server",
        host="mail.example.com",
        port=587,
        security_mode="starttls",
        sender_address="notifications@example.com",
        sender_display_name="LingaaSys360",
        auth_username="notifications@example.com",
        password="<server-smtp-secret>",
        timeout_seconds=10,
    )
    send_smtp_message(
        configuration,
        recipient="owner@example.com",
        subject="Test",
        body="Body",
    )
    assert events["host"] == "mail.example.com"
    assert events["port"] == 587
    assert events["starttls_context"] is context
    assert events["login"] == ("notifications@example.com", "<server-smtp-secret>")
    assert not hasattr(get_settings(), "smtp_skip_ssl_verify")


def test_server_smtp_can_load_custom_ca_without_disabling_verification(monkeypatch):
    ca_file = configure_server_smtp_ca(monkeypatch)
    events = {}

    class FakeContext:
        check_hostname = True
        verify_mode = ssl.CERT_REQUIRED

        def load_verify_locations(self, *, cafile):
            events["ca_file"] = cafile

    context = FakeContext()

    class FakeSmtp:
        def __init__(self, host, port, timeout):
            events["host"] = host
            events["port"] = port
            events["timeout"] = timeout

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def starttls(self, *, context):
            events["starttls_context"] = context

        def login(self, username, password):
            events["login"] = (username, password)

        def send_message(self, message):
            events["to"] = message["To"]

    monkeypatch.setattr(
        "app.domains.notifications.service.ssl.create_default_context", lambda: context
    )
    monkeypatch.setattr("app.domains.notifications.service.smtplib.SMTP", FakeSmtp)

    configuration = EffectiveSmtpConfiguration(
        source="server",
        host="mail.example.com",
        port=587,
        security_mode="starttls",
        sender_address="notifications@example.com",
        sender_display_name="LingaaSys360",
        auth_username="notifications@example.com",
        password="<server-smtp-secret>",
        timeout_seconds=10,
        tls_mode="custom_ca",
        ca_file=ca_file,
    )
    send_smtp_message(
        configuration,
        recipient="owner@example.com",
        subject="Test",
        body="Body",
    )

    assert events["ca_file"] == ca_file
    assert events["starttls_context"] is context
    assert events["login"] == ("notifications@example.com", "<server-smtp-secret>")
    assert context.check_hostname is True
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert not hasattr(get_settings(), "smtp_skip_ssl_verify")


def test_pinned_smtp_requires_configured_fingerprint(monkeypatch):
    configure_server_smtp(monkeypatch, tls_mode="pinned")
    assert server_smtp_configuration() is None


def test_pinned_smtp_rejects_malformed_fingerprint(monkeypatch):
    configure_server_smtp(monkeypatch, tls_mode="pinned")
    monkeypatch.setenv("LINGAASYS_SMTP_CERT_SHA256", "not-a-valid-sha256")
    get_settings.cache_clear()
    assert server_smtp_configuration() is None


def test_pinned_smtp_matching_fingerprint_allows_authentication(monkeypatch):
    certificate, _ = configure_server_smtp_pin(monkeypatch)
    events = {"login": False, "send": False, "closed": False}

    class FakeSocket:
        def getpeercert(self, *, binary_form):
            assert binary_form is True
            events["pin_checked"] = True
            return certificate

    class FakeSmtp:
        def __init__(self, host, port, timeout):
            events["host"] = host
            events["port"] = port
            events["timeout"] = timeout
            self.sock = None

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def starttls(self, *, context):
            events["starttls_context"] = context
            self.sock = FakeSocket()

        def login(self, username, password):
            events["login"] = (username, password)

        def send_message(self, message):
            events["send"] = message["To"]

        def close(self):
            events["closed"] = True

    monkeypatch.setattr("app.domains.notifications.service.smtplib.SMTP", FakeSmtp)
    configuration = server_smtp_configuration()
    assert configuration is not None

    send_smtp_message(
        configuration,
        recipient="owner@example.com",
        subject="Test",
        body="Body",
    )

    assert events["pin_checked"] is True
    assert events["login"] == ("notifications@example.com", "<server-smtp-secret>")
    assert events["send"] == "owner@example.com"
    assert events["closed"] is False


def test_pinned_smtp_wrong_fingerprint_aborts_before_auth_or_send(monkeypatch):
    certificate, _ = configure_server_smtp_pin(monkeypatch, certificate=b"expected-certificate")
    wrong_certificate = b"different-certificate"
    assert wrong_certificate != certificate
    events = {"login": False, "send": False, "closed": False}

    class FakeSocket:
        def getpeercert(self, *, binary_form):
            assert binary_form is True
            events["pin_checked"] = True
            return wrong_certificate

    class FakeSmtp:
        def __init__(self, host, port, timeout):
            self.sock = None

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def starttls(self, *, context):
            self.sock = FakeSocket()

        def login(self, username, password):
            events["login"] = True

        def send_message(self, message):
            events["send"] = True

        def close(self):
            events["closed"] = True

    monkeypatch.setattr("app.domains.notifications.service.smtplib.SMTP", FakeSmtp)
    configuration = server_smtp_configuration()
    assert configuration is not None

    with pytest.raises(SmtpTlsPinningError):
        send_smtp_message(
            configuration,
            recipient="owner@example.com",
            subject="Test",
            body="Body",
        )

    assert events["pin_checked"] is True
    assert events["login"] is False
    assert events["send"] is False
    assert events["closed"] is True


def test_pinned_smtp_authentication_failure_happens_after_pin_verification(monkeypatch):
    certificate, _ = configure_server_smtp_pin(monkeypatch)
    events = {"login": False, "send": False}

    class FakeSocket:
        def getpeercert(self, *, binary_form):
            assert binary_form is True
            events["pin_checked"] = True
            return certificate

    class FakeSmtp:
        def __init__(self, host, port, timeout):
            self.sock = None

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def starttls(self, *, context):
            self.sock = FakeSocket()

        def login(self, username, password):
            events["login"] = True
            raise smtplib.SMTPAuthenticationError(535, b"authentication failed")

        def send_message(self, message):
            events["send"] = True

    monkeypatch.setattr("app.domains.notifications.service.smtplib.SMTP", FakeSmtp)
    configuration = server_smtp_configuration()
    assert configuration is not None

    with pytest.raises(smtplib.SMTPAuthenticationError):
        send_smtp_message(
            configuration,
            recipient="owner@example.com",
            subject="Test",
            body="Body",
        )

    assert events["pin_checked"] is True
    assert events["login"] is True
    assert events["send"] is False


def test_server_smtp_does_not_expose_certificate_pin(authenticated, monkeypatch):
    client, _, headers = authenticated
    _, fingerprint = configure_server_smtp_pin(monkeypatch)
    response = client.get("/api/v1/settings/notifications/email", headers=headers)

    assert response.status_code == 200
    serialized = json.dumps(response.json())
    assert response.json()["data"]["configured"] is True
    assert fingerprint not in serialized
    assert "cert_sha256" not in serialized
    assert "smtp_cert_sha256" not in serialized


def test_security_policy_persists_timeout_and_password_expiry(authenticated):
    client, session_factory, headers = authenticated
    response = client.put(
        "/api/v1/settings/security",
        headers=headers,
        json={"session_timeout_minutes": 45, "password_expiry_days": 60},
    )
    assert response.status_code == 200
    assert response.json()["data"]["password_expiry_days"] == 60
    with session_factory() as db:
        setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "security"))
        user = db.scalar(select(User))
        assert setting.value_json["session_timeout_minutes"] == 45
        assert user.password_expires_at is not None


def test_user_deletion_retains_audit_and_revokes_sessions(authenticated):
    client, session_factory, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "remove-me",
            "display_name": "Disposable User",
            "email": "remove-me@example.com",
            "temporary_password": "Unique!Passphrase5481",
            "role_ids": [viewer["id"]],
            "two_factor_required": False,
        },
    )
    assert created.status_code == 201
    target_id = created.json()["data"]["id"]
    assert client.delete(f"/api/v1/admin/users/{target_id}", headers=headers).status_code == 204
    assert all(
        item["id"] != target_id
        for item in client.get("/api/v1/admin/users", headers=headers).json()["data"]
    )
    assert (
        client.patch(
            f"/api/v1/admin/users/{target_id}", headers=headers, json={"is_active": True}
        ).status_code
        == 404
    )
    with session_factory() as db:
        target = db.get(User, uuid.UUID(target_id))
        assert target is not None and target.deleted_at is not None
        assert target.is_active is False and target.email is None and not target.roles
        assert db.scalar(
            select(AuditLog).where(
                AuditLog.action == "user.deleted", AuditLog.target_id == target_id
            )
        )
    assert client.delete(f"/api/v1/admin/users/{target_id}", headers=headers).status_code == 404


def test_non_super_admin_cannot_change_global_branding(authenticated):
    client, session_factory, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    administrator = next(item for item in roles if item["name"] == "Administrator")
    with session_factory() as db:
        role = db.get(Role, uuid.UUID(administrator["id"]))
        user = User(
            username="normal-admin",
            display_name="Normal Admin",
            email="normal-admin@example.com",
            password_hash=hash_password("Unique!Passphrase4711"),
            roles=[role],
        )
        db.add(user)
        db.commit()
    login = client.post(
        "/api/v1/auth/login", json={"username": "normal-admin", "password": "Unique!Passphrase4711"}
    )
    token = login.json()["data"]["access_token"]
    user_headers = {"Authorization": f"Bearer {token}"}
    import io

    from PIL import Image

    encoded = io.BytesIO()
    Image.new("RGB", (16, 16), (20, 80, 140)).save(encoded, format="PNG")
    logo = encoded.getvalue()
    assert (
        client.post(
            "/api/v1/settings/organization/logo",
            headers=user_headers,
            files={"image": ("logo.png", logo, "image/png")},
        ).status_code
        == 403
    )
    assert (
        client.delete("/api/v1/settings/organization/logo", headers=user_headers).status_code == 403
    )
    assert (
        client.post(
            "/api/v1/settings/organization/logo",
            headers=headers,
            files={"image": ("logo.png", logo, "image/png")},
        ).status_code
        == 200
    )


def test_super_admin_hidden_and_protected_from_user_directory(authenticated):
    client, _, headers = authenticated
    admin = client.get("/api/v1/auth/me", headers=headers).json()["data"]
    users = client.get("/api/v1/admin/users", headers=headers).json()["data"]
    assert all(not item["is_super_admin"] for item in users)
    assert all(item["id"] != admin["id"] for item in users)
    assert client.delete(f"/api/v1/admin/users/{admin['id']}", headers=headers).status_code == 409
    assert (
        client.patch(
            f"/api/v1/admin/users/{admin['id']}",
            headers=headers,
            json={"is_active": False},
        ).status_code
        == 409
    )


def test_super_admin_cannot_be_reset_through_managed_user_api(authenticated):
    client, _, headers = authenticated
    admin = client.get("/api/v1/auth/me", headers=headers).json()["data"]

    assert (
        client.post(f"/api/v1/admin/users/{admin['id']}/reset-2fa", headers=headers).status_code
        == 409
    )


def test_operator_recovery_resets_super_admin_two_factor(authenticated):
    client, session_factory, headers = authenticated
    enroll_totp(client, session_factory, headers)

    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        user.two_factor_required = True
        password_hash = user.password_hash
        email = user.email
        create_pending_authentication(
            db,
            user,
            required_action="second_factor",
            method="totp",
            source_ip=None,
            user_agent=None,
        )
        assert db.scalar(
            select(AuthSession).where(
                AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
            )
        )

        reset_bootstrap_super_admin_two_factor(db, expected_username="admin")
        db.commit()

    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
        pending_rows = db.scalars(
            select(PendingAuthentication).where(PendingAuthentication.user_id == user.id)
        ).all()
        session_rows = db.scalars(select(AuthSession).where(AuthSession.user_id == user.id)).all()

        assert user.password_hash == password_hash
        assert user.email == email
        assert user.two_factor_required is True
        assert user.two_factor_method is None
        assert enrollment.disabled_at is not None
        assert enrollment.pending_secret_ciphertext is None
        assert db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).count() == 0
        assert pending_rows
        assert all(row.consumed_at is not None for row in pending_rows)
        assert session_rows
        assert all(row.revoked_at is not None for row in session_rows)
        assert db.scalar(
            select(AuditLog).where(AuditLog.action == "operator.super_admin_two_factor_reset")
        )


def test_operator_recovery_refuses_ambiguous_or_mismatched_super_admin(authenticated):
    _, session_factory, _ = authenticated

    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        assert user is not None
        with pytest.raises(RecoveryError):
            reset_bootstrap_super_admin_two_factor(db, expected_username="wrong-admin")
        assert user.two_factor_method == "totp"

        db.add(
            User(
                username="backup-super-admin",
                display_name="Backup Super Admin",
                email="backup-super-admin@example.com",
                password_hash=hash_password("Another!LocalPassphrase47"),
                is_super_admin=True,
                is_active=True,
                two_factor_required=True,
            )
        )
        db.flush()
        with pytest.raises(RecoveryError):
            reset_bootstrap_super_admin_two_factor(db, expected_username="admin")


def test_normal_managed_user_reset_two_factor_behavior_unchanged(authenticated):
    client, session_factory, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "managed-reset-target",
            "display_name": "Managed Reset Target",
            "email": "managed-reset-target@example.com",
            "temporary_password": "Unique!Passphrase5481",
            "role_ids": [viewer["id"]],
            "two_factor_required": True,
        },
    )
    assert created.status_code == 201
    user_id = uuid.UUID(created.json()["data"]["id"])

    with session_factory() as db:
        target = db.get(User, user_id)
        password_hash = target.password_hash
        email = target.email
        target.two_factor_method = "totp"
        db.add(
            TotpEnrollment(
                user_id=target.id,
                secret_ciphertext=protect_secret("JBSWY3DPEHPK3PXP"),
                pending_secret_ciphertext=protect_secret("JBSWY3DPEHPK3PXQ"),
                verified_at=datetime.now(UTC),
            )
        )
        db.add(RecoveryCode(user_id=target.id, code_hash=hash_token("RECOVERY-CODE")))
        db.add(
            PendingAuthentication(
                user_id=target.id,
                token_hash=hash_token("managed-pending-token"),
                required_action="second_factor",
                method="totp",
                expires_at=datetime.now(UTC) + timedelta(minutes=10),
            )
        )
        db.add(
            AuthSession(
                user_id=target.id,
                token_hash=hash_token("managed-session-token"),
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
        db.commit()

    assert client.post(f"/api/v1/admin/users/{user_id}/reset-2fa", headers=headers).status_code == 204

    with session_factory() as db:
        target = db.get(User, user_id)
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == target.id))
        pending = db.scalar(
            select(PendingAuthentication).where(PendingAuthentication.user_id == target.id)
        )
        session = db.scalar(select(AuthSession).where(AuthSession.user_id == target.id))

        assert target.password_hash == password_hash
        assert target.email == email
        assert target.two_factor_required is True
        assert target.two_factor_method is None
        assert enrollment.disabled_at is not None
        assert enrollment.pending_secret_ciphertext is None
        assert db.query(RecoveryCode).filter(RecoveryCode.user_id == target.id).count() == 0
        assert pending.consumed_at is not None
        assert session.revoked_at is not None
        assert db.scalar(select(AuditLog).where(AuditLog.action == "user.two_factor_reset"))


def test_self_service_totp_disable_requires_authentication(api):
    client, _ = api
    response = client.post("/api/v1/auth/totp/disable", json={"code": "123456"})

    assert response.status_code == 401


def test_self_service_totp_disable_verifies_code_and_preserves_current_session(optional_authenticated):
    client, session_factory, headers = optional_authenticated
    assert client.post("/api/v1/auth/totp/start", headers=headers).status_code == 200
    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
        secret = reveal_secret(enrollment.secret_ciphertext)
    valid_code = _totp_code(secret, int(__import__("time").time() // 30))
    wrong_code = "000000" if valid_code != "000000" else "000001"
    verified = client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": valid_code})
    assert verified.status_code == 200
    recovery_codes = verified.json()["data"]["recovery_codes"]

    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        password_hash = user.password_hash
        email = user.email
        role_names = sorted(role.name for role in user.roles)
        create_pending_authentication(
            db,
            user,
            required_action="second_factor",
            method="totp",
            source_ip=None,
            user_agent=None,
        )
        db.commit()

    rejected = client.post(
        "/api/v1/auth/totp/disable", headers=headers, json={"code": wrong_code}
    )
    assert rejected.status_code == 400

    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
        assert user.two_factor_method == "totp"
        assert user.two_factor_required is False
        assert enrollment.disabled_at is None
        assert db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).count() == 10
        assert not db.scalar(select(AuditLog).where(AuditLog.action == "auth.totp_disabled"))

    valid_code = _totp_code(secret, int(__import__("time").time() // 30) + 1)
    disabled = client.post(
        "/api/v1/auth/totp/disable", headers=headers, json={"code": valid_code}
    )
    assert disabled.status_code == 200
    assert disabled.json()["data"] == {
        "status": "disabled",
        "method": None,
        "two_factor_required": False,
    }
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
        pending_rows = db.scalars(
            select(PendingAuthentication).where(
                PendingAuthentication.user_id == user.id,
                PendingAuthentication.method == "totp",
            )
        ).all()
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "auth.totp_disabled"))
        serialized_metadata = json.dumps(audit.metadata_json or {})

        assert user.password_hash == password_hash
        assert user.email == email
        assert sorted(role.name for role in user.roles) == role_names
        assert user.two_factor_required is False
        assert user.two_factor_method is None
        assert enrollment.disabled_at is not None
        assert enrollment.pending_secret_ciphertext is None
        assert db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).count() == 0
        assert pending_rows
        assert all(row.consumed_at is not None for row in pending_rows)
        assert audit
        assert valid_code not in serialized_metadata
        assert secret not in serialized_metadata
        assert all(code not in serialized_metadata for code in recovery_codes)

    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "CorrectHorse!2345"},
    )
    assert login.status_code == 200
    data = login.json()["data"]
    assert data["access_token"]
    assert data["authentication_state"] == "authenticated"
    assert data["method"] is None
    reenroll_headers = {"Authorization": f"Bearer {data['access_token']}"}
    status_after_disable = client.get("/api/v1/auth/totp/status", headers=reenroll_headers)
    assert status_after_disable.status_code == 200
    assert status_after_disable.json()["data"]["status"] == "not_configured"
    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        assert (
            db.query(PendingAuthentication)
            .filter(
                PendingAuthentication.user_id == user.id,
                PendingAuthentication.required_action == "two_factor_enrollment",
                PendingAuthentication.consumed_at.is_(None),
            )
            .count()
            == 0
        )

    restarted = client.post("/api/v1/auth/totp/start", headers=reenroll_headers)
    assert restarted.status_code == 200
    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
        new_secret = reveal_secret(enrollment.secret_ciphertext)
        assert user.two_factor_required is False
        assert user.two_factor_method is None
        assert enrollment.disabled_at is None
        assert enrollment.verified_at is None
    new_code = _totp_code(new_secret, int(__import__("time").time() // 30))
    reenabled = client.post(
        "/api/v1/auth/totp/verify", headers=reenroll_headers, json={"code": new_code}
    )
    assert reenabled.status_code == 200
    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        assert user.two_factor_required is False
        assert user.two_factor_method == "totp"

    assert client.post("/api/v1/auth/logout", headers=reenroll_headers).status_code == 204
    future_login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "CorrectHorse!2345"},
    )
    assert future_login.status_code == 200
    future_data = future_login.json()["data"]
    assert future_data["access_token"] is None
    assert future_data["authentication_state"] == "second_factor_required"
    assert future_data["method"] == "totp"


def test_self_service_totp_disable_cannot_target_another_user(authenticated):
    client, session_factory, headers = authenticated
    own_secret = enroll_totp(client, session_factory, headers)
    own_valid_code = _totp_code(own_secret, int(__import__("time").time() // 30))
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "other-totp-user",
            "display_name": "Other Totp User",
            "email": "other-totp-user@example.com",
            "temporary_password": "Unique!Passphrase5481",
            "role_ids": [viewer["id"]],
            "two_factor_required": True,
        },
    )
    assert created.status_code == 201
    other_id = uuid.UUID(created.json()["data"]["id"])
    other_secret = "JBSWY3DPEHPK3PXP"
    with session_factory() as db:
        other = db.get(User, other_id)
        other.two_factor_method = "totp"
        db.add(
            TotpEnrollment(
                user_id=other.id,
                secret_ciphertext=protect_secret(other_secret),
                verified_at=datetime.now(UTC),
            )
        )
        db.commit()
    other_code = _totp_code(other_secret, int(__import__("time").time() // 30))
    if other_code == own_valid_code:
        other_code = "000000" if own_valid_code != "000000" else "000001"

    response = client.post(
        "/api/v1/auth/totp/disable",
        headers=headers,
        json={"user_id": str(other_id), "code": other_code},
    )
    assert response.status_code == 409

    with session_factory() as db:
        owner = db.scalar(select(User).where(User.username == "admin"))
        other = db.get(User, other_id)
        owner_enrollment = db.scalar(
            select(TotpEnrollment).where(TotpEnrollment.user_id == owner.id)
        )
        other_enrollment = db.scalar(
            select(TotpEnrollment).where(TotpEnrollment.user_id == other.id)
        )
        assert owner.two_factor_method == "totp"
        assert owner_enrollment.disabled_at is None
        assert other.two_factor_method == "totp"
        assert other_enrollment.disabled_at is None


def test_super_admin_self_service_totp_disable_does_not_weaken_admin_protection(authenticated):
    client, session_factory, headers = authenticated
    secret = enroll_totp(client, session_factory, headers)
    admin = client.get("/api/v1/auth/me", headers=headers).json()["data"]

    assert (
        client.post(f"/api/v1/admin/users/{admin['id']}/reset-2fa", headers=headers).status_code
        == 409
    )
    assert (
        client.post(f"/api/v1/admin/users/{admin['id']}/disable-2fa", headers=headers).status_code
        == 409
    )

    code = _totp_code(secret, int(__import__("time").time() // 30) + 1)
    assert (
        client.post("/api/v1/auth/totp/disable", headers=headers, json={"code": code}).status_code
        == 409
    )
    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        assert user.is_super_admin is True
        assert user.two_factor_required is True
        assert user.two_factor_method == "totp"


def test_administrator_recovery_actions_are_audited(authenticated):
    client, session_factory, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "recovery-target",
            "display_name": "Recovery Target",
            "email": "recovery-target@example.com",
            "temporary_password": "Unique!Passphrase5481",
            "role_ids": [viewer["id"]],
            "two_factor_required": True,
        },
    )
    assert created.status_code == 201
    user_id = created.json()["data"]["id"]
    assert (
        client.post(f"/api/v1/admin/users/{user_id}/disable-2fa", headers=headers).status_code
        == 204
    )
    assert (
        client.post(
            f"/api/v1/admin/users/{user_id}/force-password-change", headers=headers
        ).status_code
        == 204
    )
    with session_factory() as db:
        target = db.get(User, uuid.UUID(user_id))
        assert target.two_factor_required is True
        assert target.password_change_required is True
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert {"user.two_factor_disabled", "user.password_change_forced"}.issubset(actions)


def test_disabling_user_invalidates_pending_second_factor(authenticated):
    client, _, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "pending-target",
            "display_name": "Pending Target",
            "email": "pending-target@example.com",
            "temporary_password": "Unique!Passphrase5481",
            "role_ids": [viewer["id"]],
            "two_factor_required": True,
        },
    )
    assert created.status_code == 201
    user_id = created.json()["data"]["id"]
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "pending-target", "password": "Unique!Passphrase5481"},
    ).json()["data"]
    changed = client.post(
        "/api/v1/auth/challenge/password",
        json={
            "pending_token": login["pending_token"],
            "new_password": "Another!Passphrase7192",
            "confirm_password": "Another!Passphrase7192",
        },
    ).json()["data"]
    assert changed["authentication_state"] == "two_factor_enrollment_required"
    assert changed["access_token"] is None
    target_headers = {"Authorization": f"Bearer {changed['pending_token']}"}
    assert client.get("/api/v1/auth/me", headers=target_headers).status_code == 401
    assert (
        client.patch(
            f"/api/v1/admin/users/{user_id}", headers=headers, json={"is_active": False}
        ).status_code
        == 200
    )
    assert client.get("/api/v1/auth/me", headers=target_headers).status_code == 401
    assert client.post("/api/v1/auth/challenge/totp/start", json={"pending_token": changed["pending_token"]}).status_code == 401


def test_department_manager_cannot_reach_global_settings(authenticated):
    client, session_factory, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    manager_role = next(item for item in roles if item["name"] == "Department Manager")
    with session_factory() as db:
        manager = User(
            username="department-manager",
            display_name="Department Manager",
            email="department-manager@example.com",
            password_hash=hash_password("Unique!Passphrase8214"),
            roles=[db.get(Role, uuid.UUID(manager_role["id"]))],
        )
        db.add(manager)
        db.commit()
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "department-manager", "password": "Unique!Passphrase8214"},
    )
    token = login.json()["data"]["access_token"]
    manager_headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/departments", headers=manager_headers).status_code == 200
    assert client.get("/api/v1/settings/organization", headers=manager_headers).status_code == 403
    assert client.get("/api/v1/admin/users", headers=manager_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/settings/organization/logo",
            headers=manager_headers,
            files={"image": ("logo.png", b"\x89PNG\r\n\x1a\nX", "image/png")},
        ).status_code
        == 403
    )


def test_user_editor_cannot_escalate_account_security(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        permissions = db.scalars(
            select(Permission).where(Permission.key.in_(["users:view", "users:edit"]))
        ).all()
        role = Role(name="Profile Editor", permissions=permissions)
        editor = User(
            username="profile-editor",
            display_name="Profile Editor",
            email="profile-editor@example.com",
            password_hash=hash_password("Unique!Passphrase8214"),
            roles=[role],
        )
        db.add(editor)
        db.commit()
        editor_id = str(editor.id)
    token = client.post(
        "/api/v1/auth/login",
        json={"username": "profile-editor", "password": "Unique!Passphrase8214"},
    ).json()["data"]["access_token"]
    editor_headers = {"Authorization": f"Bearer {token}"}
    setup = client.post("/api/v1/auth/totp/start", headers=editor_headers)
    secret = secret_from_otpauth_uri(setup.json()["data"]["otpauth_uri"])
    assert client.post("/api/v1/auth/totp/verify", headers=editor_headers, json={
        "code": _totp_code(secret, int(__import__("time").time()) // 30),
    }).status_code == 200
    assert (
        client.patch(
            f"/api/v1/admin/users/{editor_id}",
            headers=editor_headers,
            json={"display_name": "Edited Profile"},
        ).status_code
        == 403
    )
    for payload in (
        {"is_active": False},
        {"two_factor_required": False},
        {"password_never_expires": True},
        {"role_ids": []},
    ):
        assert (
            client.patch(
                f"/api/v1/admin/users/{editor_id}", headers=editor_headers, json=payload
            ).status_code
            == 403
        )
    assert (
        client.patch(
            f"/api/v1/admin/users/{editor_id}",
            headers=headers,
            json={"two_factor_method": "email"},
        ).status_code
        == 422
    )


def test_session_inactivity_expiration_and_default_timeout(authenticated):
    client, session_factory, headers = authenticated
    security = client.get("/api/v1/settings/security", headers=headers)
    assert security.status_code == 200
    assert security.json()["data"]["session_timeout_minutes"] == 15
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    with session_factory() as db:
        session = db.scalar(select(AuthSession).where(AuthSession.revoked_at.is_(None)))
        session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401




def test_email_otp_routes_are_disabled_for_current_release(authenticated):
    client, _, headers = authenticated
    assert client.get("/api/v1/auth/two-factor/methods", headers=headers).json()["data"] == {
        "totp": True, "webauthn": False
    }
    assert client.put("/api/v1/auth/two-factor/method", headers=headers, json={"method": "email"}).status_code == 404
    assert client.get("/api/v1/auth/email-otp/status", headers=headers).status_code == 404
    assert client.post("/api/v1/auth/email-otp/start", headers=headers).status_code == 404
    assert client.post("/api/v1/auth/email-otp/resend", headers=headers, json={"pending_token": "x"}).status_code == 404
    assert client.post("/api/v1/auth/email-otp/verify", headers=headers, json={"pending_token": "x", "code": "123456"}).status_code == 404
    assert client.post("/api/v1/auth/email-otp/disable/start", headers=headers).status_code == 404
    assert client.post("/api/v1/auth/email-otp/disable/verify", headers=headers, json={"pending_token": "x", "code": "123456"}).status_code == 404


def test_login_with_dormant_email_two_factor_method_does_not_send_email(api):
    client, session_factory = api
    with session_factory() as db:
        user = User(
            username="legacy-email-user",
            display_name="Legacy Email User",
            email="legacy-email-user@example.com",
            password_hash=hash_password("Legacy!EmailPassphrase88"),
            two_factor_required=True,
            two_factor_method="email",
            email_verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.commit()
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "legacy-email-user", "password": "Legacy!EmailPassphrase88"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "mfa_recovery_required"
    with session_factory() as db:
        assert db.query(AuthSession).count() == 0


def test_required_totp_without_method_requires_enrollment(api):
    client, session_factory = api
    with session_factory() as db:
        user = User(
            username="flag-only-user",
            display_name="Flag Only User",
            email="flag-only-user@example.com",
            password_hash=hash_password("Flag!OnlyPassphrase88"),
            two_factor_required=True,
            two_factor_method=None,
        )
        db.add(user)
        db.commit()
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "flag-only-user", "password": "Flag!OnlyPassphrase88"},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["authentication_state"] == "two_factor_enrollment_required"
    assert data["access_token"] is None
    assert data["requires_second_factor"] is True
def test_email_change_resets_verified_email_otp_state(authenticated):
    client, session_factory, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "email-change",
            "display_name": "Email Change",
            "email": "email-change@example.com",
            "temporary_password": "Unique!Passphrase5481",
            "role_ids": [viewer["id"]],
            "two_factor_required": True,
        },
    )
    assert created.status_code == 201
    user_id = created.json()["data"]["id"]
    with session_factory() as db:
        target = db.get(User, uuid.UUID(user_id))
        target.email_verified_at = datetime.now(UTC)
        target.two_factor_method = "email"
        db.commit()
    changed = client.patch(
        f"/api/v1/admin/users/{user_id}",
        headers=headers,
        json={"email": "new-email-change@example.com"},
    )
    assert changed.status_code == 200
    with session_factory() as db:
        target = db.get(User, uuid.UUID(user_id))
        assert target.email == "new-email-change@example.com"
        assert target.email_verified_at is None
        assert target.two_factor_required is True
        assert target.two_factor_method is None


def test_user_activity_requires_audit_permission(authenticated):
    client, session_factory, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "activity-target",
            "display_name": "Activity Target",
            "email": "activity-target@example.com",
            "temporary_password": "Unique!Passphrase5481",
            "role_ids": [viewer["id"]],
            "two_factor_required": False,
        },
    )
    assert created.status_code == 201
    target_id = created.json()["data"]["id"]
    assert client.get(f"/api/v1/admin/users/{target_id}/activity", headers=headers).status_code == 200
    with session_factory() as db:
        permission = db.scalar(select(Permission).where(Permission.key == "users:view"))
        role = Role(name="User Viewer Only", permissions=[permission])
        viewer_user = User(
            username="user-viewer",
            display_name="User Viewer",
            email="user-viewer@example.com",
            password_hash=hash_password("Unique!Passphrase8214"),
            roles=[role],
        )
        db.add(viewer_user)
        db.commit()
    token = client.post(
        "/api/v1/auth/login",
        json={"username": "user-viewer", "password": "Unique!Passphrase8214"},
    ).json()["data"]["access_token"]
    viewer_headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/admin/users", headers=viewer_headers).status_code == 200
    assert (
        client.get(f"/api/v1/admin/users/{target_id}/activity", headers=viewer_headers).status_code
        == 403
    )


def test_audit_metadata_excludes_sensitive_auth_values(authenticated):
    client, session_factory, headers = authenticated
    started = client.post("/api/v1/auth/totp/start", headers=headers)
    secret = secret_from_otpauth_uri(started.json()["data"]["otpauth_uri"])
    code = _totp_code(secret, int(__import__("time").time() // 30))
    recovery_codes = client.post(
        "/api/v1/auth/totp/verify",
        headers=headers,
        json={"code": code},
    ).json()["data"]["recovery_codes"]
    with session_factory() as db:
        serialized = json.dumps([item.metadata_json for item in db.scalars(select(AuditLog)).all()])
        assert secret not in serialized
        assert code not in serialized
        assert all(recovery_code not in serialized for recovery_code in recovery_codes)
