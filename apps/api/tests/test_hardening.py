import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password, hash_token, reveal_secret
from app.domains.auth.service import _totp_code, create_pending_authentication
from app.domains.notifications.service import EffectiveSmtpConfiguration, send_smtp_message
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


@pytest.fixture(autouse=True)
def clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def configure_server_smtp(monkeypatch, *, password="<server-smtp-secret>"):
    values = {
        "LINGAASYS_SMTP_HOST": "mail.example.com",
        "LINGAASYS_SMTP_PORT": "587",
        "LINGAASYS_SMTP_USERNAME": "notifications@example.com",
        "LINGAASYS_SMTP_PASSWORD": password,
        "LINGAASYS_SMTP_FROM_EMAIL": "notifications@example.com",
        "LINGAASYS_SMTP_FROM_NAME": "LingaaSys360",
        "LINGAASYS_SMTP_SECURITY_MODE": "starttls",
        "LINGAASYS_SMTP_TIMEOUT_SECONDS": "10",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    return password


def assert_secret_absent(payload, secret):
    assert secret not in json.dumps(payload)


def enroll_totp(client, session_factory, headers):
    started = client.post("/api/v1/auth/totp/start", headers=headers)
    assert started.status_code == 200
    with session_factory() as db:
        enrollment = db.query(TotpEnrollment).one()
        secret = reveal_secret(enrollment.secret_ciphertext)
    code = _totp_code(secret, int(__import__("time").time() // 30))
    verified = client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": code})
    assert verified.status_code == 200
    return secret


def test_login_requires_totp_before_new_session(authenticated):
    client, session_factory, headers = authenticated
    secret = enroll_totp(client, session_factory, headers)
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204

    primary = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "CorrectHorse!23"},
    )
    assert primary.status_code == 200
    data = primary.json()["data"]
    assert data["authentication_state"] == "second_factor_required"
    assert data["access_token"] is None
    assert data["pending_token"]
    assert client.get("/api/v1/departments").status_code == 401

    code = _totp_code(secret, int(__import__("time").time() // 30))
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
            "temporary_password": "Initial!AuditPassphrase47",
            "role_ids": [viewer["id"]],
            "two_factor_required": True,
        },
    )
    assert created.status_code == 201
    user = created.json()["data"]
    assert user["account_status"] == "password_change_required"

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "auditor", "password": "Initial!AuditPassphrase47"},
    ).json()["data"]
    assert login["authentication_state"] == "password_change_required"
    changed = client.post(
        "/api/v1/auth/challenge/password",
        json={
            "pending_token": login["pending_token"],
            "new_password": "Longer!AuditPassphrase82",
            "confirm_password": "Longer!AuditPassphrase82",
        },
    )
    assert changed.status_code == 200
    assert changed.json()["data"]["authentication_state"] == "two_factor_enrollment_required"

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
    logo = b"\x89PNG\r\n\x1a\n" + b"safe-local-image"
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


def test_email_otp_is_single_use_and_expires(api, monkeypatch):
    client, session_factory = api
    monkeypatch.setattr("app.domains.auth.router.send_smtp_message", lambda *args, **kwargs: None)
    monkeypatch.setattr("app.domains.auth.router.secrets.randbelow", lambda _: 123456)
    with session_factory() as db:
        user = User(
            username="email-user",
            display_name="Email User",
            email="email-user@example.com",
            password_hash=hash_password("Email!LongPassphrase88"),
            two_factor_required=True,
            two_factor_method="email",
            email_verified_at=datetime.now(UTC),
        )
        db.add_all(
            [
                user,
                NotificationConfiguration(
                    provider="smtp",
                    host="smtp.example.test",
                    port=587,
                    security_mode="starttls",
                    sender_address="no-reply@example.com",
                    test_status="passed",
                    is_enabled=True,
                ),
            ]
        )
        db.commit()

    login = client.post(
        "/api/v1/auth/login",
        json={"username": "email-user", "password": "Email!LongPassphrase88"},
    ).json()["data"]
    assert login["method"] == "email"
    assert login["access_token"] is None
    verified = client.post(
        "/api/v1/auth/challenge/verify",
        json={"pending_token": login["pending_token"], "code": "123456"},
    )
    assert verified.status_code == 200
    assert (
        client.post(
            "/api/v1/auth/challenge/verify",
            json={"pending_token": login["pending_token"], "code": "123456"},
        ).status_code
        == 401
    )

    with session_factory() as db:
        raw, pending = create_pending_authentication(
            db,
            db.scalar(select(User).where(User.username == "email-user")),
            required_action="second_factor",
            method="email",
            source_ip=None,
            user_agent=None,
            otp="654321",
        )
        pending.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    expired = client.post(
        "/api/v1/auth/challenge/verify",
        json={"pending_token": raw, "code": "654321"},
    )
    assert expired.status_code == 401

    with session_factory() as db:
        pending_rows = db.scalars(select(PendingAuthentication)).all()
        assert all(row.otp_hash != "123456" for row in pending_rows if row.otp_hash)
        assert db.scalar(select(AuthSession).where(AuthSession.user_id.is_not(None)))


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


