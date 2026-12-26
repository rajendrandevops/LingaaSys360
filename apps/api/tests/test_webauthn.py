"""Real cryptographic synthetic authenticators; isolated DB, no private material logged."""

import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import select
from webauthn.helpers import bytes_to_base64url as enc

from app.core.config import get_settings
from app.domains.auth import service
from app.domains.auth.webauthn_models import WebAuthnChallenge, WebAuthnCredential
from app.models.entities import AuthSession, TotpEnrollment, User

BASE = "/api/v1/auth/webauthn"
LOGIN = "/api/v1/auth/challenge/webauthn"


class Authenticator:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.id = secrets.token_bytes(32)
        self.count = 0

    def response(
        self,
        options,
        *,
        register=False,
        origin="https://localhost:5173",
        rp="localhost",
        uv=True,
        handle=None,
    ):
        client = json.dumps(
            {
                "type": "webauthn.create" if register else "webauthn.get",
                "challenge": options["publicKey"]["challenge"],
                "origin": origin,
            }
        ).encode()
        self.count += 1
        data = (
            hashlib.sha256(rp.encode()).digest()
            + bytes([1 | (4 if uv else 0) | (64 if register else 0)])
            + self.count.to_bytes(4, "big")
        )
        if register:
            numbers = self.key.public_key().public_numbers()
            cose = {
                1: 2,
                3: -7,
                -1: 1,
                -2: numbers.x.to_bytes(32, "big"),
                -3: numbers.y.to_bytes(32, "big"),
            }
            data += bytes(16) + len(self.id).to_bytes(2, "big") + self.id + cbor2.dumps(cose)
            response = {
                "clientDataJSON": enc(client),
                "attestationObject": enc(
                    cbor2.dumps({"fmt": "none", "authData": data, "attStmt": {}})
                ),
            }
        else:
            signature = self.key.sign(
                data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256())
            )
            response = {
                "clientDataJSON": enc(client),
                "authenticatorData": enc(data),
                "signature": enc(signature),
                "userHandle": handle,
            }
        return {
            "id": enc(self.id),
            "rawId": enc(self.id),
            "type": "public-key",
            "response": response,
        }


@pytest.fixture
def gated(api, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "webauthn_enabled", True)
    monkeypatch.setattr(cfg, "allowed_origins", ["https://localhost:5173"])
    from auth_helpers import finish_fixture_mfa

    client, sessions = api
    # Preserve 256 random bits without accidentally embedding identity words
    # such as "MFA", which the real password policy correctly rejects.
    client.webauthn_test_password = secrets.token_hex(32) + "!aA7"
    result = client.post(
        "/api/v1/bootstrap",
        json={
            "username": "admin",
            "display_name": "Private MFA Fixture",
            "password": client.webauthn_test_password,
            "confirm_password": client.webauthn_test_password,
        },
    )
    assert result.status_code == 201
    login = finish_fixture_mfa(
        client,
        client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": client.webauthn_test_password},
        ),
    )
    return client, sessions, {"Authorization": "Bearer " + login.json()["data"]["access_token"]}


def proof(client, headers):
    result = client.post(
        BASE + "/proof/code", headers=headers, json={"code": client.fixture_recovery_codes.pop()}
    )
    assert result.status_code == 200
    return result.json()["data"]


def enroll(gated):
    client, sessions, headers = gated
    options = client.post(
        BASE + "/registration/options", headers=headers, json=proof(client, headers)
    )
    assert options.status_code == 200
    options = options.json()["data"]
    auth = Authenticator()
    verified = client.post(
        BASE + "/registration/verify",
        headers=headers,
        json={
            "challenge_id": options["challenge_id"],
            "credential": auth.response(options, register=True),
        },
    )
    assert verified.status_code == 200
    client.fixture_recovery_codes = verified.json()["data"]["recovery_codes"]
    return auth


