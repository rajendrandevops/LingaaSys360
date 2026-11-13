"""Operator rename and MFA policy regressions; fixture databases only."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.cli import rename_local_super_admin as operator
from app.core.config import Settings
from app.core.security import hash_token
from app.domains.auth import freshness
from app.domains.auth.recovery import reset_user_two_factor
from app.domains.auth.service import authentication_action, create_pending_authentication
from app.models.entities import (
    AgentEnrollment,
    AuditLog,
    AuthSession,
    PendingAuthentication,
    RecoveryCode,
    TotpEnrollment,
    User,
)


@pytest.fixture
def rename_target(authenticated, monkeypatch):
    client, sessions, headers = authenticated
    with sessions() as db:
        user = db.scalar(select(User))
        user.username = operator.EXPECTED_USERNAME
        identity = user.id
        password_hash = user.password_hash
        roles = [role.id for role in user.roles]
        db.add(
            AgentEnrollment(
                created_by_user_id=identity,
                token_hash=hash_token("fixture-enrollment"),
                expires_at=datetime.now(UTC) + timedelta(minutes=10),
            )
        )
        create_pending_authentication(
            db,
            user,
            required_action="second_factor",
            method="totp",
            source_ip=None,
            user_agent=None,
        )
        db.commit()
    # The production function always checks PostgreSQL identity. SQLite tests
    # replace that single I/O boundary; separate tests cover its exact guard.
    monkeypatch.setattr(operator, "validate_database_identity", lambda db: None)
    return (
        client,
        sessions,
        headers["Authorization"].removeprefix("Bearer "),
        identity,
        password_hash,
        roles,
    )


def test_rename_preserves_identity_relations_and_audits_revocation(rename_target):
    client, sessions, token, identity, password_hash, roles = rename_target
    with sessions() as db:
        previous_display_name = db.get(User, identity).display_name
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == identity))
        enrollment_before = (
            enrollment.id,
            enrollment.secret_ciphertext,
            enrollment.verified_at,
            enrollment.last_accepted_step,
            enrollment.disabled_at,
        )
        recovery_before = [
            (row.id, row.code_hash, row.used_at)
            for row in db.scalars(
                select(RecoveryCode)
                .where(RecoveryCode.user_id == identity)
                .order_by(RecoveryCode.id)
            )
        ]
    with sessions() as db, db.begin():
        assert operator.rename_authenticated_administrator(db, token, str(identity)) == str(
            identity
        )
    # A new SQLAlchemy session must see the persisted changes.
    with sessions() as db:
        user = db.get(User, identity)
        assert user.username == "admin" and user.is_active and user.is_super_admin
        assert user.display_name == "Super Admin"
        assert user.password_hash == password_hash
        assert [role.id for role in user.roles] == roles
        assert user.two_factor_required
        assert db.scalar(select(func.count()).select_from(User)) == 1
        assert db.scalar(select(AgentEnrollment)).created_by_user_id == identity
        assert all(row.revoked_at for row in db.scalars(select(AuthSession)))
        assert all(row.consumed_at for row in db.scalars(select(PendingAuthentication)))
        audit = db.scalar(
            select(AuditLog).where(AuditLog.action == "operator.local_super_admin_renamed")
        )
        assert audit.actor_user_id == identity and audit.target_id == str(identity)
        assert audit.metadata_json["previous_username"] == operator.EXPECTED_USERNAME
        assert audit.metadata_json["previous_display_name"] == previous_display_name
        assert audit.metadata_json["display_name"] == "Super Admin"
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == identity))
        assert (
            enrollment.id,
            enrollment.secret_ciphertext,
            enrollment.verified_at,
            enrollment.last_accepted_step,
            enrollment.disabled_at,
        ) == enrollment_before
        assert [
            (row.id, row.code_hash, row.used_at)
            for row in db.scalars(
                select(RecoveryCode)
                .where(RecoveryCode.user_id == identity)
                .order_by(RecoveryCode.id)
            )
        ] == recovery_before
        assert token not in str(audit.metadata_json)
        assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.bootstrap_completed"))
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + token}).status_code
        == 401
    )
    old = client.post(
        "/api/v1/auth/login",
        json={
            "username": operator.EXPECTED_USERNAME,
            "password": "CorrectHorse!2345",
        },
    )
    assert old.status_code == 401
    new = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "CorrectHorse!2345"}
    )
    assert new.json()["data"]["authentication_state"] == "second_factor_required"


def test_rename_rollback_is_atomic(rename_target, monkeypatch):
    _, sessions, token, identity, _, _ = rename_target
    with sessions() as db:
        previous_display_name = db.get(User, identity).display_name

    def audit_failure(*args, **kwargs):
        raise RuntimeError("fixture audit failure")

    monkeypatch.setattr(operator, "record_audit", audit_failure)
    with pytest.raises(RuntimeError), sessions() as db, db.begin():
        operator.rename_authenticated_administrator(db, token, str(identity))
    with sessions() as db:
        user = db.get(User, identity)
        assert user.username == operator.EXPECTED_USERNAME
        assert user.display_name == previous_display_name
        assert user.security_generation == db.scalar(select(AuthSession)).security_generation
        assert all(row.revoked_at is None for row in db.scalars(select(AuthSession)))
        assert db.scalar(
            select(PendingAuthentication).where(PendingAuthentication.consumed_at.is_(None))
        )
        assert not db.scalar(
            select(AuditLog).where(AuditLog.action == "operator.local_super_admin_renamed")
        )


@pytest.mark.parametrize(
    "failure",
    [
        "collision",
        "email_collision",
        "disabled",
        "deleted",
        "locked",
        "non_root",
        "wrong_identity",
        "wrong_token",
        "password_only",
        "stale",
        "expired",
        "idle",
        "revoked",
        "locked_session",
        "generation",
    ],
)
def test_rename_fails_closed(rename_target, failure):
    _, sessions, token, identity, _, _ = rename_target
    with sessions() as db:
        user = db.get(User, identity)
        previous_display_name = user.display_name
        session = db.scalar(select(AuthSession))
        if failure in {"collision", "email_collision"}:
            db.add(
                User(
                    username="ADMIN" if failure == "collision" else "ordinary",
                    email="AdMiN" if failure == "email_collision" else None,
                    display_name="Occupied identifier",
                    password_hash="unused",
                    deleted_at=datetime.now(UTC),
                )
            )
        elif failure == "disabled":
            user.is_active = False
        elif failure == "deleted":
            user.deleted_at = datetime.now(UTC)
        elif failure == "locked":
            user.locked_until = datetime.now(UTC) + timedelta(minutes=5)
        elif failure == "non_root":
            user.is_super_admin = False
        elif failure == "wrong_identity":
            identity = "different-identity"
        elif failure == "wrong_token":
            token = "unrecognized-token"
        elif failure == "password_only":
            session.authentication_strength = "password"
        elif failure == "stale":
            session.created_at = datetime.now(UTC) - timedelta(minutes=6)
        elif failure == "expired":
            session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        elif failure == "idle":
            session.last_activity_at = datetime.now(UTC) - timedelta(days=1)
        elif failure == "revoked":
            session.revoked_at = datetime.now(UTC)
        elif failure == "locked_session":
            session.verification_attempt_count = 5
        elif failure == "generation":
            user.security_generation += 1
        db.commit()
    with pytest.raises((operator.LocalRenameError, HTTPException)), sessions() as db, db.begin():
        operator.rename_authenticated_administrator(db, token, str(identity))
    with sessions() as db:
        unchanged = db.scalar(select(User).where(User.username == operator.EXPECTED_USERNAME))
        assert unchanged and unchanged.display_name == previous_display_name
        assert not db.scalar(
            select(AuditLog).where(AuditLog.action == "operator.local_super_admin_renamed")
        )


@pytest.mark.parametrize(
    "url,environment",
    [
        (
            "postgresql+psycopg://lingaasys360_app:private@127.0.0.1:5432/lingaasys360",
            "development",
        ),
        ("postgresql+psycopg://postgres:private@127.0.0.1:5432/lingaasys360", "development"),
        (
            "postgresql+psycopg://lingaasys360_app:private@localhost:5432/lingaasys360",
            "development",
        ),
        (
            "postgresql+psycopg://lingaasys360_app:private@127.0.0.1:5433/lingaasys360",
            "development",
        ),
        ("postgresql+psycopg://lingaasys360_app:private@127.0.0.1:5432/production", "development"),
        (
            "postgresql+psycopg://lingaasys360_app:private@127.0.0.1:5432/lingaasys360?sslmode=disable",
            "development",
        ),
        ("postgresql+psycopg://lingaasys360_app:private@127.0.0.1:5432/lingaasys360", "production"),
    ],
)
def test_local_target_configuration_guard(url, environment):
    settings = Settings(_env_file=None, database_url=url, environment=environment)
    if (
        environment == "development"
        and url.endswith("5432/lingaasys360")
        and "@127.0.0.1" in url
        and "//lingaasys360_app:" in url
    ):
        operator.validate_local_settings(settings)
    else:
        with pytest.raises(operator.LocalRenameError, match="configuration"):
            operator.validate_local_settings(settings)


@pytest.mark.parametrize("index", [None, 0, 1, 2, 3, 4])
def test_actual_postgres_identity_guard(index):
    values = ["lingaasys360", "lingaasys360_app", "127.0.0.1", 5432, "lingaasys360_app"]
    if index is not None:
        values[index] = "unexpected"
    db = SimpleNamespace(
        bind=SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
        execute=lambda query: SimpleNamespace(one=lambda: tuple(values)),
    )
    if index is None:
        operator.validate_database_identity(db)
    else:
        with pytest.raises(operator.LocalRenameError, match="identity"):
            operator.validate_database_identity(db)


def test_identity_guard_rejects_sqlite(api):
    with api[1]() as db, pytest.raises(operator.LocalRenameError, match="PostgreSQL"):
        operator.validate_database_identity(db)


def test_operator_uses_hidden_normal_password_and_mfa_workflow(rename_target, monkeypatch, capsys):
    client, sessions, _, identity, _, _ = rename_target
    answers = iter(["CorrectHorse!2345", client.fixture_recovery_codes.pop()])
    prompts = []

    def hidden(prompt):
        prompts.append(prompt)
        return next(answers)

    class HttpClient:
        def __init__(self, **kwargs):
            assert kwargs["trust_env"] is False and kwargs["follow_redirects"] is False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, **kwargs):
            assert url.startswith(operator.API_URL + "/auth/")
            return client.post("/api/v1" + url.removeprefix(operator.API_URL), **kwargs)

    monkeypatch.setattr(operator.getpass, "getpass", hidden)
    monkeypatch.setattr(operator.httpx, "Client", HttpClient)
    token, confirmed = operator.authenticate_interactively()
    assert confirmed == str(identity) and len(prompts) == 2
    with sessions() as db:
        assert db.get(User, identity).username == operator.EXPECTED_USERNAME
        issued = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
        assert issued.authentication_strength == "mfa"
    assert capsys.readouterr().out == ""


def test_operator_refuses_non_windows_execution(monkeypatch):
    monkeypatch.setattr(operator, "os", SimpleNamespace(name="posix"))
    monkeypatch.setattr(operator.sys, "argv", ["rename-local-admin"])
    with pytest.raises(operator.LocalRenameError, match="Windows-local"):
        operator.main()


def test_root_requirement_survives_false_flag_and_operator_recovery(authenticated):
    _, sessions, _ = authenticated
    with sessions() as db:
        user = db.scalar(select(User))
        user.two_factor_required = False
        assert authentication_action(db, user) == "second_factor"
        reset_user_two_factor(db, user)
        db.commit()
    with sessions() as db:
        user = db.scalar(select(User))
        assert user.two_factor_required
        assert authentication_action(db, user) == "two_factor_enrollment"


@pytest.mark.parametrize(
    "age,strength,required,allowed",
    [
        (0, "mfa", True, True),
        (299, "mfa", True, True),
        (301, "mfa", True, False),
        (-10, "mfa", True, False),
        (0, "password", True, False),
        (0, "password", False, True),
    ],
)
def test_fresh_authentication_window(age, strength, required, allowed):
    session = AuthSession(
        created_at=datetime.now(UTC) - timedelta(seconds=age), authentication_strength=strength
    )
    if allowed:
        freshness.check_recent_authentication(User(), session, require_mfa=required)
    else:
        with pytest.raises(HTTPException) as exc:
            freshness.check_recent_authentication(User(), session, require_mfa=required)
        assert exc.value.status_code == 403


@pytest.mark.parametrize(
    "path,payload",
    [
        ("/api/v1/auth/totp/start", None),
        (
            "/api/v1/auth/password",
            {
                "current_password": "CorrectHorse!2345",
                "new_password": "Another!SecurePassword72",
                "confirm_password": "Another!SecurePassword72",
            },
        ),
        ("/api/v1/agent-enrollments", None),
        ("/api/v1/admin/users", {}),
    ],
)
def test_security_mutations_require_fresh_mfa_but_reads_work(authenticated, path, payload):
    client, sessions, headers = authenticated
    with sessions() as db:
        db.scalar(select(AuthSession)).created_at = datetime.now(UTC) - timedelta(minutes=6)
        db.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 200
    result = client.post(path, headers=headers, json=payload)
    assert result.status_code == 403
    assert result.json()["error"]["code"] == "fresh_mfa_required"


def test_root_required_password_change_needs_mfa_first(authenticated):
    client, sessions, headers = authenticated
    with sessions() as db:
        user = db.scalar(select(User))
        identity, old_hash = user.id, user.password_hash
        user.password_change_required = True
        db.commit()
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    login = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "CorrectHorse!2345"}
    )
    data = login.json()["data"]
    assert data["authentication_state"] == "second_factor_required"
    new_password = "Another!SecurePassword72"
    change = {
        "pending_token": data["pending_token"],
        "new_password": new_password,
        "confirm_password": new_password,
    }
    assert client.post("/api/v1/auth/challenge/password", json=change).status_code == 401
    verified = client.post(
        "/api/v1/auth/challenge/verify",
        json={
            "pending_token": data["pending_token"],
            "code": client.fixture_recovery_codes.pop(),
        },
    ).json()["data"]
    assert verified["authentication_state"] == "password_change_required"
    assert verified["access_token"] is None
    with sessions() as db:
        assert db.get(User, identity).password_hash == old_hash
    change["pending_token"] = verified["pending_token"]
    changed = client.post("/api/v1/auth/challenge/password", json=change)
    assert changed.status_code == 200
    assert changed.json()["data"]["authentication_state"] == "authenticated"
    with sessions() as db:
        assert db.get(User, identity).password_hash != old_hash
    assert client.post("/api/v1/auth/challenge/password", json=change).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": "CorrectHorse!2345"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": new_password}
        ).json()["data"]["authentication_state"]
        == "second_factor_required"
    )


def test_root_password_continuation_is_short_lived(authenticated):
    client, sessions, _ = authenticated
    with sessions() as db:
        user = db.scalar(select(User))
        user.password_change_required = True
        token, pending = create_pending_authentication(
            db,
            user,
            required_action="password_change",
            method="mfa",
            source_ip=None,
            user_agent=None,
        )
        pending.created_at = datetime.now(UTC) - timedelta(minutes=6)
        pending.expires_at = datetime.now(UTC) + timedelta(minutes=3)
        db.commit()
    result = client.post(
        "/api/v1/auth/challenge/password",
        json={
            "pending_token": token,
            "new_password": "Another!SecurePassword72",
            "confirm_password": "Another!SecurePassword72",
        },
    )
    assert result.status_code == 401


def test_root_recovery_enrollment_then_password_change(authenticated):
    from urllib.parse import parse_qs, urlparse

    from app.domains.auth.service import _totp_code

    client, sessions, _ = authenticated
    with sessions() as db:
        user = db.scalar(select(User))
        reset_user_two_factor(db, user)
        user.password_change_required = True
        db.commit()
    login = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "CorrectHorse!2345"}
    ).json()["data"]
    assert login["authentication_state"] == "two_factor_enrollment_required"
    setup = client.post(
        "/api/v1/auth/challenge/totp/start", json={"pending_token": login["pending_token"]}
    )
    secret = parse_qs(urlparse(setup.json()["data"]["otpauth_uri"]).query)["secret"][0]
    verified = client.post(
        "/api/v1/auth/challenge/totp/verify",
        json={
            "pending_token": login["pending_token"],
            "code": _totp_code(secret, int(__import__("time").time()) // 30),
        },
    )
    data = verified.json()["data"]
    assert data["authentication_state"] == "password_change_required"
    assert len(data["recovery_codes"]) == 10
    assert data["access_token"] is None
    assert "set-cookie" not in verified.headers
    changed = client.post(
        "/api/v1/auth/challenge/password",
        json={
            "pending_token": data["pending_token"],
            "new_password": "Another!SecurePassword72",
            "confirm_password": "Another!SecurePassword72",
        },
    )
    assert changed.status_code == 200
    assert changed.json()["data"]["authentication_state"] == "authenticated"
