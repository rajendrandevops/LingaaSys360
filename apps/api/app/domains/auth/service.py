import base64
import hmac
import secrets
import struct
import time
from datetime import UTC, datetime, timedelta
from hashlib import sha1
from urllib.parse import quote, urlencode

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select, update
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
    user_password_policy,
    verify_password,
)
from app.domains.auth.state import invalidate_security, lock_user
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
    policy_errors = password_policy_errors(
        password, username=username, email=email or "", display_name=display_name
    )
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
        two_factor_required=True,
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
    user = lock_user(db, user.id)
    if not user.is_active or user.deleted_at or not verify_password(password, user.password_hash):
        return None
    if user.locked_until and utc_aware(user.locked_until) > datetime.now(UTC):
        return None
    if (
        user.password_expires_at
        and not user.password_never_expires
        and utc_aware(user.password_expires_at) <= datetime.now(UTC)
    ):
        user.password_change_required = True
        db.flush()
    return user


def password_expiry_for(db: Session, user: User) -> datetime | None:
    if user.password_never_expires:
        return None
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "security"))
    days = 90
    if setting:
        days = int(setting.value_json.get("password_expiry_days", days))
    return datetime.now(UTC) + timedelta(days=max(30, min(days, 365)))


def session_timeout_minutes(db: Session) -> int:
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "security"))
    timeout = get_settings().session_ttl_minutes
    if setting:
        timeout = int(setting.value_json.get("session_timeout_minutes", timeout))
    return max(5, min(timeout, 1440))


def session_expiry_for(db: Session) -> datetime:
    return datetime.now(UTC) + timedelta(minutes=session_timeout_minutes(db))


def absolute_session_deadline(user: User, session: AuthSession) -> datetime | None:
    """Opt-in Windows loopback development cap; created_at is never renewed."""
    import platform

    from sqlalchemy.engine import make_url

    cfg = get_settings()
    if (
        not cfg.windows_local_absolute_sessions
        or cfg.environment != "development"
        or platform.system() != "Windows"
    ):
        return None
    url = make_url(cfg.database_url)
    if (
        (url.get_backend_name(), url.host, url.port, url.database, url.username)
        != ("postgresql", "127.0.0.1", 5432, "lingaasys360", "lingaasys360_app")
        or url.query
        or not cfg.allowed_origins
        or not set(cfg.allowed_origins).issubset({"http://127.0.0.1:5173", "http://localhost:5173"})
    ):
        return None
    from app.core.security import roles_are_privileged

    hours = cfg.absolute_session_hours
    if user.is_super_admin or roles_are_privileged(user.roles):
        hours = min(hours, cfg.privileged_absolute_session_hours)
    return utc_aware(session.created_at) + timedelta(hours=hours)


def create_session(
    db: Session,
    user: User,
    source_ip: str | None,
    user_agent: str | None,
    *,
    strength: str = "password",
) -> tuple[str, AuthSession]:
    db.flush()
    user = lock_user(db, user.id)
    action = authentication_action(db, user)
    if (
        password_change_needed(user)
        or action not in {"password", "second_factor"}
        or (action == "second_factor" and strength != "mfa")
    ):
        raise recovery_error()
    token, token_hash = new_session_token()
    now = datetime.now(UTC)
    session = AuthSession(
        user_id=user.id,
        token_hash=token_hash,
        security_generation=user.security_generation,
        authentication_strength=strength,
        created_at=now,
        last_activity_at=now,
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
        "password_policy": user_password_policy(user),
        "account_status": account_status(user),
        "password_change_required": user.password_change_required,
        "two_factor_required": user.is_super_admin or user.two_factor_required,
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


def recovery_error() -> HTTPException:
    return HTTPException(
        status.HTTP_409_CONFLICT,
        {
            "code": "mfa_recovery_required",
            "message": "Account security configuration requires administrator recovery. Contact your administrator; root administrators must use the documented local recovery procedure.",
        },
    )


def password_change_needed(user: User) -> bool:
    return bool(
        user.password_change_required
        or (
            user.password_expires_at
            and not user.password_never_expires
            and utc_aware(user.password_expires_at) <= datetime.now(UTC)
        )
    )


def authentication_action(db: Session, user: User, *, password_mfa_verified: bool = False) -> str:
    if (
        not user
        or not user.is_active
        or user.deleted_at
        or (user.locked_until and utc_aware(user.locked_until) > datetime.now(UTC))
    ):
        raise recovery_error()
    # Root recovery must verify its factor before allowing a password mutation.
    # The verified continuation is issued only by the MFA endpoints, never from
    # a client-supplied flag, and is bound to the account security generation.
    if password_change_needed(user) and (not user.is_super_admin or password_mfa_verified):
        return "password_change"
    if user.two_factor_method == "webauthn":
        from app.domains.auth.webauthn_service import active_credentials, enabled

        enabled()
        if not active_credentials(db, user):
            raise recovery_error()
        return "second_factor"
    enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == user.id))
    active = bool(enrollment and enrollment.verified_at and not enrollment.disabled_at)
    if user.two_factor_method not in {None, "totp"}:
        raise recovery_error()
    if active:
        if user.two_factor_method != "totp":
            raise recovery_error()
        try:
            _decode_totp_secret(stored_totp_secret(enrollment))
        except (RuntimeError, ValueError, UnicodeError):
            raise recovery_error() from None
        return "second_factor"
    if user.two_factor_method is not None:
        raise recovery_error()
    return (
        "two_factor_enrollment" if (user.is_super_admin or user.two_factor_required) else "password"
    )