def test_totp_reenrollment_preserves_recovery_codes_until_verified(authenticated):
    client, session_factory, headers = authenticated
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


def test_email_otp_readiness_and_login_use_server_smtp(api, monkeypatch):
    client, session_factory = api
    configure_server_smtp(monkeypatch)
    monkeypatch.setattr("app.domains.auth.router.secrets.randbelow", lambda _: 123456)
    delivered = {}

    def fake_send(configuration, *, recipient, subject, body):
        delivered["source"] = configuration.source
        delivered["host"] = configuration.host
        delivered["recipient"] = recipient
        delivered["body"] = body

    monkeypatch.setattr("app.domains.auth.router.send_smtp_message", fake_send)
    with session_factory() as db:
        user = User(
            username="server-email-user",
            display_name="Server Email User",
            email="server-email-user@example.com",
            password_hash=hash_password("Server!EmailPassphrase88"),
            two_factor_required=True,
            two_factor_method="email",
            email_verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.commit()
    token = client.post(
        "/api/v1/auth/login",
        json={"username": "server-email-user", "password": "Server!EmailPassphrase88"},
    ).json()["data"]["pending_token"]
    assert delivered["source"] == "server"
    assert delivered["host"] == "mail.example.com"
    assert delivered["recipient"] == "server-email-user@example.com"
    assert "123456" in delivered["body"]
    verified = client.post(
        "/api/v1/auth/challenge/verify",
        json={"pending_token": token, "code": "123456"},
    )
    assert verified.status_code == 200


def test_email_otp_methods_recognize_server_smtp(authenticated, monkeypatch):
    client, _, headers = authenticated
    configure_server_smtp(monkeypatch)
    response = client.get("/api/v1/auth/two-factor/methods", headers=headers)
    assert response.status_code == 200
    assert response.json()["data"]["email"] is True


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


def test_email_otp_attempt_limit(api):
    client, session_factory = api
    with session_factory() as db:
        user = User(
            username="attempt-user",
            display_name="Attempt User",
            email="attempt@example.com",
            password_hash=hash_password("Attempt!LongPassphrase99"),
        )
        db.add(user)
        db.commit()
        token, _ = create_pending_authentication(
            db,
            user,
            required_action="second_factor",
            method="email",
            source_ip=None,
            user_agent=None,
            otp="111111",
        )
    for _ in range(5):
        assert (
            client.post(
                "/api/v1/auth/challenge/verify",
                json={"pending_token": token, "code": "000000"},
            ).status_code
            == 400
        )
    assert (
        client.post(
            "/api/v1/auth/challenge/verify",
            json={"pending_token": token, "code": "111111"},
        ).status_code
        == 429
    )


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
    logo = b"\x89PNG\r\n\x1a\n" + b"test-image"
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
        assert target.two_factor_required is False
        assert target.password_change_required is True
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert {"user.two_factor_disabled", "user.password_change_forced"}.issubset(actions)


def test_email_otp_requires_organization_policy_and_tested_smtp(authenticated):
    client, session_factory, headers = authenticated
    assert (
        client.get("/api/v1/auth/two-factor/methods", headers=headers).json()["data"]["email"]
        is False
    )
    with session_factory() as db:
        db.add(
            NotificationConfiguration(
                provider="smtp",
                host="smtp.example.test",
                port=587,
                security_mode="starttls",
                sender_address="no-reply@example.com",
                test_status="passed",
                is_enabled=True,
            )
        )
        db.commit()
    assert (
        client.get("/api/v1/auth/two-factor/methods", headers=headers).json()["data"]["email"]
        is True
    )
    changed = client.put(
        "/api/v1/settings/security",
        headers=headers,
        json={"session_timeout_minutes": 30, "password_expiry_days": 90, "allow_email_otp": False},
    )
    assert changed.status_code == 200
    assert (
        client.get("/api/v1/auth/two-factor/methods", headers=headers).json()["data"]["email"]
        is False
    )
    assert (
        client.put(
            "/api/v1/auth/two-factor/method", headers=headers, json={"method": "email"}
        ).status_code
        == 409
    )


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
    assert (
        client.patch(
            f"/api/v1/admin/users/{user_id}", headers=headers, json={"is_active": False}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/auth/challenge/totp/start",
            json={"pending_token": changed["pending_token"]},
        ).status_code
        == 401
    )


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
    assert (
        client.patch(
            f"/api/v1/admin/users/{editor_id}",
            headers=editor_headers,
            json={"display_name": "Edited Profile"},
        ).status_code
        == 200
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
            headers=editor_headers,
            json={"two_factor_method": "email"},
        ).status_code
        == 422
    )


