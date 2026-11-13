"""Gated, password-first WebAuthn. All ceremonies require UV and consume their nonce."""

import json
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    UserVerificationRequirement,
)

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.security import hash_token
from app.domains.auth.service import _clear_setup, _consume_totp, utc_aware
from app.domains.auth.state import invalidate_security, lock_user
from app.domains.auth.webauthn_models import WebAuthnChallenge, WebAuthnCredential
from app.models.entities import RecoveryCode, TotpEnrollment


def fail(code="webauthn_invalid", status=400):
    raise HTTPException(
        status,
        {
            "code": code,
            "message": "Verification could not be completed. Restart verification or use account recovery.",
        },
    )


def enabled():
    cfg = get_settings()
    if not cfg.webauthn_enabled:
        fail("webauthn_disabled", 503)
    origin = urlsplit(cfg.webauthn_origin)
    # Production-capable HTTPS origin only. No automatic RP or forwarded-header trust.
    if (
        origin.scheme != "https"
        or origin.username
        or origin.password
        or origin.path
        or origin.query
        or origin.fragment
        or origin.hostname != cfg.webauthn_rp_id
        or cfg.webauthn_origin not in cfg.allowed_origins
    ):
        fail("webauthn_configuration_required", 503)
    return cfg


def active_credentials(db, user):
    return list(
        db.scalars(
            select(WebAuthnCredential).where(
                WebAuthnCredential.user_id == user.id, WebAuthnCredential.revoked_at.is_(None)
            )
        )
    )


def audit(db, user, action, ip=None):
    record_audit(
        db,
        action="auth.webauthn_" + action,
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=ip,
    )


def revoke_credentials(db, user, ip=None):
    db.execute(
        update(WebAuthnCredential)
        .where(WebAuthnCredential.user_id == user.id, WebAuthnCredential.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    audit(db, user, "credentials_revoked", ip)


def challenge(db, user, purpose, *, session=None, pending=None):
    now = datetime.now(UTC)
    recent = db.scalar(
        select(func.count())
        .select_from(WebAuthnChallenge)
        .where(WebAuthnChallenge.user_id == user.id, WebAuthnChallenge.expires_at > now)
    )
    if recent >= 10:
        fail("webauthn_rate_limited", 429)
    row = WebAuthnChallenge(
        user_id=user.id,
        session_id=session.id if session else None,
        pending_id=pending.id if pending else None,
        security_generation=user.security_generation,
        purpose=purpose,
        challenge=secrets.token_bytes(32),
        expires_at=min(now + timedelta(seconds=120), utc_aware((session or pending).expires_at)),
    )
    db.add(row)
    db.flush()
    return row


def claim(db, user, identifier, purpose, *, session=None, pending=None, grant=False):
    row = db.scalar(
        select(WebAuthnChallenge).where(WebAuthnChallenge.id == identifier).with_for_update()
    )
    now = datetime.now(UTC)
    if (
        not row
        or row.user_id != user.id
        or row.security_generation != user.security_generation
        or row.purpose != purpose
        or row.session_id != (session.id if session else None)
        or row.pending_id != (pending.id if pending else None)
        or utc_aware(row.expires_at) <= now
    ):
        fail("webauthn_challenge_invalid", 401)
    if grant:
        if not row.verified_at or row.grant_used:
            fail("webauthn_proof_required", 403)
        row.grant_used = True
    else:
        result = db.execute(
            update(WebAuthnChallenge)
            .where(WebAuthnChallenge.id == row.id, WebAuthnChallenge.consumed_at.is_(None))
            .values(consumed_at=now)
        )
        if result.rowcount != 1:
            fail("webauthn_challenge_used", 401)
    return row


def proof_code(db, user, session, code, ip):
    valid = False
    enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
    if (
        user.two_factor_method == "totp"
        and enrollment
        and enrollment.verified_at
        and not enrollment.disabled_at
    ):
        valid = _consume_totp(db, enrollment, code)
    if not valid:
        used = db.execute(
            update(RecoveryCode)
            .where(
                RecoveryCode.user_id == user.id,
                RecoveryCode.code_hash == hash_token(code.upper()),
                RecoveryCode.used_at.is_(None),
            )
            .values(used_at=datetime.now(UTC))
        )
        valid = used.rowcount == 1
        if valid:
            audit(db, user, "recovery_verified", ip)
    if not valid:
        session.verification_attempt_count += 1
        audit(db, user, "proof_failed", ip)
        db.commit()
        fail()
    row = challenge(db, user, "manage", session=session)
    row.consumed_at = row.verified_at = datetime.now(UTC)
    db.commit()
    return {"proof_id": str(row.id)}


def assertion_options(db, user, *, session=None, pending=None):
    cfg = enabled()
    if user.two_factor_method != "webauthn":
        fail("webauthn_not_active", 409)
    row = challenge(db, user, "manage" if session else "login", session=session, pending=pending)
    options = generate_authentication_options(
        rp_id=cfg.webauthn_rp_id,
        challenge=row.challenge,
        timeout=120000,
        allow_credentials=[
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(c.credential_id))
            for c in active_credentials(db, user)
        ],
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    db.commit()
    return {"challenge_id": str(row.id), "publicKey": json.loads(options_to_json(options))}


def require_top_level(credential):
    client_data = json.loads(base64url_to_bytes(credential["response"]["clientDataJSON"]))
    if client_data.get("crossOrigin", False) is not False or client_data.get("topOrigin"):
        raise ValueError("Cross-origin ceremonies are not supported")


def verify_assertion(db, user, identifier, credential, ip, *, session=None, pending=None):
    cfg = enabled()
    row = claim(
        db, user, identifier, "manage" if session else "login", session=session, pending=pending
    )
    stored = db.scalar(
        select(WebAuthnCredential)
        .where(
            WebAuthnCredential.user_id == user.id,
            WebAuthnCredential.credential_id == credential.get("id"),
            WebAuthnCredential.revoked_at.is_(None),
        )
        .with_for_update()
    )
    try:
        if not stored or user.two_factor_method != "webauthn":
            raise ValueError()
        handle = credential.get("response", {}).get("userHandle")
        if handle and base64url_to_bytes(handle) != user.id.bytes:
            raise ValueError()
        require_top_level(credential)
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=row.challenge,
            expected_rp_id=cfg.webauthn_rp_id,
            expected_origin=cfg.webauthn_origin,
            credential_public_key=stored.public_key,
            credential_current_sign_count=stored.sign_count,
            require_user_verification=True,
        )
        stored.sign_count = verified.new_sign_count
    except Exception:
        # No library exception, client data, signature or credential material is logged.
        if session:
            session.verification_attempt_count += 1
        if pending:
            pending.attempt_count += 1
        audit(db, user, "assertion_failed", ip)
        db.commit()
        fail()
    row.verified_at = datetime.now(UTC)
    audit(db, user, "assertion_verified", ip)
    if pending:
        pending.consumed_at = datetime.now(UTC)
    else:
        db.commit()
    return {"proof_id": str(row.id)}


def registration_options(db, user, session, proof):
    cfg = enabled()
    claim(db, user, proof, "manage", session=session, grant=True)
    row = challenge(db, user, "register", session=session)
    options = generate_registration_options(
        rp_id=cfg.webauthn_rp_id,
        rp_name="LingaaSys360",
        user_id=user.id.bytes,
        user_name=user.username,
        user_display_name=user.display_name,
        challenge=row.challenge,
        timeout=120000,
        authenticator_selection=AuthenticatorSelectionCriteria(
            user_verification=UserVerificationRequirement.REQUIRED
        ),
        exclude_credentials=[
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(c.credential_id))
            for c in active_credentials(db, user)
        ],
    )
    db.commit()
    return {"challenge_id": str(row.id), "publicKey": json.loads(options_to_json(options))}