def login_options(client):
    login = client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": client.webauthn_test_password}
    )
    assert login.status_code == 200
    assert login.json()["data"]["method"] == "webauthn"
    pending = login.json()["data"]["pending_token"]
    result = client.post(LOGIN + "/options", json={"pending_token": pending})
    assert result.status_code == 200
    return pending, result.json()["data"]


def assertion(client, auth, pending, options, **kwargs):
    return client.post(
        LOGIN + "/verify",
        json={
            "pending_token": pending,
            "challenge_id": options["challenge_id"],
            "credential": auth.response(options, **kwargs),
        },
    )


def test_gate_off_and_anonymous(authenticated):
    client, _, headers = authenticated
    assert client.post(BASE + "/proof/options", headers=headers).status_code == 503
    assert (
        client.get("/api/v1/auth/two-factor/methods", headers=headers).json()["data"]["webauthn"]
        is False
    )


def test_registration_login_replay_and_no_private_key(gated):
    client, sessions, headers = gated
    auth = enroll(gated)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    pending, options = login_options(client)
    response = assertion(client, auth, pending, options)
    assert response.status_code == 200
    assert response.json()["data"]["authentication_state"] == "authenticated"
    assert assertion(client, auth, pending, options).status_code == 401
    with sessions() as db:
        credential = db.scalar(select(WebAuthnCredential))
        assert credential.public_key and not hasattr(credential, "private_key")
        assert db.scalar(select(TotpEnrollment)).disabled_at
        assert db.scalar(select(User)).two_factor_method == "webauthn"


@pytest.mark.parametrize(
    "bad",
    [
        {"origin": "https://evil.example"},
        {"rp": "evil.example"},
        {"uv": False},
        {"handle": enc(uuid.uuid4().bytes)},
    ],
)
def test_assertion_binding_and_uv(gated, bad):
    client, _, _ = gated
    auth = enroll(gated)
    pending, options = login_options(client)
    assert assertion(client, auth, pending, options, **bad).status_code == 400
    assert assertion(client, auth, pending, options).status_code == 401


@pytest.mark.parametrize(
    "bad", [{"origin": "https://evil.example"}, {"rp": "evil.example"}, {"uv": False}]
)
def test_failed_registration_preserves_old_factor(gated, bad):
    client, sessions, headers = gated
    options = client.post(
        BASE + "/registration/options", headers=headers, json=proof(client, headers)
    ).json()["data"]
    result = client.post(
        BASE + "/registration/verify",
        headers=headers,
        json={
            "challenge_id": options["challenge_id"],
            "credential": Authenticator().response(options, register=True, **bad),
        },
    )
    assert result.status_code == 400
    with sessions() as db:
        assert db.scalar(select(User)).two_factor_method == "totp"
        assert not db.scalar(select(TotpEnrollment)).disabled_at
        assert not db.scalar(select(WebAuthnCredential))


def test_expiry_password_prerequisite_and_wrong_pending(gated):
    client, sessions, _ = gated
    auth = enroll(gated)
    assert client.post(LOGIN + "/options", json={"pending_token": "x" * 40}).status_code == 401
    pending, options = login_options(client)
    other, _ = login_options(client)
    assert assertion(client, auth, other, options).status_code == 401
    with sessions() as db:
        row = db.get(WebAuthnChallenge, uuid.UUID(options["challenge_id"]))
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert assertion(client, auth, pending, options).status_code == 401


def test_switch_requires_current_factor_and_fresh_session(gated):
    client, sessions, headers = gated
    assert (
        client.post(
            BASE + "/registration/options", headers=headers, json={"proof_id": str(uuid.uuid4())}
        ).status_code
        == 401
    )
    assert (
        client.post(BASE + "/proof/code", headers=headers, json={"code": "000000"}).status_code
        == 400
    )
    with sessions() as db:
        db.scalar(select(AuthSession)).created_at = datetime.now(UTC) - timedelta(minutes=6)
        db.commit()
    assert (
        client.post(BASE + "/proof/code", headers=headers, json={"code": "000000"}).status_code
        == 403
    )


