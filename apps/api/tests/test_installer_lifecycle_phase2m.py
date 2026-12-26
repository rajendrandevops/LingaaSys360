"""SOURCE CONTRACT tests with explicit memory adapter, NOT PG qualification."""

import base64
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateIndex, CreateTable

from app.core.security import hash_token
from app.domains.installer_lifecycle import service
from app.domains.installer_lifecycle.models import (
    InstallerOperation,
    InstallerPolicy,
    InstallerReceipt,
    InstallerStart,
)
from app.domains.installer_lifecycle.schemas import BrokerCall, Issue, SignedMessage
from app.models.entities import AgentEnrollment, AuthSession, Device, User


@pytest.fixture
def contract(authenticated, monkeypatch):
    client, sessions, headers = authenticated
    # The real runtime refuses SQLite. Only these explicitly named source tests
    # substitute the dialect/clock boundary; no concurrency/durability inference.
    monkeypatch.setattr(service, "require_postgresql", lambda db: None)
    monkeypatch.setattr(service, "clock", lambda db: datetime.now(UTC))
    key = ec.generate_private_key(ec.SECP256R1())
    with sessions() as db:
        db.add(
            InstallerPolicy(
                id=1,
                revision=1,
                enabled=True,
                broker_key_pem=key.public_key()
                .public_bytes(
                    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
                )
                .decode(),
            )
        )
        db.commit()
    return client, sessions, headers, key


def approve(contract, kind="install"):
    _, sessions, _, _ = contract
    with sessions() as db:
        user = db.scalar(select(User).where(User.is_super_admin.is_(True)))
        session = db.scalar(
            select(AuthSession).where(
                AuthSession.user_id == user.id, AuthSession.authentication_strength == "mfa"
            )
        )
        device = None
        if kind != "install":
            device = Device(
                device_uid=str(uuid.uuid4()),
                hostname="synthetic",
                agent_credential_hash=hash_token("synthetic-device-only"),
            )
            db.add(device)
            db.flush()
        request = Issue(
            request_id=uuid.uuid4(),
            machine_id=uuid.uuid4(),
            kind=kind,
            package_sha256="a" * 64,
            device_id=device.id if device else None,
        )
        row = service.issue(db, request, user, session)
        db.commit()
        return row.id, request


def signed(
    contract, operation, *, action="start", claim_id=None, receipt_id=None, outcome=None, **changes
):
    _, sessions, _, key = contract
    with sessions() as db:
        row = db.get(InstallerOperation, operation)
        values = dict(
            operation_id=row.id,
            claim_id=claim_id or uuid.uuid4(),
            machine_id=row.machine_id,
            package_sha256=row.package_sha256,
            kind=row.kind,
            action=action,
            issued_at=int(time.time()),
            expires_at=int(time.time()) + 30,
            device_id=row.device_id,
            device_uid=row.device_uid,
            receipt_id=receipt_id,
            outcome=outcome,
        )
        values.update(changes)
        msg = SignedMessage(**values)
        signature = base64.b64encode(
            key.sign(service.canonical(msg), ec.ECDSA(hashes.SHA256()))
        ).decode()
        return BrokerCall(
            message=msg,
            signature=signature,
            device_credential="synthetic-device-only" if row.device_id else None,
        )


def test_default_dialect_refused(authenticated):
    _, sessions, _ = authenticated
    with sessions() as db, pytest.raises(HTTPException) as exc:
        service.require_postgresql(db)
    assert exc.value.status_code == 503


def test_unauthenticated_issuance(api):
    client, _ = api
    assert client.post("/api/v1/installer-lifecycle/operations", json={}).status_code == 401


@pytest.mark.parametrize("kind", ["install", "remove", "repair", "upgrade", "feature"])
def test_one_start_and_idempotent_reconciliation(contract, kind):
    op, _ = approve(contract, kind)
    call = signed(contract, op)
    _, sessions, _, _ = contract
    for _ in range(2):
        with sessions() as db:
            row = service.claim(db, call)
            assert service.describe(row)["execution_allowed"] is False
            db.commit()
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(InstallerStart)) == 1
        assert db.get(InstallerOperation, op).version == 1
        with pytest.raises(HTTPException):
            service.claim(db, signed(contract, op))


