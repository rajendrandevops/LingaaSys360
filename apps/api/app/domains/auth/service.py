import base64
import hmac
import secrets
import struct
import time
from datetime import UTC, datetime, timedelta
from hashlib import sha1
from urllib.parse import quote, urlencode

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.security import (
    hash_password,
    hash_token,
    new_session_token,
    password_policy_errors,
    protect_secret,
    reveal_secret,
    verify_password,
)
from app.models.entities import (
    AuthSession,
    PendingAuthentication,
    Permission,
    RecoveryCode,
    Role,
    SystemSetting,
    TotpEnrollment,
    User,
)

BASE_PERMISSIONS = {
    f"{domain}:{operation}": f"{operation.title()} {domain.replace('_', ' ')}"
    for domain, operations in {
        "dashboard": ("view",),
        "departments": ("view", "create", "edit", "delete"),
        "employees": ("view", "create", "edit", "delete"),
        "devices": ("view", "create", "edit", "delete", "configure"),
        "activity": ("view", "export"),
        "screenshots": ("view", "delete"),
        "apps_urls": ("view", "export"),
        "usb_events": ("view", "export"),
        "attendance": ("view", "edit", "export"),
        "productivity": ("view", "configure"),
        "alerts": ("view", "edit"),
        "policies": ("view", "create", "edit", "delete", "configure"),
        "reports": ("view", "export"),
        "users": ("view", "create", "edit", "delete", "administer"),
        "roles": ("view", "create", "edit", "delete", "administer"),
        "agents": ("view", "configure"),
        "organization_settings": ("view", "configure"),
        "security_settings": ("view", "configure"),
        "notification_settings": ("view", "configure"),
        "audit_logs": ("view", "export"),
    }.items()
    for operation in operations
}
BASE_PERMISSIONS.update(
    {
        "departments:read": "Compatibility alias for viewing departments",
        "departments:write": "Compatibility alias for managing departments",
        "devices:read": "Compatibility alias for viewing devices",
        "devices:write": "Compatibility alias for managing devices",
        "productivity:read": "Compatibility alias for viewing productivity",
        "productivity:write": "Compatibility alias for configuring productivity",
        "audit:read": "Compatibility alias for viewing audit logs",
    }
)


def bootstrap_open(db: Session) -> bool:
    return (db.scalar(select(func.count(User.id))) or 0) == 0


def bootstrap_admin(
    db: Session,
    *,
    username: str,
    display_name: str,
    email: str | None,
    password: str,
    source_ip: str | None,
) -> User:
    if not bootstrap_open(db):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "bootstrap_closed", "message": "Initial administrator already exists"},
        )
    policy_errors = password_policy_errors(password, username=username, email=email or "")
    if policy_errors:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"code": "weak_password", "message": ". ".join(policy_errors)},
        )
    permissions = [
        Permission(key=key, description=description)
        for key, description in BASE_PERMISSIONS.items()
    ]
    role = Role(
        name="Super Admin", description="Full organization administration", permissions=permissions
    )
    user = User(
        username=username.lower(),
        display_name=display_name.strip(),
        email=email.lower() if email else None,
        password_hash=hash_password(password),
        is_super_admin=True,
        roles=[role],
    )
    user.password_expires_at = password_expiry_for(db, user)
    db.add(user)
    db.flush()
    record_audit(
        db,
        action="auth.bootstrap_completed",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=source_ip,
    )
    db.commit()
    db.refresh(user)
    return user


def authenticate(db: Session, username: str, password: str) -> User | None:
    identifier = username.lower()
    user = db.scalar(
        select(User).where(
            (func.lower(User.username) == identifier) | (func.lower(User.email) == identifier)
        )
    )
    if not user or not user.is_active or not verify_password(password, user.password_hash):
        return None
    if user.locked_until and utc_aware(user.locked_until) > datetime.now(UTC):
        return None
    if (
        user.password_expires_at
        and not user.password_never_expires
        and utc_aware(user.password_expires_at) <= datetime.now(UTC)
    ):
        user.password_change_required = True
        db.commit()
    return user


def password_expiry_for(db: Session, user: User) -> datetime | None:
    if user.password_never_expires:
        return None
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "security"))
    days = 90
    if setting:
        days = int(setting.value_json.get("password_expiry_days", days))
    return datetime.now(UTC) + timedelta(days=max(30, min(days, 365)))