def test_recovery_and_verified_migration_to_totp(gated):
    client, sessions, _ = gated
    auth = enroll(gated)
    pending, options = login_options(client)
    response = assertion(client, auth, pending, options)
    headers = {"Authorization": "Bearer " + response.json()["data"]["access_token"]}
    assert client.post("/api/v1/auth/totp/start", headers=headers).status_code == 409
    options = client.post(BASE + "/proof/options", headers=headers).json()["data"]
    grant = client.post(
        BASE + "/proof/verify",
        headers=headers,
        json={"challenge_id": options["challenge_id"], "credential": auth.response(options)},
    ).json()["data"]
    setup = client.post(BASE + "/totp/start", headers=headers, json=grant)
    assert setup.status_code == 200
    assert client.post(BASE + "/totp/start", headers=headers, json=grant).status_code == 403
    with sessions() as db:
        assert db.scalar(select(User)).two_factor_method == "webauthn"
        assert not db.scalar(select(WebAuthnCredential)).revoked_at
    secret = parse_qs(urlparse(setup.json()["data"]["otpauth_uri"]).query)["secret"][0]
    response = client.post(
        "/api/v1/auth/totp/verify",
        headers=headers,
        json={"code": service._totp_code(secret, int(service.time.time()) // 30)},
    )
    assert response.status_code == 200
    with sessions() as db:
        assert db.scalar(select(User)).two_factor_method == "totp"
        assert db.scalar(select(WebAuthnCredential)).revoked_at


def test_one_use_recovery_login_old_totp_denied(gated):
    client, _, _ = gated
    enroll(gated)
    pending, _ = login_options(client)
    code = client.fixture_recovery_codes.pop()
    response = client.post(
        "/api/v1/auth/challenge/verify", json={"pending_token": pending, "code": code}
    )
    assert response.status_code == 200
    pending, _ = login_options(client)
    assert (
        client.post(
            "/api/v1/auth/challenge/verify", json={"pending_token": pending, "code": code}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/auth/challenge/verify", json={"pending_token": pending, "code": "123456"}
        ).status_code
        == 400
    )


def test_body_limit_csrf_and_locked_attempts(gated):
    client, _, headers = gated
    assert (
        client.post(BASE + "/proof/code", headers=headers, json={"code": "x" * 40000}).status_code
        == 413
    )
    token = headers["Authorization"].split()[1]
    assert (
        client.post(
            BASE + "/proof/options",
            cookies={"lingaasys_session": token},
            headers={"Origin": "https://evil.example"},
        ).status_code
        == 403
    )
    for _ in range(5):
        assert (
            client.post(BASE + "/proof/code", headers=headers, json={"code": "000000"}).status_code
            == 400
        )
    assert (
        client.post(BASE + "/proof/code", headers=headers, json={"code": "000000"}).status_code
        == 401
    )


@pytest.mark.parametrize(
    "shape", [{}, {"id": []}, {"id": "x", "rawId": "x", "type": "public-key", "response": []}]
)
def test_malformed_credentials_rejected_without_server_errors(gated, shape):
    client, _, headers = gated
    result = client.post(
        BASE + "/registration/verify",
        headers=headers,
        json={"challenge_id": str(uuid.uuid4()), "credential": shape},
    )
    assert result.status_code == 422


def test_counters_signatures_and_cross_origin_are_verified(gated):
    client, _, _ = gated
    auth = enroll(gated)
    pending, options = login_options(client)
    assert assertion(client, auth, pending, options).status_code == 200
    pending, options = login_options(client)
    auth.count = 0
    assert assertion(client, auth, pending, options).status_code == 400
    pending, options = login_options(client)
    auth.count = 5
    credential = auth.response(options)
    credential["response"]["signature"] = enc(secrets.token_bytes(64))
    assert (
        client.post(
            LOGIN + "/verify",
            json={
                "pending_token": pending,
                "challenge_id": options["challenge_id"],
                "credential": credential,
            },
        ).status_code
        == 400
    )
    pending, options = login_options(client)
    credential = auth.response(options)
    from webauthn.helpers import base64url_to_bytes

    client_data = json.loads(base64url_to_bytes(credential["response"]["clientDataJSON"]))
    client_data["crossOrigin"] = True
    credential["response"]["clientDataJSON"] = enc(json.dumps(client_data).encode())
    assert (
        client.post(
            LOGIN + "/verify",
            json={
                "pending_token": pending,
                "challenge_id": options["challenge_id"],
                "credential": credential,
            },
        ).status_code
        == 400
    )


def test_credential_cannot_be_shared_and_grant_single_use(gated):
    client, sessions, headers = gated
    grant = proof(client, headers)
    options = client.post(BASE + "/registration/options", headers=headers, json=grant).json()[
        "data"
    ]
    assert (
        client.post(BASE + "/registration/options", headers=headers, json=grant).status_code == 403
    )
    auth = Authenticator()
    # Existing retired credential IDs remain reserved; no account can share them.
    with sessions() as db:
        user = db.scalar(select(User))
        db.add(
            WebAuthnCredential(
                user_id=user.id,
                credential_id=enc(auth.id),
                public_key=b"fixture-public-key",
                sign_count=0,
                created_at=datetime.now(UTC),
                revoked_at=datetime.now(UTC),
            )
        )
        db.commit()
    assert (
        client.post(
            BASE + "/registration/verify",
            headers=headers,
            json={
                "challenge_id": options["challenge_id"],
                "credential": auth.response(options, register=True),
            },
        ).status_code
        == 400
    )
    with sessions() as db:
        assert db.scalar(select(User)).two_factor_method == "totp"


def test_http_or_unapproved_origin_configuration_fails_closed(gated, monkeypatch):
    client, _, headers = gated
    monkeypatch.setattr(get_settings(), "webauthn_origin", "http://localhost:5173")
    assert client.post(BASE + "/proof/options", headers=headers).status_code == 503


def test_cancel_totp_replacement_preserves_passkey_and_mandatory_mfa(gated):
    client, sessions, _ = gated
    auth = enroll(gated)
    pending, options = login_options(client)
    result = assertion(client, auth, pending, options)
    headers = {"Authorization": "Bearer " + result.json()["data"]["access_token"]}
    grant = proof(client, headers)
    assert client.post(BASE + "/totp/start", headers=headers, json=grant).status_code == 200
    assert client.post("/api/v1/auth/totp/cancel", headers=headers).status_code == 200
    assert (
        client.post(
            "/api/v1/auth/totp/disable", headers=headers, json={"code": "123456"}
        ).status_code
        == 409
    )
    with sessions() as db:
        assert db.scalar(select(User)).two_factor_method == "webauthn"
        assert db.scalar(select(User)).two_factor_required


def test_concurrent_credential_conflict_rolls_back_old_factor(gated, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    from app.domains.auth import webauthn_service

    client, sessions, headers = gated
    options = client.post(
        BASE + "/registration/options", headers=headers, json=proof(client, headers)
    ).json()["data"]
    auth = Authenticator()

    def collision(db, user):
        db.flush()
        raise IntegrityError("redacted fixture conflict", None, Exception())

    monkeypatch.setattr(webauthn_service, "invalidate_security", collision)
    result = client.post(
        BASE + "/registration/verify",
        headers=headers,
        json={
            "challenge_id": options["challenge_id"],
            "credential": auth.response(options, register=True),
        },
    )
    assert result.status_code == 409
    with sessions() as db:
        assert db.scalar(select(User)).two_factor_method == "totp"
        assert not db.scalar(select(TotpEnrollment)).disabled_at
        assert not db.scalar(select(WebAuthnCredential))
        assert not db.scalar(select(AuthSession)).revoked_at
        assert db.get(WebAuthnChallenge, uuid.UUID(options["challenge_id"])).consumed_at
