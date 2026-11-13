"""Bounded passkey qualification; synthetic credentials and memory SQLite only."""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from test_webauthn import BASE, enroll, proof
from test_webauthn import gated as _gated

from app.domains.auth.webauthn_models import WebAuthnChallenge, WebAuthnCredential
from app.domains.auth.webauthn_router import require_schema
from app.models.entities import User


@pytest.fixture
def qualified(api, monkeypatch):
    return _gated.__wrapped__(api, monkeypatch)


@pytest.mark.parametrize(
    "path,body",
    [
        ("/proof/code", {"code": "000000"}),
        ("/proof/options", None),
        ("/proof/verify", {}),
        ("/registration/options", {"proof_id": str(uuid.UUID(int=1))}),
        ("/registration/verify", {}),
        ("/totp/start", {"proof_id": str(uuid.UUID(int=1))}),
    ],
)
def test_enabled_management_routes_require_current_session(qualified, path, body):
    client, _, _ = qualified
    assert client.post(BASE + path, json=body).status_code == 401


@pytest.mark.parametrize("revision", ["f4a83b29d610", "unrecognized", None])
def test_unqualified_revision_refuses_without_database_connection(revision):
    # A narrow unit test of the real guard, not PostgreSQL migration evidence.
    class Catalog:
        def get_bind(self):
            return SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

        def execute(self, statement):
            assert str(statement) == "SELECT version_num FROM alembic_version"
            return SimpleNamespace(scalar_one_or_none=lambda: revision)

    with pytest.raises(HTTPException) as failure:
        require_schema(db=Catalog())
    assert failure.value.status_code == 503
    assert failure.value.detail["code"] == "webauthn_migration_required"


@pytest.mark.parametrize("revision", ["c7f31a9b2e60", "e6b4a92f7c31"])
def test_existing_revision_allowlist_is_explicit(revision):
    db = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
        execute=lambda _: SimpleNamespace(scalar_one_or_none=lambda: revision),
    )
    assert require_schema(db=db) is None


def test_expired_management_proof_cannot_start_replacement(qualified):
    client, sessions, headers = qualified
    grant = proof(client, headers)
    with sessions() as db:
        row = db.get(WebAuthnChallenge, uuid.UUID(grant["proof_id"]))
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    assert (
        client.post(BASE + "/registration/options", headers=headers, json=grant).status_code == 401
    )
    with sessions() as db:
        assert db.scalar(select(User)).two_factor_method == "totp"
        assert db.scalar(select(func.count()).select_from(WebAuthnCredential)) == 0


def test_changed_security_generation_denies_existing_session(qualified):
    client, sessions, headers = qualified
    grant = proof(client, headers)
    with sessions() as db:
        db.scalar(select(User)).security_generation += 1
        db.commit()
    assert (
        client.post(BASE + "/registration/options", headers=headers, json=grant).status_code == 401
    )


def test_no_uncontracted_credential_management_endpoints(qualified):
    client, sessions, headers = qualified
    enroll(qualified)
    # The original session was revoked on enrollment. Even an invented route
    # must not be mistaken for a supported credential-management contract.
    routes = client.app.openapi()["paths"]
    assert not any("/webauthn/credentials" in path for path in routes)
    assert (
        client.delete(BASE + "/credentials/" + str(uuid.uuid4()), headers=headers).status_code
        == 404
    )
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(WebAuthnCredential)) == 1
        assert db.scalar(select(WebAuthnCredential)).revoked_at is None