def session_expiry_for(db: Session) -> datetime:
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "security"))
    timeout = get_settings().session_ttl_minutes
    if setting:
        timeout = int(setting.value_json.get("session_timeout_minutes", timeout))
    return datetime.now(UTC) + timedelta(minutes=max(5, min(timeout, 1440)))


def create_session(
    db: Session, user: User, source_ip: str | None, user_agent: str | None
) -> tuple[str, AuthSession]:
    token, token_hash = new_session_token()
    session = AuthSession(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=session_expiry_for(db),
        source_ip=source_ip,
        user_agent=(user_agent or "")[:500] or None,
    )
    db.add(session)
    db.flush()
    record_audit(
        db,
        action="auth.login",
        actor=user,
        target_type="session",
        target_id=str(session.id),
        source_ip=source_ip,
    )
    db.commit()
    db.refresh(session)
    return token, session


LEGACY_PERMISSION_EQUIVALENTS = {
    "departments:read": {"departments:view"},
    "departments:write": {"departments:create", "departments:edit", "departments:delete"},
    "devices:read": {"devices:view", "employees:view"},
    "devices:write": {"devices:edit", "agents:configure"},
    "productivity:read": {"productivity:view"},
    "productivity:write": {"productivity:configure"},
    "audit:read": {"audit_logs:view"},
}


def user_permissions(user: User) -> set[str]:
    keys = {permission.key for role in user.roles for permission in role.permissions}
    for legacy, canonical in LEGACY_PERMISSION_EQUIVALENTS.items():
        if legacy in keys:
            keys.update(canonical)
    return keys


def user_payload(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "email": user.email,
        "email_verified_at": user.email_verified_at,
        "is_super_admin": user.is_super_admin,
        "roles": sorted(role.name for role in user.roles),
        "permissions": sorted(user_permissions(user)),
        "account_status": account_status(user),
        "password_change_required": user.password_change_required,
        "two_factor_required": user.two_factor_required,
        "two_factor_method": user.two_factor_method,
    }


def account_status(user: User) -> str:
    if user.deleted_at:
        return "deleted"
    if not user.is_active:
        return "disabled"
    if user.locked_until and utc_aware(user.locked_until) > datetime.now(UTC):
        return "locked"
    if user.password_change_required:
        return "password_change_required"
    if user.two_factor_required and not user.two_factor_method:
        return "2fa_enrollment_required"
    return "active"


def utc_aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


TOTP_ISSUER = "LingaaSys360"
TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6


def _new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _decode_totp_secret(secret: str) -> bytes:
    normalized = secret.strip().replace(" ", "").upper()
    padding = "=" * ((8 - len(normalized) % 8) % 8)
    return base64.b32decode(normalized + padding)


def _totp_code(secret: str, counter: int) -> str:
    digest = hmac.new(_decode_totp_secret(secret), struct.pack(">Q", counter), sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10**TOTP_DIGITS)).zfill(TOTP_DIGITS)


