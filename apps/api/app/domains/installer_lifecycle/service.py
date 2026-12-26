"""PostgreSQL-only start transactions. Callers commit audit + state together.

Order: issuer -> session -> singleton policy -> device -> operation. Policy lock
serializes issuance/start/revoke within this subsystem. Never retries a mutation
automatically. A lost start response is reconciled by identity, not a new claim.
"""

import base64
import hashlib
import hmac
import json
import uuid
from datetime import timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.audit import record_audit
from app.core.security import hash_token
from app.domains.auth.freshness import check_recent_authentication
from app.domains.auth.service import (
    absolute_session_deadline,
    session_satisfies_policy,
    session_timeout_minutes,
    utc_aware,
)
from app.models.entities import AgentEnrollment, AuthSession, Device, DeviceAssignment, User

from .models import InstallerOperation, InstallerPolicy, InstallerReceipt, InstallerStart


def deny(code="installer_authorization_denied", status=403):
    raise HTTPException(
        status,
        {
            "code": code,
            "message": "Managed installer authorization is unavailable or no longer valid.",
        },
    )


def require_postgresql(db):
    if db.get_bind().dialect.name != "postgresql":
        deny("installer_postgresql_required", 503)


def clock(db):
    require_postgresql(db)
    return utc_aware(db.scalar(select(func.clock_timestamp())))


