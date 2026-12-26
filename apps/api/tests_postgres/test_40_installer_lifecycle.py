"""Requires guarded disposable PG with separately qualified a2m ancestry.

NOT RUN in Phase 2M. No URL creation/migrations/schema or SQLite fallback.
"""

import base64
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError


@pytest.fixture(scope="module")
def authority_seed(pg_engine):
    from sqlalchemy.orm import sessionmaker

    from app.core.security import hash_token, protect_secret
    from app.domains.installer_lifecycle.models import InstallerPolicy
    from app.models.entities import AuthSession, TotpEnrollment, User

    sessions = sessionmaker(pg_engine, expire_on_commit=False)
    key = ec.generate_private_key(ec.SECP256R1())
    with sessions() as db:
        assert db.scalar(select(InstallerPolicy)) is None, (
            "Fresh dedicated lifecycle target required"
        )
        user = User(
            username="synthetic-installer-" + uuid.uuid4().hex,
            display_name="Synthetic lab issuer",
            password_hash="NOT_A_LOGIN_HASH",
            is_super_admin=True,
            password_never_expires=True,
            two_factor_method="totp",
        )
        db.add(user)
        db.flush()
        db.add(
            TotpEnrollment(
                user_id=user.id,
                secret_ciphertext=protect_secret("JBSWY3DPEHPK3PXP"),
                verified_at=datetime.now(UTC),
            )
        )
        session = AuthSession(
            user_id=user.id,
            token_hash=hash_token(uuid.uuid4().hex),
            security_generation=0,
            authentication_strength="mfa",
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
        db.add(session)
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
        return sessions, key, user.id, session.id


def operation(seed):
    from app.domains.installer_lifecycle import service
    from app.domains.installer_lifecycle.schemas import Issue
    from app.models.entities import AuthSession, User

    sessions, key, uid, sid = seed
    with sessions() as db:
        row = service.issue(
            db,
            Issue(
                request_id=uuid.uuid4(),
                machine_id=uuid.uuid4(),
                kind="install",
                package_sha256="a" * 64,
            ),
            db.get(User, uid),
            db.get(AuthSession, sid),
        )
        db.commit()
        return row.id, row.machine_id


def call(seed, op, machine):
    from app.domains.installer_lifecycle.schemas import BrokerCall, SignedMessage
    from app.domains.installer_lifecycle.service import canonical

    msg = SignedMessage(
        operation_id=op,
        claim_id=uuid.uuid4(),
        machine_id=machine,
        kind="install",
        action="start",
        package_sha256="a" * 64,
        issued_at=int(time.time()),
        expires_at=int(time.time()) + 30,
    )
    return BrokerCall(
        message=msg,
        signature=base64.b64encode(
            seed[1].sign(canonical(msg), ec.ECDSA(hashes.SHA256()))
        ).decode(),
    )


def test_real_pg_concurrent_start_has_one_winner(authority_seed):
    from app.domains.installer_lifecycle import service
    from app.domains.installer_lifecycle.models import InstallerStart

    op, machine = operation(authority_seed)
    calls = [call(authority_seed, op, machine) for _ in range(2)]
    barrier = Barrier(2)

    def redeem(message):
        with authority_seed[0]() as db:
            db.execute(text("SET LOCAL lock_timeout = '5s'"))
            barrier.wait(timeout=5)
            try:
                service.claim(db, message)
                db.commit()
                return "claimed"
            except HTTPException:
                db.rollback()
                return "denied"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(redeem, message) for message in calls]
        results = [f.result(timeout=15) for f in futures]
    assert sorted(results) == ["claimed", "denied"]
    with authority_seed[0]() as db:
        assert (
            len(db.scalars(select(InstallerStart).where(InstallerStart.operation_id == op)).all())
            == 1
        )


def test_real_pg_rollback_does_not_commit_start(authority_seed):
    from app.domains.installer_lifecycle import service
    from app.domains.installer_lifecycle.models import InstallerOperation, InstallerStart

    op, machine = operation(authority_seed)
    message = call(authority_seed, op, machine)
    with authority_seed[0]() as db:
        service.claim(db, message)
        db.rollback()
    with authority_seed[0]() as db:
        assert db.get(InstallerStart, op) is None
        assert db.get(InstallerOperation, op).state == "approved"
        service.claim(db, message)
        db.commit()


def test_real_pg_claim_history_cannot_be_deleted(authority_seed):
    from app.domains.installer_lifecycle import service

    op, machine = operation(authority_seed)
    with authority_seed[0]() as db:
        service.claim(db, call(authority_seed, op, machine))
        db.commit()
    with authority_seed[0]() as db, pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM installer_start_claims WHERE operation_id = :id"), {"id": op})


def test_real_pg_native_permit_is_one_use_and_append_only(authority_seed):
    """DB invariants only; native attestation/signing qualification is NOT inferred."""
    from types import SimpleNamespace

    from app.domains.installer_lifecycle.models import InstallerOperation
    from app.domains.installer_lifecycle.msi_authority import (
        AttestedMsiTransaction,
        InstallerMsiPermit,
        NativeMsiAuthority,
        NativeMsiContext,
    )

    op, machine = operation(authority_seed)
    approval = call(authority_seed, op, machine)
    barrier = Barrier(2)
    signer = ec.generate_private_key(ec.SECP256R1())

    def attest(approval, context):
        with authority_seed[0]() as db:
            row = db.get(InstallerOperation, op)
            return AttestedMsiTransaction(
                row.id,
                context.product_code,
                context.nonce,
                context.kind,
                row.package_sha256,
                row.machine_id,
                row.device_id,
                row.device_uid,
            )

    provider = NativeMsiAuthority(
        gate=SimpleNamespace(require=lambda: None),
        attestor=SimpleNamespace(verify=attest),
        sign=lambda raw: signer.sign(raw, ec.ECDSA(hashes.SHA256())),
    )
    product = "{" + str(uuid.uuid4()) + "}"

    def redeem():
        context = NativeMsiContext(product, uuid.uuid4().hex + uuid.uuid4().hex, "install")
        barrier.wait(timeout=5)
        try:
            return len(provider.issue(authority_seed[0], approval, context))
        except HTTPException:
            return 409

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(redeem) for _ in range(2)]
        results = [f.result(timeout=20) for f in futures]
    assert sorted(results) == [276, 409]
    with authority_seed[0]() as db:
        assert (
            len(
                db.scalars(
                    select(InstallerMsiPermit).where(InstallerMsiPermit.operation_id == op)
                ).all()
            )
            == 1
        )
    with authority_seed[0]() as db, pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM installer_msi_permits WHERE operation_id = :id"), {"id": op})