def _verify_totp(secret: str, code: str, *, window: int = 1) -> bool:
    if not code.isdigit() or len(code) != TOTP_DIGITS:
        return False
    counter = int(time.time() // TOTP_PERIOD_SECONDS)
    return any(
        hmac.compare_digest(_totp_code(secret, counter + drift), code)
        for drift in range(-window, window + 1)
    )


def _totp_uri(user: User, secret: str) -> str:
    account = user.email or user.username
    label = f"{TOTP_ISSUER}:{account}"
    query = urlencode(
        {
            "secret": secret,
            "issuer": TOTP_ISSUER,
            "algorithm": "SHA1",
            "digits": str(TOTP_DIGITS),
            "period": str(TOTP_PERIOD_SECONDS),
        }
    )
    return f"otpauth://totp/{quote(label)}?{query}"


def _enrollment_status(enrollment: TotpEnrollment | None) -> str:
    if not enrollment or enrollment.disabled_at:
        return "not_configured"
    if enrollment.verified_at:
        return "enabled"
    return "verification_required"


def totp_status(db: Session, user: User) -> dict:
    enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
    verified_at = None
    if enrollment and enrollment.verified_at:
        verified_at = utc_aware(enrollment.verified_at).isoformat()
    return {"status": _enrollment_status(enrollment), "verified_at": verified_at}


def start_totp_enrollment(db: Session, user: User, source_ip: str | None) -> dict:
    secret = _new_totp_secret()
    enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
    if enrollment and enrollment.verified_at and not enrollment.disabled_at:
        enrollment.pending_secret_ciphertext = protect_secret(secret)
    elif enrollment:
        enrollment.secret_ciphertext = protect_secret(secret)
        enrollment.pending_secret_ciphertext = None
        enrollment.verified_at = None
        enrollment.disabled_at = None
    else:
        enrollment = TotpEnrollment(user_id=user.id, secret_ciphertext=protect_secret(secret))
        db.add(enrollment)
    db.flush()
    record_audit(
        db,
        action="auth.totp_enrollment_started",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=source_ip,
    )
    db.commit()
    return {
        "status": "verification_required",
        "issuer": TOTP_ISSUER,
        "account_name": user.email or user.username,
        "otpauth_uri": _totp_uri(user, secret),
    }



def cancel_totp_enrollment(db: Session, user: User, source_ip: str | None) -> dict:
    enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
    if not enrollment or enrollment.disabled_at:
        return {"status": "not_configured"}
    if enrollment.verified_at:
        enrollment.pending_secret_ciphertext = None
    else:
        enrollment.pending_secret_ciphertext = None
        enrollment.verified_at = None
        enrollment.disabled_at = datetime.now(UTC)
        user.two_factor_method = None
        user.two_factor_required = False
    record_audit(
        db,
        action="auth.totp_enrollment_cancelled",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=source_ip,
    )
    db.commit()
    return {"status": "not_configured" if not enrollment.verified_at else "enabled"}

def verify_totp_enrollment(db: Session, user: User, code: str, source_ip: str | None) -> dict:
    enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
    if not enrollment or enrollment.disabled_at:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "totp_not_started", "message": "Start authenticator setup first."},
        )
    secret = (
        reveal_secret(enrollment.pending_secret_ciphertext)
        if enrollment.pending_secret_ciphertext
        else stored_totp_secret(enrollment)
    )
    if not _verify_totp(secret, code):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "totp_invalid", "message": "The authenticator code is incorrect."},
        )
    recovery_codes = [
        f"{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}" for _ in range(10)
    ]
    db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).delete()
    db.add_all(
        RecoveryCode(user_id=user.id, code_hash=hash_token(recovery_code))
        for recovery_code in recovery_codes
    )
    if enrollment.pending_secret_ciphertext:
        enrollment.secret_ciphertext = enrollment.pending_secret_ciphertext
        enrollment.pending_secret_ciphertext = None
    enrollment.verified_at = datetime.now(UTC)
    enrollment.disabled_at = None
    user.two_factor_required = True
    user.two_factor_method = "totp"
    db.query(PendingAuthentication).filter(
        PendingAuthentication.user_id == user.id,
        PendingAuthentication.required_action == "email_otp_enrollment",
        PendingAuthentication.consumed_at.is_(None),
    ).update({"consumed_at": datetime.now(UTC)})
    record_audit(
        db,
        action="auth.totp_enrollment_verified",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=source_ip,
    )
    db.commit()
    return {"status": "enabled", "recovery_codes": recovery_codes}


def disable_totp_enrollment(db: Session, user: User, code: str, source_ip: str | None) -> dict:
    if user.two_factor_method != "totp":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "totp_not_active", "message": "Authenticator App is not the active method."},
        )
    enrollment = db.scalar(
        select(TotpEnrollment).where(
            TotpEnrollment.user_id == user.id,
            TotpEnrollment.verified_at.is_not(None),
            TotpEnrollment.disabled_at.is_(None),
        )
    )
    if not enrollment:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "totp_not_active", "message": "Authenticator App is not active."},
        )
    if not _verify_totp(stored_totp_secret(enrollment), code):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "totp_invalid", "message": "The authenticator code is incorrect."},
        )
    now = datetime.now(UTC)
    enrollment.disabled_at = now
    enrollment.pending_secret_ciphertext = None
    db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).delete()
    db.query(PendingAuthentication).filter(
        PendingAuthentication.user_id == user.id,
        PendingAuthentication.method == "totp",
        PendingAuthentication.consumed_at.is_(None),
    ).update({"consumed_at": now})
    user.two_factor_method = None
    user.two_factor_required = False
    record_audit(
        db,
        action="auth.totp_disabled",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=source_ip,
    )
    db.commit()
    return {"status": "disabled", "method": None, "two_factor_required": False}


