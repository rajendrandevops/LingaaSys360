"""Authentication contracts; all accounts and database records are fixture-local."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from app.core.security import hash_password, hash_token, protect_secret
from app.domains.auth import service
from app.domains.auth.recovery import reset_user_two_factor
from app.models.entities import (
    AuthSession,
    PendingAuthentication,
    RecoveryCode,
    TotpEnrollment,
    User,
)

PASSWORD = "Isolated!Passphrase7249"


@pytest.fixture
def clock(monkeypatch):
    value = [2_000_000_000]
    monkeypatch.setattr(service.time, "time", lambda: value[0])
    return value


def account(api, *, required=True, password_change=False, method=None):
    client, sessions = api
    with sessions() as db:
        user = User(
            username="mfa-test",
            display_name="Isolated MFA",
            password_hash=hash_password(PASSWORD),
            two_factor_required=required,
            password_change_required=password_change,
            two_factor_method=method,
        )
        db.add(user)
        db.commit()
        user_id = user.id
    return client, sessions, user_id


def login(client, password=PASSWORD):
    return client.post("/api/v1/auth/login", json={"username": "mfa-test", "password": password})


def start(client, token):
    response = client.post("/api/v1/auth/challenge/totp/start", json={"pending_token": token})
    assert response.status_code == 200
    return parse_qs(urlparse(response.json()["data"]["otpauth_uri"]).query)["secret"][0]


def confirm(client, token, secret, clock):
    return client.post(
        "/api/v1/auth/challenge/totp/verify",
        json={"pending_token": token, "code": service._totp_code(secret, clock[0] // 30)},
    )


def complete(api, clock):
    client, sessions, user_id = account(api)
    data = login(client).json()["data"]
    secret = start(client, data["pending_token"])
    result = confirm(client, data["pending_token"], secret, clock)
    assert result.status_code == 200
    return client, sessions, user_id, secret, result.json()["data"]


def test_required_unenrolled_has_no_session_and_enrollment_is_single_use(api, clock):
    client, sessions, user_id = account(api)
    data = login(client).json()["data"]
    assert data["authentication_state"] == "two_factor_enrollment_required"
    assert data["access_token"] is None
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {data['pending_token']}"}
        ).status_code
        == 401
    )
    with sessions() as db:
        assert db.query(AuthSession).count() == 0
    secret = start(client, data["pending_token"])
    result = confirm(client, data["pending_token"], secret, clock)
    assert result.status_code == 200
    assert len(result.json()["data"]["recovery_codes"]) == 10
    assert confirm(client, data["pending_token"], secret, clock).status_code == 401
    with sessions() as db:
        user = db.get(User, user_id)
        session = db.query(AuthSession).one()
        assert user.two_factor_required is True
        assert session.authentication_strength == "mfa"
        assert session.security_generation == user.security_generation == 1
        assert db.query(RecoveryCode).count() == 10


def test_password_change_transitions_to_enrollment_and_consumes_old_token(api, clock):
    client, sessions, _ = account(api, password_change=True)
    pending = login(client).json()["data"]
    assert pending["authentication_state"] == "password_change_required"
    payload = {
        "pending_token": pending["pending_token"],
        "new_password": "Another!Passphrase8361",
        "confirm_password": "Another!Passphrase8361",
    }
    response = client.post("/api/v1/auth/challenge/password", json=payload)
    assert response.status_code == 200
    assert response.json()["data"]["authentication_state"] == "two_factor_enrollment_required"
    assert response.json()["data"]["access_token"] is None
    assert client.post("/api/v1/auth/challenge/password", json=payload).status_code == 401
    with sessions() as db:
        assert db.query(AuthSession).count() == 0


@pytest.mark.parametrize("method", ["email", "sms", "unknown", "totp"])
def test_unsupported_or_inconsistent_method_fails_closed(api, method):
    client, sessions, _ = account(api, method=method)
    response = login(client)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "mfa_recovery_required"
    with sessions() as db:
        assert db.query(AuthSession).count() == 0
        assert db.query(PendingAuthentication).count() == 0


def test_optional_unenrolled_can_login_but_voluntary_totp_requires_verification(api, clock):
    client, sessions, user_id = account(api, required=False)
    data = login(client).json()["data"]
    assert data["authentication_state"] == "authenticated"
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    setup = client.post("/api/v1/auth/totp/start", headers=headers).json()["data"]
    secret = parse_qs(urlparse(setup["otpauth_uri"]).query)["secret"][0]
    response = client.post(
        "/api/v1/auth/totp/verify",
        headers=headers,
        json={"code": service._totp_code(secret, clock[0] // 30)},
    )
    assert response.status_code == 200
    with sessions() as db:
        assert db.get(User, user_id).two_factor_required is False
    assert login(client).json()["data"]["authentication_state"] == "second_factor_required"


def test_reset_preserves_requirement_and_rejects_old_sessions_and_challenges(api, clock):
    client, sessions, user_id, _, data = complete(api, clock)
    pending = login(client).json()["data"]["pending_token"]
    with sessions() as db:
        reset_user_two_factor(db, db.get(User, user_id))
        db.commit()
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/challenge/verify", json={"pending_token": pending, "code": "123456"}
        ).status_code
        == 401
    )
    assert login(client).json()["data"]["authentication_state"] == "two_factor_enrollment_required"


def test_mandatory_self_disable_rejected(api, clock):
    client, sessions, user_id, secret, data = complete(api, clock)
    clock[0] += 30
    response = client.post(
        "/api/v1/auth/totp/disable",
        headers={"Authorization": f"Bearer {data['access_token']}"},
        json={"code": service._totp_code(secret, clock[0] // 30)},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "mfa_required"
    with sessions() as db:
        assert db.get(User, user_id).two_factor_required is True
        assert db.query(RecoveryCode).count() == 10


def test_enrollment_cancel_keeps_policy_and_next_login_requires_enrollment(api, clock):
    client, sessions, user_id = account(api)
    token = login(client).json()["data"]["pending_token"]
    secret = start(client, token)
    assert (
        client.post("/api/v1/auth/challenge/totp/cancel", json={"pending_token": token}).status_code
        == 200
    )
    assert confirm(client, token, secret, clock).status_code == 401
    with sessions() as db:
        assert db.get(User, user_id).two_factor_required is True
        assert db.query(AuthSession).count() == 0
    assert login(client).json()["data"]["authentication_state"] == "two_factor_enrollment_required"


def test_enrollment_is_bound_to_challenge_and_restart_invalidates_previous_secret(api, clock):
    client, _, _ = account(api)
    first = login(client).json()["data"]["pending_token"]
    secret = start(client, first)
    second = login(client).json()["data"]["pending_token"]
    assert confirm(client, second, secret, clock).status_code == 409
    new_secret = start(client, second)
    assert confirm(client, first, new_secret, clock).status_code == 409
    assert confirm(client, second, secret, clock).status_code == 400
    assert confirm(client, second, new_secret, clock).status_code == 200


@pytest.mark.parametrize("phase", ["password", "enrollment", "verification"])
def test_expired_challenges_cannot_authenticate(api, clock, phase):
    if phase == "verification":
        client, sessions, _, secret, _ = complete(api, clock)
    else:
        client, sessions, _ = account(api, password_change=phase == "password")
    token = login(client).json()["data"]["pending_token"]
    if phase == "enrollment":
        secret = start(client, token)
    with sessions() as db:
        row = db.scalar(
            select(PendingAuthentication).where(
                PendingAuthentication.token_hash == hash_token(token)
            )
        )
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    if phase == "password":
        response = client.post(
            "/api/v1/auth/challenge/password",
            json={
                "pending_token": token,
                "new_password": "Another!Passphrase8361",
                "confirm_password": "Another!Passphrase8361",
            },
        )
    else:
        path = (
            "/api/v1/auth/challenge/verify"
            if phase == "verification"
            else "/api/v1/auth/challenge/totp/verify"
        )
        response = client.post(
            path, json={"pending_token": token, "code": service._totp_code(secret, clock[0] // 30)}
        )
    assert response.status_code == 401


@pytest.mark.parametrize("phase", ["enrollment", "verification"])
def test_five_failed_attempts_lock_challenge_and_prevent_restart(api, clock, phase):
    if phase == "verification":
        client, sessions, _, secret, _ = complete(api, clock)
    else:
        client, sessions, _ = account(api)
    token = login(client).json()["data"]["pending_token"]
    if phase == "enrollment":
        secret = start(client, token)
    path = (
        "/api/v1/auth/challenge/verify"
        if phase == "verification"
        else "/api/v1/auth/challenge/totp/verify"
    )
    for _ in range(5):
        assert client.post(path, json={"pending_token": token, "code": "BADBAD"}).status_code == 400
    assert (
        client.post(
            path, json={"pending_token": token, "code": service._totp_code(secret, clock[0] // 30)}
        ).status_code
        == 429
    )
    if phase == "enrollment":
        assert (
            client.post(
                "/api/v1/auth/challenge/totp/start", json={"pending_token": token}
            ).status_code
            == 429
        )
    with sessions() as db:
        row = db.scalar(
            select(PendingAuthentication).where(
                PendingAuthentication.token_hash == hash_token(token)
            )
        )
        assert row.attempt_count == 5


def test_totp_replay_rejected_across_challenges_and_recovery_is_single_use(api, clock):
    client, sessions, _, secret, data = complete(api, clock)
    pending = login(client).json()["data"]["pending_token"]
    code = service._totp_code(secret, clock[0] // 30)
    assert (
        client.post(
            "/api/v1/auth/challenge/verify", json={"pending_token": pending, "code": code}
        ).status_code
        == 400
    )
    clock[0] += 30
    code = service._totp_code(secret, clock[0] // 30)
    assert (
        client.post(
            "/api/v1/auth/challenge/verify", json={"pending_token": pending, "code": code}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/auth/challenge/verify", json={"pending_token": pending, "code": code}
        ).status_code
        == 401
    )
    token = login(client).json()["data"]["pending_token"]
    assert (
        client.post(
            "/api/v1/auth/challenge/verify", json={"pending_token": token, "code": code}
        ).status_code
        == 400
    )
    recovery = data["recovery_codes"][0]
    assert (
        client.post(
            "/api/v1/auth/challenge/verify", json={"pending_token": token, "code": recovery.lower()}
        ).status_code
        == 200
    )
    token = login(client).json()["data"]["pending_token"]
    assert (
        client.post(
            "/api/v1/auth/challenge/verify", json={"pending_token": token, "code": recovery}
        ).status_code
        == 400
    )
    with sessions() as db:
        assert db.query(RecoveryCode).filter(RecoveryCode.used_at.is_not(None)).count() == 1


@pytest.mark.parametrize(
    "change",
    [
        "generation",
        "requirement",
        "password_change",
        "legacy_strength",
        "unsupported",
        "password_expired",
    ],
)
def test_sessions_recheck_current_security_policy(api, change):
    client, sessions, user_id = account(api, required=False)
    data = login(client).json()["data"]
    with sessions() as db:
        user = db.get(User, user_id)
        if change == "generation":
            user.security_generation += 1
        elif change == "requirement":
            user.two_factor_required = True
        elif change == "password_change":
            user.password_change_required = True
        elif change == "legacy_strength":
            db.query(AuthSession).one().authentication_strength = "legacy"
        elif change == "unsupported":
            user.two_factor_method = "email"
        else:
            user.password_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"}
        ).status_code
        == 401
    )


def test_factor_replacement_preserves_old_factor_and_recovery_until_confirmation(api, clock):
    client, sessions, _, original, data = complete(api, clock)
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    setup = client.post("/api/v1/auth/totp/start", headers=headers).json()["data"]
    replacement = parse_qs(urlparse(setup["otpauth_uri"]).query)["secret"][0]
    with sessions() as db:
        assert service.stored_totp_secret(db.query(TotpEnrollment).one()) == original
        hashes = {row.code_hash for row in db.query(RecoveryCode)}
    clock[0] += 30
    token = login(client).json()["data"]["pending_token"]
    other = client.post(
        "/api/v1/auth/challenge/verify",
        json={"pending_token": token, "code": service._totp_code(original, clock[0] // 30)},
    )
    assert other.status_code == 200
    response = client.post(
        "/api/v1/auth/totp/verify",
        headers=headers,
        json={"code": service._totp_code(replacement, clock[0] // 30)},
    )
    assert response.status_code == 200
    assert (
        client.post(
            "/api/v1/auth/totp/verify",
            headers=headers,
            json={"code": service._totp_code(replacement, clock[0] // 30)},
        ).status_code
        == 409
    )
    with sessions() as db:
        assert service.stored_totp_secret(db.query(TotpEnrollment).one()) == replacement
        assert hashes.isdisjoint({row.code_hash for row in db.query(RecoveryCode)})
    assert (
        client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {other.json()['data']['access_token']}"},
        ).status_code
        == 401
    )
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200


def test_session_failure_rolls_back_enrollment_and_challenge_consumption(api, clock, monkeypatch):
    client, sessions, _ = account(api)
    token = login(client).json()["data"]["pending_token"]
    secret = start(client, token)
    original = service.create_session

    def fail(*args, **kwargs):
        raise RuntimeError("Synthetic session issuance failure")

    monkeypatch.setattr("app.domains.auth.router.create_session", fail)
    with pytest.raises(RuntimeError, match="Synthetic session issuance failure"):
        confirm(client, token, secret, clock)
    with sessions() as db:
        assert db.query(AuthSession).count() == 0
        assert db.query(RecoveryCode).count() == 0
        assert db.query(TotpEnrollment).one().verified_at is None
        assert db.query(PendingAuthentication).one().consumed_at is None
    monkeypatch.setattr("app.domains.auth.router.create_session", original)
    assert confirm(client, token, secret, clock).status_code == 200


def test_verified_factor_without_method_or_corrupted_secret_fails_closed(api):
    client, sessions, user_id = account(api)
    with sessions() as db:
        db.add(
            TotpEnrollment(
                user_id=user_id,
                secret_ciphertext=protect_secret("JBSWY3DPEHPK3PXP"),
                verified_at=datetime.now(UTC),
            )
        )
        db.commit()
    assert login(client).status_code == 409
    with sessions() as db:
        db.get(User, user_id).two_factor_method = "totp"
        db.query(TotpEnrollment).one().secret_ciphertext = b"not-a-valid-encrypted-secret"
        db.commit()
    assert login(client).status_code == 409


def test_optional_factor_reset_preserves_optional_policy(api, clock):
    client, sessions, user_id = account(api, required=False)
    with sessions() as db:
        reset_user_two_factor(db, db.get(User, user_id))
        db.commit()
        assert db.get(User, user_id).two_factor_required is False
    assert login(client).json()["data"]["authentication_state"] == "authenticated"


def test_required_policy_after_admin_reset_and_disable_routes(authenticated, api, clock):
    client, sessions, admin_headers = authenticated
    _, _, user_id, _, data = complete(api, clock)
    for route in ["reset-2fa", "disable-2fa"]:
        assert (
            client.post(f"/api/v1/admin/users/{user_id}/{route}", headers=admin_headers).status_code
            == 204
        )
        response = login(client).json()["data"]
        assert response["authentication_state"] == "two_factor_enrollment_required"
        assert response["access_token"] is None
        with sessions() as db:
            assert db.get(User, user_id).two_factor_required is True
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"}
        ).status_code
        == 401
    )


def test_enrollment_session_binding_and_setup_expiry(api, clock):
    client, sessions, _ = account(api, required=False)
    first = login(client).json()["data"]["access_token"]
    second = login(client).json()["data"]["access_token"]
    headers = {"Authorization": f"Bearer {first}"}
    other_headers = {"Authorization": f"Bearer {second}"}
    setup = client.post("/api/v1/auth/totp/start", headers=headers).json()["data"]
    secret = parse_qs(urlparse(setup["otpauth_uri"]).query)["secret"][0]
    code = service._totp_code(secret, clock[0] // 30)
    assert (
        client.post(
            "/api/v1/auth/totp/verify", headers=other_headers, json={"code": code}
        ).status_code
        == 409
    )
    with sessions() as db:
        db.query(TotpEnrollment).one().pending_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert (
        client.post("/api/v1/auth/totp/verify", headers=headers, json={"code": code}).status_code
        == 401
    )
    assert client.post("/api/v1/auth/totp/start", headers=headers).status_code == 200


def test_current_generation_password_session_cannot_bypass_verified_totp(api, clock):
    client, sessions, user_id, _, _ = complete(api, clock)
    token = "synthetic-password-only-session"
    with sessions() as db:
        user = db.get(User, user_id)
        db.add(
            AuthSession(
                user_id=user_id,
                token_hash=hash_token(token),
                security_generation=user.security_generation,
                authentication_strength="password",
                expires_at=datetime.now(UTC) + timedelta(minutes=10),
            )
        )
        db.commit()
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 401
    )


def test_optional_setup_attempts_cannot_be_reset_by_restarting(api, clock):
    client, _, _ = account(api, required=False)
    headers = {"Authorization": f"Bearer {login(client).json()['data']['access_token']}"}
    for _ in range(5):
        setup = client.post("/api/v1/auth/totp/start", headers=headers)
        assert setup.status_code == 200
        secret = parse_qs(urlparse(setup.json()["data"]["otpauth_uri"]).query)["secret"][0]
        wrong_code = next(
            f"{n:06}" for n in range(10) if not service._verify_totp(secret, f"{n:06}")
        )
        assert (
            client.post(
                "/api/v1/auth/totp/verify", headers=headers, json={"code": wrong_code}
            ).status_code
            == 400
        )
    assert client.post("/api/v1/auth/totp/start", headers=headers).status_code == 401


@pytest.mark.parametrize("credential", ["recovery", "totp"])
def test_login_session_failure_rolls_back_factor_consumption(api, clock, monkeypatch, credential):
    client, sessions, _, secret, data = complete(api, clock)
    previous_step = clock[0] // 30
    clock[0] += 30
    code = (
        data["recovery_codes"][0]
        if credential == "recovery"
        else service._totp_code(secret, clock[0] // 30)
    )
    token = login(client).json()["data"]["pending_token"]

    def fail(*args, **kwargs):
        raise RuntimeError("Synthetic login session failure")

    monkeypatch.setattr("app.domains.auth.router.create_session", fail)
    with pytest.raises(RuntimeError, match="Synthetic login session failure"):
        client.post(
            "/api/v1/auth/challenge/verify",
            json={"pending_token": token, "code": code},
        )
    with sessions() as db:
        assert db.query(RecoveryCode).filter(RecoveryCode.used_at.is_not(None)).count() == 0
        pending = db.scalar(
            select(PendingAuthentication).where(
                PendingAuthentication.token_hash == hash_token(token)
            )
        )
        assert pending.consumed_at is None
        assert db.query(TotpEnrollment).one().last_accepted_step == previous_step


def test_administrator_policy_change_invalidates_sessions_and_challenges(authenticated, api):
    client, sessions, headers = authenticated
    _, _, user_id = account(api, required=False)
    session_token = login(client).json()["data"]["access_token"]
    response = client.patch(
        f"/api/v1/admin/users/{user_id}", headers=headers, json={"two_factor_required": True}
    )
    assert response.status_code == 200
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {session_token}"}
        ).status_code
        == 401
    )
    enrollment = login(client).json()["data"]["pending_token"]
    assert (
        client.patch(
            f"/api/v1/admin/users/{user_id}", headers=headers, json={"two_factor_required": False}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/auth/challenge/totp/start", json={"pending_token": enrollment}
        ).status_code
        == 401
    )
    with sessions() as db:
        assert db.get(User, user_id).security_generation == 2


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/auth/me",
        "/api/v1/departments",
        "/api/v1/devices",
        "/api/v1/admin/users",
        "/api/v1/monitoring/summary",
    ],
)
def test_pending_tokens_cannot_authorize_application_endpoints(api, path):
    client, _, _ = account(api)
    token = login(client).json()["data"]["pending_token"]
    assert client.get(path, headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_cancelling_mandatory_replacement_preserves_factor_policy_and_codes(api, clock):
    client, sessions, user_id, secret, data = complete(api, clock)
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    assert client.post("/api/v1/auth/totp/start", headers=headers).status_code == 200
    assert (
        client.post("/api/v1/auth/totp/cancel", headers=headers).json()["data"]["status"]
        == "enabled"
    )
    with sessions() as db:
        assert db.get(User, user_id).two_factor_required is True
        assert service.stored_totp_secret(db.query(TotpEnrollment).one()) == secret
        assert db.query(RecoveryCode).count() == 10
    assert login(client).json()["data"]["authentication_state"] == "second_factor_required"


def test_setup_retries_are_idempotent_but_explicit_restart_replaces_secret(api, clock):
    client, sessions, _ = account(api)
    token = login(client).json()["data"]["pending_token"]
    original = start(client, token)
    assert start(client, token) == original
    restarted = client.post(
        "/api/v1/auth/challenge/totp/start", json={"pending_token": token, "restart": True}
    )
    assert restarted.status_code == 200
    secret = parse_qs(urlparse(restarted.json()["data"]["otpauth_uri"]).query)["secret"][0]
    assert secret != original
    assert confirm(client, token, original, clock).status_code == 400
    assert confirm(client, token, secret, clock).status_code == 200