def verify_registration(db, user, session, identifier, credential, ip):
    cfg = enabled()
    row = claim(db, user, identifier, "register", session=session)
    try:
        require_top_level(credential)
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=row.challenge,
            expected_rp_id=cfg.webauthn_rp_id,
            expected_origin=cfg.webauthn_origin,
            require_user_verification=True,
        )
        credential_id = bytes_to_base64url(verified.credential_id)
        if len(credential_id) > 1400 or db.scalar(
            select(WebAuthnCredential.id).where(WebAuthnCredential.credential_id == credential_id)
        ):
            raise ValueError()
    except Exception:
        session.verification_attempt_count += 1
        audit(db, user, "registration_failed", ip)
        db.commit()
        fail()
    try:
        revoke_credentials(db, user, ip)
        db.add(
            WebAuthnCredential(
                user_id=user.id,
                credential_id=credential_id,
                public_key=verified.credential_public_key,
                sign_count=verified.sign_count,
                created_at=datetime.now(UTC),
            )
        )
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
        if enrollment:
            enrollment.disabled_at = datetime.now(UTC)
            _clear_setup(enrollment)
        codes = [
            f"{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}" for _ in range(10)
        ]
        db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).delete()
        db.add_all(RecoveryCode(user_id=user.id, code_hash=hash_token(code)) for code in codes)
        user.two_factor_method = "webauthn"
        invalidate_security(db, user)
        audit(db, user, "enrolled", ip)
        db.commit()
    except IntegrityError:
        # Concurrent global credential-ID collision: restore the entire old
        # factor/session transaction, without leaking DB exception parameters.
        db.rollback()
        user = lock_user(db, user.id)
        claim(db, user, identifier, "register", session=session)
        session.verification_attempt_count += 1
        audit(db, user, "registration_failed", ip)
        db.commit()
        fail("webauthn_credential_conflict", 409)
    return {"method": "webauthn", "sessions_revoked": True, "recovery_codes": codes}