def test_email_otp_enrollment_uses_authenticated_user_email(authenticated, monkeypatch):
    client, session_factory, headers = authenticated
    configure_server_smtp(monkeypatch)
    monkeypatch.setattr("app.domains.auth.router.secrets.randbelow", lambda _: 456789)
    delivered = {}

    def fake_send(configuration, *, recipient, subject, body):
        delivered["source"] = configuration.source
        delivered["recipient"] = recipient
        delivered["subject"] = subject
        delivered["body"] = body

    monkeypatch.setattr("app.domains.auth.router.send_smtp_message", fake_send)
    started = client.post("/api/v1/auth/email-otp/start", headers=headers)
    assert started.status_code == 200
    data = started.json()["data"]
    assert data["destination"] == "a***n@example.com"
    assert "456789" not in json.dumps(data)
    assert delivered["source"] == "server"
    assert delivered["recipient"] == "admin@example.com"
    assert "456789" in delivered["body"]
    with session_factory() as db:
        pending = db.scalar(select(PendingAuthentication).where(PendingAuthentication.method == "email"))
        assert pending.otp_hash != "456789"
        assert pending.otp_hash == hash_token("456789")

    verified = client.post(
        "/api/v1/auth/email-otp/verify",
        headers=headers,
        json={"pending_token": data["pending_token"], "code": "456789"},
    )
    assert verified.status_code == 200
    assert verified.json()["data"]["destination"] == "a***n@example.com"
    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        assert user.email_verified_at is not None
        assert user.two_factor_method == "email"
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert {"auth.email_otp_sent", "auth.email_otp_verified"}.issubset(actions)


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


def test_audit_metadata_excludes_sensitive_auth_values(authenticated, monkeypatch):
    client, session_factory, headers = authenticated
    configure_server_smtp(monkeypatch)
    monkeypatch.setattr("app.domains.auth.router.send_smtp_message", lambda *args, **kwargs: None)
    monkeypatch.setattr("app.domains.auth.router.secrets.randbelow", lambda _: 111222)
    started = client.post("/api/v1/auth/email-otp/start", headers=headers).json()["data"]
    client.post(
        "/api/v1/auth/email-otp/verify",
        headers=headers,
        json={"pending_token": started["pending_token"], "code": "000000"},
    )
    with session_factory() as db:
        serialized = json.dumps([item.metadata_json for item in db.scalars(select(AuditLog)).all()])
        assert "111222" not in serialized
        assert started["pending_token"] not in serialized
        assert "server-smtp-secret" not in serialized