def session_satisfies_policy(db: Session, user: User, session: AuthSession) -> bool:
    if session.security_generation != user.security_generation or password_change_needed(user):
        return False
    try:
        action = authentication_action(db, user)
    except HTTPException:
        return False
    return (action == "password" and session.authentication_strength in {"password", "mfa"}) or (
        action == "second_factor" and session.authentication_strength == "mfa"
    )


def _clear_setup(enrollment: TotpEnrollment) -> None:
    enrollment.pending_secret_ciphertext = None
    enrollment.pending_authentication_id = None
    enrollment.pending_session_id = None
    enrollment.pending_expires_at = None
    enrollment.pending_attempt_count = 0


def start_totp_enrollment(
    db: Session,
    user: User,
    source_ip: str | None,
    *,
    pending: PendingAuthentication | None = None,
    session: AuthSession | None = None,
    restart: bool = False,
    verified_method_switch: bool = False,
) -> dict:
    if user.two_factor_method == "webauthn" and not verified_method_switch:
        raise recovery_error()
    if not pending and not session:
        raise recovery_error()
    if session and session.verification_attempt_count >= 5:
        raise HTTPException(
            429,
            {
                "code": "challenge_locked",
                "message": "Too many verification attempts. Sign in again.",
            },
        )
    enrollment = db.scalar(
        select(TotpEnrollment).where(TotpEnrollment.user_id == user.id).with_for_update()
    )
    # Retries and React StrictMode must not replace a QR code still being displayed.
    if (
        pending
        and not restart
        and enrollment
        and enrollment.pending_secret_ciphertext
        and enrollment.pending_authentication_id == pending.id
        and enrollment.pending_expires_at
        and utc_aware(enrollment.pending_expires_at) > datetime.now(UTC)
    ):
        try:
            secret = reveal_secret(enrollment.pending_secret_ciphertext)
        except (RuntimeError, ValueError, UnicodeError):
            raise recovery_error() from None
        db.commit()
        return {
            "status": "verification_required",
            "issuer": TOTP_ISSUER,
            "account_name": user.email or user.username,
            "otpauth_uri": _totp_uri(user, secret),
        }
    secret = _new_totp_secret()
    if not enrollment:
        enrollment = TotpEnrollment(user_id=user.id, secret_ciphertext=protect_secret(secret))
        db.add(enrollment)
    elif not enrollment.verified_at or enrollment.disabled_at:
        enrollment.secret_ciphertext = protect_secret(secret)
        enrollment.verified_at = None
        enrollment.disabled_at = None
    enrollment.pending_secret_ciphertext = protect_secret(secret)
    enrollment.pending_authentication_id = pending.id if pending else None
    enrollment.pending_session_id = session.id if session else None
    now = datetime.now(UTC)
    enrollment.pending_expires_at = (
        min(
            utc_aware(pending.expires_at),
            now + timedelta(minutes=get_settings().pending_auth_ttl_minutes),
        )
        if pending
        else now + timedelta(minutes=get_settings().pending_auth_ttl_minutes)
    )
    enrollment.pending_attempt_count = 0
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