@pytest.mark.parametrize(
    "change",
    [
        "expired",
        "revoked",
        "policy",
        "issuer",
        "session",
        "generation",
        "credential",
        "uid",
        "mfa_age",
        "mfa_strength",
    ],
)
def test_actual_start_revalidates_authority(contract, change):
    op, _ = approve(contract, "remove")
    call = signed(contract, op)
    _, sessions, _, _ = contract
    with sessions() as db:
        row = db.get(InstallerOperation, op)
        if change == "expired":
            row.created_at = datetime.now(UTC) - timedelta(minutes=6)
            row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        if change == "revoked":
            row.revoked_at = datetime.now(UTC)
        if change == "policy":
            db.get(InstallerPolicy, 1).revision += 1
        if change == "issuer":
            db.get(User, row.issuer_id).is_super_admin = False
        if change == "session":
            db.get(AuthSession, row.session_id).revoked_at = datetime.now(UTC)
        if change == "generation":
            db.get(User, row.issuer_id).security_generation += 1
        if change == "credential":
            db.get(Device, row.device_id).agent_credential_hash = hash_token("rotated")
        if change == "uid":
            db.get(Device, row.device_id).device_uid = "drifted"
        if change == "mfa_age":
            db.get(AuthSession, row.session_id).created_at = datetime.now(UTC) - timedelta(
                minutes=6
            )
        if change == "mfa_strength":
            db.get(AuthSession, row.session_id).authentication_strength = "password"
        db.commit()
    with sessions() as db:
        with pytest.raises(HTTPException):
            service.claim(db, call)
        assert db.scalar(select(func.count()).select_from(InstallerStart)) == 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("kind", "repair"),
        ("machine_id", uuid.uuid4()),
        ("package_sha256", "b" * 64),
        ("issued_at", int(time.time()) + 120),
        ("expires_at", int(time.time()) - 1),
    ],
)
def test_signed_wrong_scope_and_freshness(contract, field, value):
    op, _ = approve(contract)
    with contract[1]() as db, pytest.raises(HTTPException):
        service.claim(db, signed(contract, op, **{field: value}))


def test_bad_signature_and_missing_device_credential(contract):
    op, _ = approve(contract, "remove")
    call = signed(contract, op)
    call.signature = base64.b64encode(b"x" * 70).decode()
    with contract[1]() as db, pytest.raises(HTTPException):
        service.claim(db, call)
    call = signed(contract, op)
    call.device_credential = None
    with contract[1]() as db, pytest.raises(HTTPException):
        service.claim(db, call)


@pytest.mark.parametrize("state", ["completion_pending", "failed", "recovery_required"])
def test_outcomes_are_idempotent_and_never_success(contract, state):
    op, _ = approve(contract)
    call = signed(contract, op)
    with contract[1]() as db:
        service.claim(db, call)
        db.commit()
    receipt = signed(
        contract,
        op,
        action="outcome",
        claim_id=call.message.claim_id,
        receipt_id=uuid.uuid4(),
        outcome=state,
    )
    for _ in range(2):
        with contract[1]() as db:
            row = service.outcome(db, receipt)
            assert row.state == state
            assert service.describe(row)["installation_success"] is False
            db.commit()
    with contract[1]() as db:
        assert db.scalar(select(func.count()).select_from(InstallerReceipt)) == 1
        with pytest.raises(HTTPException):
            service.claim(db, signed(contract, op))


def test_rollback_leaves_no_start_or_state_transition(contract):
    op, _ = approve(contract)
    with contract[1]() as db:
        service.claim(db, signed(contract, op))
        db.rollback()
    with contract[1]() as db:
        assert db.get(InstallerOperation, op).state == "approved"
        assert db.scalar(select(func.count()).select_from(InstallerStart)) == 0


def test_revocation_after_start_retains_claim_and_blocks_retry(contract):
    op, _ = approve(contract)
    call = signed(contract, op)
    with contract[1]() as db:
        service.claim(db, call)
        db.commit()
    with contract[1]() as db:
        row = db.get(InstallerOperation, op)
        service.revoke(db, op, db.get(User, row.issuer_id))
        db.commit()
        assert row.state == "recovery_required"
        assert db.get(InstallerStart, op)


@pytest.mark.parametrize("existing_device", [False, True])
def test_fresh_binding_preserves_existing_enrollment_contract(contract, existing_device):
    op, _ = approve(contract)
    call = signed(contract, op)
    with contract[1]() as db:
        service.claim(db, call)
        row = db.get(InstallerOperation, op)
        device = Device(
            device_uid=str(uuid.uuid4()),
            hostname="synthetic",
            agent_credential_hash=hash_token("new-only"),
            enrollment_status="unassigned",
        )
        if existing_device:
            device.first_seen_at = datetime.now(UTC) - timedelta(days=1)
        db.add(device)
        db.flush()
        db.add(
            AgentEnrollment(
                token_hash=hash_token(str(uuid.uuid4())),
                created_by_user_id=row.issuer_id,
                device_id=device.id,
                consumed_at=datetime.now(UTC),
                expires_at=datetime.now(UTC) + timedelta(minutes=1),
            )
        )
        db.commit()
        did, uid = device.id, device.device_uid
    bind_call = signed(
        contract, op, action="bind", claim_id=call.message.claim_id, device_id=did, device_uid=uid
    )
    from pydantic import SecretStr

    bind_call.device_credential = SecretStr("new-only")
    with contract[1]() as db:
        if existing_device:
            with pytest.raises(HTTPException):
                service.bind(db, bind_call)
            assert db.get(InstallerOperation, op).device_id is None
            return
        row = service.bind(db, bind_call)
        db.commit()
        assert row.device_id == did and row.device_uid == uid