def test_email_otp_enrollment_verify_and_resend_require_authentication(authenticated, monkeypatch):
    client, _, headers = authenticated
    configure_server_smtp(monkeypatch)
    monkeypatch.setattr("app.domains.auth.router.send_smtp_message", lambda *args, **kwargs: None)
    monkeypatch.setattr("app.domains.auth.router.secrets.randbelow", lambda _: 222333)
    started = client.post("/api/v1/auth/email-otp/start", headers=headers)
    assert started.status_code == 200
    token = started.json()["data"]["pending_token"]

    assert (
        client.post(
            "/api/v1/auth/email-otp/verify",
            json={"pending_token": token, "code": "222333"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/email-otp/resend",
            json={"pending_token": token},
        ).status_code
        == 401
    )


def test_email_otp_enrollment_rejects_cross_user_challenge(api, monkeypatch):
    client, session_factory = api
    configure_server_smtp(monkeypatch)
    monkeypatch.setattr("app.domains.auth.router.send_smtp_message", lambda *args, **kwargs: None)
    monkeypatch.setattr("app.domains.auth.router.secrets.randbelow", lambda _: 333444)
    with session_factory() as db:
        role = Role(name="Enrollment Users", permissions=[])
        user_a = User(
            username="enroll-a",
            display_name="Enroll A",
            email="enroll-a@example.com",
            password_hash=hash_password("Unique!Passphrase8214"),
            roles=[role],
        )
        user_b = User(
            username="enroll-b",
            display_name="Enroll B",
            email="enroll-b@example.com",
            password_hash=hash_password("Unique!Passphrase8214"),
            roles=[role],
        )
        db.add_all([role, user_a, user_b])
        db.commit()

    token_a = client.post(
        "/api/v1/auth/login",
        json={"username": "enroll-a", "password": "Unique!Passphrase8214"},
    ).json()["data"]["access_token"]
    token_b = client.post(
        "/api/v1/auth/login",
        json={"username": "enroll-b", "password": "Unique!Passphrase8214"},
    ).json()["data"]["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}
    started = client.post("/api/v1/auth/email-otp/start", headers=headers_a)
    assert started.status_code == 200
    pending_token = started.json()["data"]["pending_token"]

    assert (
        client.post(
            "/api/v1/auth/email-otp/verify",
            headers=headers_b,
            json={"pending_token": pending_token, "code": "333444"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/email-otp/resend",
            headers=headers_b,
            json={"pending_token": pending_token},
        ).status_code
        == 403
    )


def test_email_otp_enrollment_resend_and_verify_for_owner(authenticated, monkeypatch):
    client, session_factory, headers = authenticated
    configure_server_smtp(monkeypatch)
    sent_codes = []

    def fake_send(configuration, *, recipient, subject, body):
        sent_codes.append(body)

    values = iter([444555, 555666])
    monkeypatch.setattr("app.domains.auth.router.send_smtp_message", fake_send)
    monkeypatch.setattr("app.domains.auth.router.secrets.randbelow", lambda _: next(values))
    started = client.post("/api/v1/auth/email-otp/start", headers=headers)
    assert started.status_code == 200
    pending_token = started.json()["data"]["pending_token"]
    assert "444555" in sent_codes[-1]

    assert (
        client.post(
            "/api/v1/auth/email-otp/resend",
            headers=headers,
            json={"pending_token": pending_token},
        ).status_code
        == 429
    )
    with session_factory() as db:
        pending = db.scalar(
            select(PendingAuthentication).where(PendingAuthentication.token_hash == hash_token(pending_token))
        )
        pending.resend_available_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    resent = client.post(
        "/api/v1/auth/email-otp/resend",
        headers=headers,
        json={"pending_token": pending_token},
    )
    assert resent.status_code == 200
    assert "555666" in sent_codes[-1]
    verified = client.post(
        "/api/v1/auth/email-otp/verify",
        headers=headers,
        json={"pending_token": pending_token, "code": "555666"},
    )
    assert verified.status_code == 200
    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        assert user.two_factor_method == "email"
        assert user.email_verified_at is not None


def test_email_otp_enrollment_start_uses_existing_cooldown(authenticated, monkeypatch):
    client, _, headers = authenticated
    configure_server_smtp(monkeypatch)
    monkeypatch.setattr("app.domains.auth.router.send_smtp_message", lambda *args, **kwargs: None)
    monkeypatch.setattr("app.domains.auth.router.secrets.randbelow", lambda _: 777888)
    assert client.post("/api/v1/auth/email-otp/start", headers=headers).status_code == 200
    repeated = client.post("/api/v1/auth/email-otp/start", headers=headers)
    assert repeated.status_code == 429
    assert repeated.json()["error"]["code"] == "resend_cooldown"