def locked(db, model, key):
    return db.scalar(
        select(model)
        .where(model.id == key)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def issuer_context(db, issuer_id, session_id):
    user = locked(db, User, issuer_id)
    session = locked(db, AuthSession, session_id)
    policy = locked(db, InstallerPolicy, 1)
    if not user or not session or not policy or not policy.enabled:
        deny()
    return user, session, policy


def validate_issuer(db, user, session, now):
    if (
        not user.is_active
        or user.deleted_at
        or not user.is_super_admin
        or session.user_id != user.id
        or session.revoked_at
        or session.verification_attempt_count >= 5
        or utc_aware(session.expires_at) <= now
        or utc_aware(session.last_activity_at) + timedelta(minutes=session_timeout_minutes(db))
        <= now
        or (
            absolute_session_deadline(user, session) is not None
            and absolute_session_deadline(user, session) <= now
        )
        or not session_satisfies_policy(db, user, session)
    ):
        deny()
    check_recent_authentication(user, session, require_mfa=True)


def audit(db, row, state, user=None):
    record_audit(
        db,
        actor=user,
        action="agent.installer_" + state,
        target_type="installer_operation",
        target_id=str(row.id),
        metadata={"kind": row.kind, "state": row.state, "version": row.version},
    )


def describe(row):
    return {
        "operation_id": str(row.id),
        "machine_id": str(row.machine_id),
        "package_sha256": row.package_sha256,
        "kind": row.kind,
        "state": row.state,
        "version": row.version,
        "device_id": str(row.device_id) if row.device_id else None,
        "device_uid": row.device_uid,
        "expires_at": row.expires_at.isoformat(),
        "installation_success": False,
        "execution_allowed": False,
    }


def issue(db, payload, user, session):
    require_postgresql(db)
    user, session, policy = issuer_context(db, user.id, session.id)
    now = clock(db)
    validate_issuer(db, user, session, now)
    device = locked(db, Device, payload.device_id) if payload.device_id else None
    if (payload.kind == "install") != (payload.device_id is None) or (
        payload.device_id and (not device or not device.agent_credential_hash)
    ):
        deny()
    old = db.scalar(
        select(InstallerOperation)
        .where(InstallerOperation.request_id == payload.request_id)
        .with_for_update()
    )
    if old:
        if (
            old.issuer_id,
            old.session_id,
            old.kind,
            old.machine_id,
            old.package_sha256,
            old.device_id,
        ) != (
            user.id,
            session.id,
            payload.kind,
            payload.machine_id,
            payload.package_sha256,
            payload.device_id,
        ):
            deny("installer_idempotency_conflict", 409)
        return old
    # Do not recycle expired or failed operations: effects may be uncertain.
    existing = db.scalar(
        select(InstallerOperation.id).where(
            InstallerOperation.machine_id == payload.machine_id,
            InstallerOperation.state != "revoked",
        )
    )
    if existing or (
        device
        and db.scalar(
            select(InstallerOperation.id).where(
                InstallerOperation.device_id == device.id, InstallerOperation.state != "revoked"
            )
        )
    ):
        deny("installer_recovery_required", 409)
    row = InstallerOperation(
        id=uuid.uuid4(),
        request_id=payload.request_id,
        machine_id=payload.machine_id,
        kind=payload.kind,
        package_sha256=payload.package_sha256,
        issuer_id=user.id,
        session_id=session.id,
        security_generation=user.security_generation,
        policy_revision=policy.revision,
        device_id=device.id if device else None,
        device_uid=device.device_uid if device else None,
        credential_hash=device.agent_credential_hash if device else None,
        state="approved",
        version=0,
        created_at=now,
        expires_at=now + timedelta(minutes=5),
    )
    db.add(row)
    db.flush()
    audit(db, row, "approved", user)
    return row


def context(db, operation_id):
    require_postgresql(db)
    hint = db.get(InstallerOperation, operation_id)
    if not hint:
        deny()
    user, session, policy = issuer_context(db, hint.issuer_id, hint.session_id)
    device = locked(db, Device, hint.device_id) if hint.device_id else None
    row = locked(db, InstallerOperation, operation_id)
    return row, user, session, policy, device


def canonical(message):
    return json.dumps(
        message.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("ascii")


def verify(db, call, row, policy):
    msg = call.message
    now = clock(db).timestamp()
    if (
        not msg.issued_at <= now + 5
        or not now < msg.expires_at
        or not 0 < msg.expires_at - msg.issued_at <= 30
    ):
        deny()
    if (msg.operation_id, msg.machine_id, msg.kind, msg.package_sha256) != (
        row.id,
        row.machine_id,
        row.kind,
        row.package_sha256,
    ):
        deny()
    raw = canonical(msg)
    try:
        key = serialization.load_pem_public_key(policy.broker_key_pem.encode("ascii"))
        if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(
            key.curve, ec.SECP256R1
        ):
            deny()
        key.verify(base64.b64decode(call.signature, validate=True), raw, ec.ECDSA(hashes.SHA256()))
    except (ValueError, TypeError, InvalidSignature, UnicodeError):
        deny()
    semantic = msg.model_dump(mode="json", exclude={"issued_at", "expires_at"})
    return hashlib.sha256(
        json.dumps(semantic, sort_keys=True, separators=(",", ":")).encode("ascii")
    ).hexdigest()


def validate_device(call, row, device):
    credential = call.device_credential.get_secret_value() if call.device_credential else ""
    if row.device_id is not None and (
        not device
        or device.device_uid != row.device_uid
        or not device.agent_credential_hash
        or not hmac.compare_digest(device.agent_credential_hash, row.credential_hash)
        or not hmac.compare_digest(hash_token(credential), row.credential_hash)
    ):
        deny()
    if row.device_id is None and credential:
        deny()


def claim(db, call):
    row, user, session, policy, device = context(db, call.message.operation_id)
    digest = verify(db, call, row, policy)
    msg = call.message
    if (
        msg.action != "start"
        or msg.outcome is not None
        or msg.receipt_id is not None
        or (msg.device_id, msg.device_uid) != (row.device_id, row.device_uid)
    ):
        deny()
    previous = db.get(InstallerStart, row.id)
    if previous:
        if previous.claim_id != msg.claim_id or previous.request_digest != digest:
            deny("installer_start_already_consumed", 409)
        # Lost-response reconciliation never returns authority to execute again.
        return row
    now = clock(db)
    validate_issuer(db, user, session, now)
    validate_device(call, row, device)
    if (
        row.state != "approved"
        or row.revoked_at
        or utc_aware(row.expires_at) <= now
        or row.policy_revision != policy.revision
        or row.security_generation != user.security_generation
    ):
        deny()
    db.add(
        InstallerStart(
            operation_id=row.id, claim_id=msg.claim_id, request_digest=digest, started_at=now
        )
    )
    row.state, row.version = "started", row.version + 1
    db.flush()
    audit(db, row, "started", user)
    return row


def outcome(db, call):
    row, user, session, policy, device = context(db, call.message.operation_id)
    digest = verify(db, call, row, policy)
    msg = call.message
    start = db.get(InstallerStart, row.id)
    if (
        msg.action != "outcome"
        or not start
        or start.claim_id != msg.claim_id
        or msg.receipt_id is None
        or msg.outcome is None
        or (msg.device_id, msg.device_uid) != (row.device_id, row.device_uid)
    ):
        deny()
    old = db.get(InstallerReceipt, msg.receipt_id)
    if old:
        if old.operation_id != row.id or old.digest != digest:
            deny("installer_receipt_conflict", 409)
        return row
    # Signed broker observations are not verified installation success. Even a
    # reported completion remains pending, and blocks another destructive start.
    if row.state != "started":
        deny("installer_recovery_required", 409)
    row.state, row.version = msg.outcome, row.version + 1
    db.add(
        InstallerReceipt(
            id=msg.receipt_id,
            operation_id=row.id,
            digest=digest,
            state=row.state,
            version=row.version,
            received_at=clock(db),
        )
    )
    db.flush()
    audit(db, row, "outcome", user)
    return row


def revoke(db, operation_id, actor):
    row, user, session, policy, device = context(db, operation_id)
    if not actor.is_super_admin or actor.id != row.issuer_id:
        deny()
    if row.revoked_at is not None:
        return row
    row.revoked_at = clock(db)
    row.state = "revoked" if row.state == "approved" else "recovery_required"
    row.version += 1
    audit(db, row, "revoked", actor)
    return row


def bind(db, call):
    row, user, session, policy, _ = context(db, call.message.operation_id)
    verify(db, call, row, policy)
    msg = call.message
    start = db.get(InstallerStart, row.id)
    if (
        msg.action != "bind"
        or msg.outcome
        or msg.receipt_id
        or row.kind != "install"
        or row.state != "started"
        or not start
        or start.claim_id != msg.claim_id
        or not msg.device_id
        or not msg.device_uid
    ):
        deny()
    # Device is acquired after the global policy lock; same subsystem claims
    # cannot change bindings concurrently. Existing Agent enrollment is reused.
    device = locked(db, Device, msg.device_id)
    if row.device_id is not None:
        if (row.device_id, row.device_uid) != (msg.device_id, msg.device_uid):
            deny()
        validate_device(call, row, device)
        return row
    credential = call.device_credential.get_secret_value() if call.device_credential else ""
    enrollment = db.scalar(
        select(AgentEnrollment).where(
            AgentEnrollment.device_id == msg.device_id,
            AgentEnrollment.created_by_user_id == row.issuer_id,
            AgentEnrollment.employee_id.is_(None),
            AgentEnrollment.consumed_at >= start.started_at,
        )
    )
    assigned = db.scalar(
        select(DeviceAssignment.id).where(
            DeviceAssignment.device_id == msg.device_id, DeviceAssignment.unassigned_at.is_(None)
        )
    )
    if (
        not device
        or device.device_uid != msg.device_uid
        or device.enrollment_status != "unassigned"
        or utc_aware(device.first_seen_at) < utc_aware(start.started_at)
        or assigned
        or not enrollment
        or not device.agent_credential_hash
        or not hmac.compare_digest(hash_token(credential), device.agent_credential_hash)
    ):
        deny()
    row.device_id, row.device_uid, row.credential_hash = (
        device.id,
        device.device_uid,
        device.agent_credential_hash,
    )
    row.version += 1
    db.flush()
    audit(db, row, "bound", user)
    return row


def inspect(db, call):
    row, user, session, policy, device = context(db, call.message.operation_id)
    verify(db, call, row, policy)
    if call.message.action != "status" or call.message.outcome or call.message.receipt_id:
        deny()
    return row