def cancel_totp_enrollment(
    db: Session,
    user: User,
    source_ip: str | None,
    *,
    pending: PendingAuthentication | None = None,
    session: AuthSession | None = None,
) -> dict:
    enrollment = db.scalar(
        select(TotpEnrollment).where(TotpEnrollment.user_id == user.id).with_for_update()
    )
    if enrollment:
        if (pending and enrollment.pending_authentication_id != pending.id) or (
            session and enrollment.pending_session_id != session.id
        ):
            raise HTTPException(
                409,
                {
                    "code": "totp_setup_stale",
                    "message": "Restart authenticator setup from this sign-in or session.",
                },
            )
        _clear_setup(enrollment)
        if not enrollment.verified_at:
            enrollment.disabled_at = datetime.now(UTC)
            if user.two_factor_method != "webauthn":
                user.two_factor_method = None
    if pending:
        pending.consumed_at = datetime.now(UTC)
    record_audit(
        db,
        action="auth.totp_enrollment_cancelled",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=source_ip,
    )
    db.commit()
    return {
        "status": "enabled"
        if enrollment and enrollment.verified_at and not enrollment.disabled_at
        else "not_configured"
    }


def _accepted_step(secret: str, code: str) -> int | None:
    if not code.isascii() or not code.isdigit() or len(code) != TOTP_DIGITS:
        return None
    counter = int(time.time() // TOTP_PERIOD_SECONDS)
    for step in range(counter - 1, counter + 2):
        if hmac.compare_digest(_totp_code(secret, step), code):
            return step
    return None


def _consume_totp(db: Session, enrollment: TotpEnrollment, code: str) -> bool:
    try:
        step = _accepted_step(stored_totp_secret(enrollment), code)
    except (RuntimeError, ValueError, UnicodeError):
        raise recovery_error() from None
    if step is None:
        return False
    changed = db.execute(
        update(TotpEnrollment)
        .where(
            TotpEnrollment.id == enrollment.id,
            or_(
                TotpEnrollment.last_accepted_step.is_(None),
                TotpEnrollment.last_accepted_step < step,
            ),
        )
        .values(last_accepted_step=step)
    )
    return changed.rowcount == 1


def verify_totp_enrollment(
    db: Session,
    user: User,
    code: str,
    source_ip: str | None,
    *,
    pending: PendingAuthentication | None = None,
    session: AuthSession | None = None,
) -> dict:
    enrollment = db.scalar(
        select(TotpEnrollment).where(TotpEnrollment.user_id == user.id).with_for_update()
    )
    if not enrollment or not enrollment.pending_secret_ciphertext:
        raise HTTPException(
            409, {"code": "totp_not_started", "message": "Start authenticator setup first."}
        )
    if (
        (not pending and not session)
        or (pending and enrollment.pending_authentication_id != pending.id)
        or (session and enrollment.pending_session_id != session.id)
    ):
        raise HTTPException(
            409,
            {
                "code": "totp_setup_stale",
                "message": "Restart authenticator setup from this sign-in or session.",
            },
        )
    if not enrollment.pending_expires_at or utc_aware(
        enrollment.pending_expires_at
    ) <= datetime.now(UTC):
        raise HTTPException(
            401,
            {
                "code": "totp_setup_expired",
                "message": "Authenticator setup expired. Restart setup.",
            },
        )
    if enrollment.pending_attempt_count >= 5:
        raise HTTPException(
            429,
            {
                "code": "challenge_locked",
                "message": "Too many verification attempts. Restart setup.",
            },
        )
    try:
        step = _accepted_step(reveal_secret(enrollment.pending_secret_ciphertext), code)
    except (RuntimeError, ValueError, UnicodeError):
        raise recovery_error() from None
    if step is None:
        enrollment.pending_attempt_count += 1
        if pending:
            pending.attempt_count += 1
        if session:
            session.verification_attempt_count += 1
        db.commit()
        raise HTTPException(
            400, {"code": "totp_invalid", "message": "The authenticator code is incorrect."}
        )
    recovery_codes = [
        f"{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}" for _ in range(10)
    ]
    db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).delete()
    db.add_all(RecoveryCode(user_id=user.id, code_hash=hash_token(code)) for code in recovery_codes)
    enrollment.secret_ciphertext = enrollment.pending_secret_ciphertext
    enrollment.verified_at = datetime.now(UTC)
    enrollment.disabled_at = None
    enrollment.last_accepted_step = step
    _clear_setup(enrollment)
    if user.two_factor_method == "webauthn":
        from app.domains.auth.webauthn_service import revoke_credentials

        revoke_credentials(db, user, source_ip)
    user.two_factor_method = "totp"
    # The administrator's requirement is independent of voluntary enrollment.
    invalidate_security(db, user, preserve_session=session, strength="mfa")
    if pending:
        pending.consumed_at = datetime.now(UTC)
    record_audit(
        db,
        action="auth.totp_enrollment_verified",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=source_ip,
    )
    if not pending:
        db.commit()
    return {"status": "enabled", "recovery_codes": recovery_codes}


