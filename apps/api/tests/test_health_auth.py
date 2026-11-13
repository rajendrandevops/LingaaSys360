from sqlalchemy import select

from app.core.security import reveal_secret, verify_password
from app.domains.auth.service import _totp_code
from app.models.entities import AuditLog, Department, Employee, TotpEnrollment, User


def test_health_is_public_and_explicit(api):
    client, _ = api
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "ok"
    assert response.json()["data"]["monitoring_agent"] == "not_implemented"


def test_bootstrap_closes_and_password_is_hashed(api):
    client, session_factory = api
    assert client.get("/api/v1/bootstrap/status").json()["data"]["bootstrap_required"] is True
    payload = {
        "username": "owner",
        "display_name": "Organization Owner",
        "email": "owner@example.com",
        "password": "StrongPassword!9",
        "confirm_password": "StrongPassword!9",
    }
    created = client.post("/api/v1/bootstrap", json=payload)
    assert created.status_code == 201
    created_data = created.json()["data"]
    assert "password_hash" not in created_data
    assert "access_token" not in created_data
    assert client.get("/api/v1/bootstrap/status").json()["data"]["bootstrap_required"] is False
    assert client.post("/api/v1/bootstrap", json=payload).status_code == 409

    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "owner"))
        assert user.password_hash != payload["password"]
        assert verify_password(payload["password"], user.password_hash)
        actions = set(db.scalars(select(AuditLog.action)).all())
        assert "auth.bootstrap_completed" in actions


def test_login_current_user_logout_and_authorization(authenticated):
    client, session_factory, headers = authenticated
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["data"]["is_super_admin"] is True
    with session_factory() as db:
        login_audit = db.scalar(select(AuditLog).where(AuditLog.action == "auth.login"))
        assert login_audit
        assert login_audit.target_id not in {None, "None"}
    assert client.get("/api/v1/departments").status_code == 401
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_wrong_password_is_rejected_and_audited(api):
    client, session_factory = api
    client.post(
        "/api/v1/bootstrap",
        json={
            "username": "admin",
            "display_name": "Admin",
            "password": "CorrectHorse!2345",
            "confirm_password": "CorrectHorse!2345",
        },
    )
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "wrong"},
    )
    assert response.status_code == 401
    with session_factory() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.login_failed"))


def test_argon2_storage_and_auth_secrets_are_not_logged(api, caplog):
    client, session_factory = api
    password = "LocalOnlyStrongPassword!47"
    created = client.post(
        "/api/v1/bootstrap",
        json={
            "username": "secure-owner",
            "display_name": "Secure Owner",
            "password": password,
            "confirm_password": password,
        },
    )
    assert created.status_code == 201
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "secure-owner", "password": password},
    )
    assert response.status_code == 200
    token = response.json()["data"]["pending_token"]

    with session_factory() as db:
        user = db.scalar(select(User).where(User.username == "secure-owner"))
        assert user.password_hash.startswith("$argon2id$")
        assert user.password_hash != password

    assert password not in caplog.text
    assert token not in caplog.text


def test_totp_enrollment_generates_uri_and_recovery_codes(optional_authenticated):
    client, session_factory, headers = optional_authenticated

    initial = client.get("/api/v1/auth/totp/status", headers=headers)
    assert initial.status_code == 200
    assert initial.json()["data"]["status"] == "not_configured"

    started = client.post("/api/v1/auth/totp/start", headers=headers)
    assert started.status_code == 200
    setup = started.json()["data"]
    assert setup["status"] == "verification_required"
    assert setup["issuer"] == "LingaaSys360"
    assert "secret" not in setup
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    with client.portal_factory() if False else session_factory() as db:
        enrollment = db.query(TotpEnrollment).one()
        secret = reveal_secret(enrollment.secret_ciphertext)
        assert secret.encode() != enrollment.secret_ciphertext

    pending = client.get("/api/v1/auth/totp/status", headers=headers)
    assert pending.json()["data"]["status"] == "verification_required"

    code = _totp_code(secret, 0)
    rejected = client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": code})
    assert rejected.status_code == 400

    current_counter = __import__("time").time() // 30
    valid_code = _totp_code(secret, int(current_counter))
    verified = client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": valid_code})
    assert verified.status_code == 200
    result = verified.json()["data"]
    assert result["status"] == "enabled"
    assert len(result["recovery_codes"]) == 10

    enabled = client.get("/api/v1/auth/totp/status", headers=headers)
    assert enabled.json()["data"]["status"] == "enabled"


def test_session_timeout_endpoint_revokes_session_and_audits(authenticated):
    client, session_factory, headers = authenticated
    current = client.get("/api/v1/auth/me", headers=headers)
    assert current.status_code == 200

    timed_out = client.post("/api/v1/auth/session-timeout", headers=headers)
    assert timed_out.status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401

    with session_factory() as db:
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "auth.session_timeout"))
        assert audit is not None
        assert audit.metadata_json == {"reason": "inactivity"}


def test_employee_search_uses_stable_employee_detail_route(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        department = Department(name="Search Department", code="SRCH")
        db.add(department)
        db.commit()
        employee = Employee(
            employee_code="EMP-SEARCH-1",
            display_name="Searchable Employee",
            department_id=department.id,
            status="active",
        )
        db.add(employee)
        db.commit()
        employee_id = str(employee.id)

    response = client.get("/api/v1/search?q=Searchable", headers=headers)
    assert response.status_code == 200
    employee_result = next(item for item in response.json()["data"] if item["kind"] == "employee")
    assert employee_result["href"] == f"/employees/{employee_id}"