def test_database_uniqueness_not_only_process_memory(contract):
    op, _ = approve(contract)
    call = signed(contract, op)
    with contract[1]() as db:
        service.claim(db, call)
        db.commit()
    with contract[1]() as db:
        db.add(
            InstallerStart(
                operation_id=op,
                claim_id=uuid.uuid4(),
                request_digest="f" * 64,
                started_at=datetime.now(UTC),
            )
        )
        with pytest.raises(IntegrityError):
            db.flush()


def test_postgresql_sql_contains_lock_and_partial_uniqueness():
    dialect = postgresql.dialect()
    sql = str(select(InstallerOperation).with_for_update().compile(dialect=dialect))
    assert "FOR UPDATE" in sql
    indexes = "\n".join(
        str(CreateIndex(i).compile(dialect=dialect)) for i in InstallerOperation.__table__.indexes
    )
    assert "UNIQUE INDEX" in indexes and "WHERE state <> 'revoked'" in indexes
    assert "PRIMARY KEY (operation_id)" in str(
        CreateTable(InstallerStart.__table__).compile(dialect=dialect)
    )


@pytest.mark.parametrize("extra", ["success", "hostname", "ip_address", "execution_allowed"])
def test_caller_authority_and_secret_diagnostics_rejected(extra):
    values = dict(
        action="start",
        operation_id=uuid.uuid4(),
        claim_id=uuid.uuid4(),
        machine_id=uuid.uuid4(),
        kind="install",
        package_sha256="a" * 64,
        issued_at=1,
        expires_at=2,
    )
    with pytest.raises(ValidationError):
        SignedMessage(**values, **{extra: True})


def test_api_errors_do_not_echo_secrets(api):
    client, _ = api
    response = client.post(
        "/api/v1/installer-lifecycle/start",
        json={"device_credential": "DO_NOT_ECHO_SYNTHETIC", "signature": "sensitive"},
    )
    assert response.status_code == 422
    assert "DO_NOT_ECHO_SYNTHETIC" not in response.text and "sensitive" not in response.text


def test_authenticated_api_default_pg_gate(authenticated):
    client, _, headers = authenticated
    payload = Issue(
        request_id=uuid.uuid4(), machine_id=uuid.uuid4(), kind="install", package_sha256="a" * 64
    )
    response = client.post(
        "/api/v1/installer-lifecycle/operations",
        json=payload.model_dump(mode="json"),
        headers=headers,
    )
    assert response.status_code == 503
    assert "installer_postgresql_required" in response.text


def test_ordinary_role_cannot_issue(optional_authenticated):
    client, _, headers = optional_authenticated
    response = client.post("/api/v1/installer-lifecycle/operations", json={}, headers=headers)
    assert response.status_code == 403


def test_route_commits_start_and_status_cannot_claim_success(contract):
    op, _ = approve(contract)
    call = signed(contract, op)
    client = contract[0]
    response = client.post("/api/v1/installer-lifecycle/start", json=call.model_dump(mode="json"))
    assert response.status_code == 200
    assert response.json()["data"]["state"] == "started"
    assert response.json()["data"]["execution_allowed"] is False
    assert response.headers["Cache-Control"] == "no-store"
    response = client.post(
        "/api/v1/installer-lifecycle/status",
        json=signed(contract, op, action="status").model_dump(mode="json"),
    )
    assert response.status_code == 200 and response.json()["data"]["installation_success"] is False


def test_large_secret_body_refused_before_parsing(api):
    response = api[0].post("/api/v1/installer-lifecycle/start", content=b"x" * 8193)
    assert response.status_code == 413


def test_migration_offline_pg_ddl_only():
    import importlib.util
    import io
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = (
        Path(__file__).resolve().parents[1]
        / "migrations/versions/a2m2026112301_installer_lifecycle.py"
    )
    spec = importlib.util.spec_from_file_location("phase2m_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    output = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": output}
    )
    migration.op = Operations(context)
    migration.upgrade()
    sql = output.getvalue()
    assert sql.count("CREATE TABLE installer_") == 4
    assert "installer_operation_guard" in sql and "installer_append_only" in sql
    assert "state <> 'revoked'" in sql and "INSERT INTO" not in sql
    assert migration.down_revision == "f4a83b29d610"
    with pytest.raises(RuntimeError, match="archival"):
        migration.downgrade()