def disable_totp_enrollment(
    db: Session, user: User, code: str, source_ip: str | None, *, session: AuthSession
) -> dict:
    if user.is_super_admin or user.two_factor_required:
        raise HTTPException(
            409,
            {
                "code": "mfa_required",
                "message": "Your administrator requires MFA. Contact your administrator for factor recovery.",
            },
        )
    enrollment = db.scalar(
        select(TotpEnrollment).where(TotpEnrollment.user_id == user.id).with_for_update()
    )
    if (
        user.two_factor_method != "totp"
        or not enrollment
        or not enrollment.verified_at
        or enrollment.disabled_at
    ):
        raise HTTPException(
            409, {"code": "totp_not_active", "message": "Authenticator App is not active."}
        )
    if not _consume_totp(db, enrollment, code):
        session.verification_attempt_count += 1
        db.commit()
        raise HTTPException(
            400,
            {
                "code": "totp_invalid",
                "message": "The authenticator code is incorrect or already used.",
            },
        )
    enrollment.disabled_at = datetime.now(UTC)
    _clear_setup(enrollment)
    db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).delete()
    user.two_factor_method = None
    invalidate_security(db, user, preserve_session=session, strength="password")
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
        security_generation=user.security_generation,
        required_action=required_action,
        method=method,
        created_at=now,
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
    account = lock_user(db, pending.user_id)
    pending = db.scalar(
        select(PendingAuthentication)
        .where(PendingAuthentication.id == pending.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)
    if pending.consumed_at or utc_aware(pending.expires_at) <= now:
        raise HTTPException(
            401, {"code": "challenge_invalid", "message": "Verification expired. Sign in again."}
        )
    if (
        not account
        or not account.is_active
        or account.deleted_at
        or pending.security_generation != account.security_generation
        or (account.locked_until and utc_aware(account.locked_until) > now)
    ):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "challenge_invalid", "message": "Verification expired. Sign in again."},
        )
    verified_password_change = (
        pending.required_action == "password_change" and pending.method == "mfa"
    )
    if (
        (
            account.is_super_admin
            and pending.required_action == "password_change"
            and not verified_password_change
        )
        or (
            verified_password_change
            and not 0 <= (now - utc_aware(pending.created_at)).total_seconds() <= 300
        )
        or authentication_action(db, account, password_mfa_verified=verified_password_change)
        != pending.required_action
    ):
        raise HTTPException(
            401,
            {"code": "challenge_invalid", "message": "Account security changed. Sign in again."},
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
    valid = bool(
        user
        and user.two_factor_method == "totp"
        and enrollment
        and _consume_totp(db, enrollment, code)
    )
    if not valid:
        recovery = db.scalar(
            select(RecoveryCode).where(
                RecoveryCode.user_id == pending.user_id,
                RecoveryCode.code_hash == hash_token(code.upper()),
                RecoveryCode.used_at.is_(None),
            )
        )
        if recovery:
            result = db.execute(
                update(RecoveryCode)
                .where(RecoveryCode.id == recovery.id, RecoveryCode.used_at.is_(None))
                .values(used_at=datetime.now(UTC))
            )
            valid = result.rowcount == 1
            if valid:
                record_audit(
                    db,
                    action="auth.mfa_recovery_code_used",
                    actor=user,
                    target_type="user",
                    target_id=str(user.id),
                    source_ip=pending.source_ip,
                )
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