def stored_totp_secret(enrollment: TotpEnrollment) -> str:
    try:
        return reveal_secret(enrollment.secret_ciphertext)
    except RuntimeError:
        # One-time upgrade path for local enrollments created before secret encryption.
        legacy = enrollment.secret_ciphertext.decode("ascii")
        _decode_totp_secret(legacy)
        enrollment.secret_ciphertext = protect_secret(legacy)
        return legacy


def create_pending_authentication(
    db: Session,
    user: User,
    *,
    required_action: str,
    method: str | None,
    source_ip: str | None,
    user_agent: str | None,
    otp: str | None = None,
) -> tuple[str, PendingAuthentication]:
    raw_token, token_hash = new_session_token()
    settings = get_settings()
    now = datetime.now(UTC)
    pending = PendingAuthentication(
        user_id=user.id,
        token_hash=token_hash,
        required_action=required_action,
        method=method,
        otp_hash=hash_token(otp) if otp else None,
        expires_at=now + timedelta(minutes=settings.pending_auth_ttl_minutes),
        resend_available_at=(
            now + timedelta(seconds=settings.email_otp_resend_seconds)
            if method == "email"
            else None
        ),
        source_ip=source_ip,
        user_agent=(user_agent or "")[:500] or None,
    )
    db.add(pending)
    db.flush()
    record_audit(
        db,
        action="auth.challenge_created",
        actor=user,
        target_type="pending_authentication",
        target_id=str(pending.id),
        source_ip=source_ip,
        metadata={"required_action": required_action, "method": method},
    )
    db.commit()
    return raw_token, pending


def require_pending_authentication(
    db: Session, token: str, *, required_action: str | None = None
) -> PendingAuthentication:
    pending = db.scalar(
        select(PendingAuthentication).where(PendingAuthentication.token_hash == hash_token(token))
    )
    now = datetime.now(UTC)
    if (
        not pending
        or pending.consumed_at
        or utc_aware(pending.expires_at) <= now
        or (required_action and pending.required_action != required_action)
    ):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "challenge_invalid", "message": "Verification expired. Sign in again."},
        )
    account = db.get(User, pending.user_id)
    if not account or not account.is_active or account.deleted_at:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "challenge_invalid", "message": "Verification expired. Sign in again."},
        )
    if pending.attempt_count >= 5:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            {
                "code": "challenge_locked",
                "message": "Too many verification attempts. Sign in again.",
            },
        )
    return pending


def verify_login_totp(db: Session, pending: PendingAuthentication, code: str) -> User:
    user = db.get(User, pending.user_id)
    enrollment = db.scalar(
        select(TotpEnrollment).where(
            TotpEnrollment.user_id == pending.user_id,
            TotpEnrollment.verified_at.is_not(None),
            TotpEnrollment.disabled_at.is_(None),
        )
    )
    valid = bool(enrollment and _verify_totp(stored_totp_secret(enrollment), code))
    if not valid:
        recovery = db.scalar(
            select(RecoveryCode).where(
                RecoveryCode.user_id == pending.user_id,
                RecoveryCode.code_hash == hash_token(code.upper()),
                RecoveryCode.used_at.is_(None),
            )
        )
        if recovery:
            recovery.used_at = datetime.now(UTC)
            valid = True
    if not valid or not user:
        pending.attempt_count += 1
        record_audit(
            db,
            action="auth.second_factor_failed",
            actor=user,
            target_type="pending_authentication",
            target_id=str(pending.id),
            source_ip=pending.source_ip,
            metadata={"method": "totp"},
        )
        db.commit()
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "verification_invalid", "message": "The verification code is incorrect."},
        )
    pending.consumed_at = datetime.now(UTC)
    return user


def verify_email_otp(db: Session, pending: PendingAuthentication, code: str) -> User:
    user = db.get(User, pending.user_id)
    if (
        not user
        or not pending.otp_hash
        or not hmac.compare_digest(pending.otp_hash, hash_token(code))
    ):
        pending.attempt_count += 1
        record_audit(
            db,
            action="auth.email_otp_failed",
            actor=user,
            target_type="pending_authentication",
            target_id=str(pending.id),
            source_ip=pending.source_ip,
            metadata={"required_action": pending.required_action},
        )
        db.commit()
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "verification_invalid", "message": "The verification code is incorrect."},
        )
    pending.otp_hash = None
    pending.consumed_at = datetime.now(UTC)
    return user
