import secrets
import smtplib
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import hash_password, hash_token, password_policy_errors, verify_password
from app.domains.auth.dependencies import get_current_session, get_current_user, request_ip
from app.domains.auth.schemas import (
    BootstrapRequest,
    ChallengeTokenRequest,
    ChallengeVerifyRequest,
    LoginRequest,
    PasswordChangeRequest,
    PendingPasswordChangeRequest,
    TotpVerifyRequest,
    TwoFactorMethodRequest,
)
from app.domains.auth.service import (
    authenticate,
    bootstrap_admin,
    bootstrap_open,
    create_pending_authentication,
    create_session,
    password_expiry_for,
    require_pending_authentication,
    start_totp_enrollment,
    totp_status,
    user_payload,
    utc_aware,
    verify_email_otp,
    verify_login_totp,
    verify_totp_enrollment,
)
from app.domains.notifications.service import get_effective_smtp_configuration, send_smtp_message
from app.models.entities import (
    AuthSession,
    PendingAuthentication,
    SystemSetting,
    TotpEnrollment,
    User,
)

router = APIRouter(tags=["authentication"])
login_attempts: dict[str, deque[datetime]] = defaultdict(deque)


def session_response(db: Session, user: User, request: Request) -> dict:
    token, _ = create_session(db, user, request_ip(request), request.headers.get("user-agent"))
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in_seconds": get_settings().session_ttl_minutes * 60,
        "authentication_state": "authenticated",
        "requires_second_factor": False,
        "pending_token": None,
        "method": None,
        "user": user_payload(user),
    }


def challenge_response(
    pending_token: str,
    user: User,
    *,
    state: str,
    method: str | None = None,
) -> dict:
    return {
        "access_token": None,
        "token_type": None,
        "expires_in_seconds": get_settings().pending_auth_ttl_minutes * 60,
        "authentication_state": state,
        "requires_second_factor": state
        in {"second_factor_required", "two_factor_enrollment_required"},
        "pending_token": pending_token,
        "method": method,
        "user": user_payload(user),
    }


def mask_email(address: str | None) -> str | None:
    if not address or "@" not in address:
        return None
    local, domain = address.split("@", 1)
    if len(local) <= 2:
        visible = local[:1]
    else:
        visible = local[0] + "*" * max(len(local) - 2, 1) + local[-1]
    return f"{visible}@{domain}"


def send_email_challenge(
    db: Session,
    user: User,
    otp: str,
    *,
    require_verified: bool,
    purpose: str,
) -> None:
    configuration = get_effective_smtp_configuration(db, require_ready=True)
    if not configuration or not user.email or (require_verified and not user.email_verified_at):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {
                "code": "email_otp_unavailable",
                "message": "Email verification is not available. Contact an administrator.",
            },
        )
    try:
        send_smtp_message(
            configuration,
            recipient=user.email,
            subject="Your LingaaSys360 verification code",
            body=f"Your one-time verification code is {otp}. It expires shortly and can be used once.",
        )
    except (OSError, RuntimeError, smtplib.SMTPException) as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {
                "code": "email_otp_unavailable",
                "message": "Email verification could not be delivered. Try again later.",
            },
        ) from exc
    record_audit(
        db,
        action="auth.email_otp_sent",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=None,
        metadata={"purpose": purpose, "destination": mask_email(user.email)},
    )
    db.commit()


def next_authentication_step(db: Session, user: User, request: Request) -> dict:
    if user.password_change_required:
        token, _ = create_pending_authentication(
            db,
            user,
            required_action="password_change",
            method=None,
            source_ip=request_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
        return challenge_response(token, user, state="password_change_required")
    if user.two_factor_required and not user.two_factor_method:
        token, _ = create_pending_authentication(
            db,
            user,
            required_action="two_factor_enrollment",
            method="totp",
            source_ip=request_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
        return challenge_response(
            token, user, state="two_factor_enrollment_required", method="totp"
        )
    if user.two_factor_required:
        method = user.two_factor_method or "totp"
        otp = f"{secrets.randbelow(1_000_000):06d}" if method == "email" else None
        token, _ = create_pending_authentication(
            db,
            user,
            required_action="second_factor",
            method=method,
            source_ip=request_ip(request),
            user_agent=request.headers.get("user-agent"),
            otp=otp,
        )
        if otp:
            send_email_challenge(
                db, user, otp, require_verified=True, purpose="login_second_factor"
            )
        return challenge_response(token, user, state="second_factor_required", method=method)
    return session_response(db, user, request)


@router.get("/bootstrap/status")
def bootstrap_status(db: Session = Depends(get_db)):
    return {"data": {"bootstrap_required": bootstrap_open(db)}}


@router.post("/bootstrap", status_code=status.HTTP_201_CREATED)
def bootstrap(payload: BootstrapRequest, request: Request, db: Session = Depends(get_db)):
    user = bootstrap_admin(
        db, **payload.model_dump(exclude={"confirm_password"}), source_ip=request_ip(request)
    )
    return {"data": user_payload(user)}


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    key = f"{request_ip(request)}:{payload.username.lower()}"
    now = datetime.now(UTC)
    attempts = login_attempts[key]
    while attempts and attempts[0] < now - timedelta(minutes=5):
        attempts.popleft()
    if len(attempts) >= 5:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            {
                "code": "login_rate_limited",
                "message": "Too many sign-in attempts. Try again later.",
            },
        )
    user = authenticate(db, payload.username, payload.password)
    if not user:
        attempts.append(now)
        record_audit(
            db,
            action="auth.login_failed",
            target_type="user",
            target_id=payload.username.lower(),
            source_ip=request_ip(request),
        )
        db.commit()
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "invalid_credentials", "message": "Invalid username or password"},
        )
    attempts.clear()
    return {"data": next_authentication_step(db, user, request)}


@router.post("/auth/challenge/verify")
def verify_challenge(
    payload: ChallengeVerifyRequest, request: Request, db: Session = Depends(get_db)
):
    pending = require_pending_authentication(
        db, payload.pending_token, required_action="second_factor"
    )
    if pending.method == "totp":
        user = verify_login_totp(db, pending, payload.code)
    elif pending.method == "email":
        user = verify_email_otp(db, pending, payload.code)
    else:
        raise HTTPException(status.HTTP_409_CONFLICT, "Unsupported verification method")
    record_audit(
        db,
        action="auth.second_factor_verified",
        actor=user,
        target_type="pending_authentication",
        target_id=str(pending.id),
        source_ip=request_ip(request),
        metadata={"method": pending.method},
    )
    db.commit()
    return {"data": session_response(db, user, request)}


@router.post("/auth/challenge/resend")
def resend_challenge(
    payload: ChallengeTokenRequest, request: Request, db: Session = Depends(get_db)
):
    pending = require_pending_authentication(
        db, payload.pending_token, required_action="second_factor"
    )
    if pending.method != "email":
        raise HTTPException(status.HTTP_409_CONFLICT, "This challenge cannot be resent")
    now = datetime.now(UTC)
    if pending.resend_available_at and pending.resend_available_at > now:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            {"code": "resend_cooldown", "message": "Wait before requesting another code."},
        )
    user = db.get(User, pending.user_id)
    otp = f"{secrets.randbelow(1_000_000):06d}"
    send_email_challenge(
        db, user, otp, require_verified=True, purpose="login_second_factor_resend"
    )
    pending.otp_hash = hash_token(otp)
    pending.expires_at = now + timedelta(minutes=get_settings().email_otp_ttl_minutes)
    pending.resend_available_at = now + timedelta(seconds=get_settings().email_otp_resend_seconds)
    pending.attempt_count = 0
    record_audit(
        db,
        action="auth.email_otp_resent",
        actor=user,
        target_type="pending_authentication",
        target_id=str(pending.id),
        source_ip=request_ip(request),
    )
    db.commit()
    return {"data": {"resent": True, "cooldown_seconds": get_settings().email_otp_resend_seconds}}


@router.post("/auth/challenge/password")
def pending_password_change(
    payload: PendingPasswordChangeRequest, request: Request, db: Session = Depends(get_db)
):
    pending = require_pending_authentication(
        db, payload.pending_token, required_action="password_change"
    )
    user = db.get(User, pending.user_id)
    errors = password_policy_errors(
        payload.new_password, username=user.username, email=user.email or ""
    )
    if errors:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"code": "weak_password", "message": ". ".join(errors)},
        )
    if verify_password(payload.new_password, user.password_hash):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "password_reused", "message": "Choose a different password."},
        )
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = datetime.now(UTC)
    user.password_change_required = False
    user.password_expires_at = password_expiry_for(db, user)
    pending.consumed_at = datetime.now(UTC)
    record_audit(
        db,
        action="auth.password_changed",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=request_ip(request),
        metadata={"required_change": True},
    )
    db.commit()
    return {"data": next_authentication_step(db, user, request)}


@router.post("/auth/challenge/totp/start")
def challenge_totp_start(
    payload: ChallengeTokenRequest, request: Request, db: Session = Depends(get_db)
):
    pending = require_pending_authentication(
        db, payload.pending_token, required_action="two_factor_enrollment"
    )
    user = db.get(User, pending.user_id)
    return {"data": start_totp_enrollment(db, user, request_ip(request))}


@router.post("/auth/challenge/totp/verify")
def challenge_totp_verify(
    payload: ChallengeVerifyRequest, request: Request, db: Session = Depends(get_db)
):
    pending = require_pending_authentication(
        db, payload.pending_token, required_action="two_factor_enrollment"
    )
    user = db.get(User, pending.user_id)
    result = verify_totp_enrollment(db, user, payload.code, request_ip(request))
    pending.consumed_at = datetime.now(UTC)
    db.commit()
    return {
        "data": session_response(db, user, request) | {"recovery_codes": result["recovery_codes"]}
    }


def email_otp_allowed(db: Session) -> bool:
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "security"))
    return bool((setting.value_json if setting else {}).get("allow_email_otp", True))


def require_owned_email_otp_enrollment(
    db: Session, token: str, user: User
) -> PendingAuthentication:
    pending = require_pending_authentication(
        db, token, required_action="email_otp_enrollment"
    )
    if pending.user_id != user.id or pending.method != "email":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"code": "challenge_forbidden", "message": "Verification challenge is unavailable."},
        )
    return pending


@router.get("/auth/two-factor/methods")
def two_factor_methods(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "data": {
            "totp": True,
            "email": bool(
                email_otp_allowed(db)
                and get_effective_smtp_configuration(db, require_ready=True)
                and user.email
            ),
            "email_verified": bool(user.email and user.email_verified_at),
            "email_destination": mask_email(user.email),
        }
    }


@router.put("/auth/two-factor/method")
def set_two_factor_method(
    payload: TwoFactorMethodRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.method == "totp":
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
                {"code": "totp_not_verified", "message": "Verify an authenticator app first."},
            )
    else:
        if (
            not email_otp_allowed(db)
            or not get_effective_smtp_configuration(db, require_ready=True)
            or not user.email
            or not user.email_verified_at
        ):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {
                    "code": "email_otp_unavailable",
                    "message": "Verify your official account email before selecting Email OTP.",
                },
            )
    user.two_factor_required = True
    user.two_factor_method = payload.method
    record_audit(
        db,
        action="auth.two_factor_method_changed",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=request_ip(request),
        metadata={"method": payload.method},
    )
    db.commit()
    return {"data": {"method": payload.method, "required": True}}




@router.get("/auth/email-otp/status")
def email_otp_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    smtp_available = bool(
        email_otp_allowed(db) and get_effective_smtp_configuration(db, require_ready=True)
    )
    pending = db.scalar(
        select(PendingAuthentication)
        .where(
            PendingAuthentication.user_id == user.id,
            PendingAuthentication.required_action == "email_otp_enrollment",
            PendingAuthentication.consumed_at.is_(None),
        )
        .order_by(PendingAuthentication.created_at.desc())
    )
    now = datetime.now(UTC)
    status_value = (
        "enabled"
        if user.two_factor_method == "email" and user.email_verified_at
        else "not_configured"
    )
    if pending and utc_aware(pending.expires_at) > now:
        status_value = "verification_required"
    if not user.email:
        status_value = "no_email"
    elif not smtp_available:
        status_value = "unavailable"
    return {
        "data": {
            "status": status_value,
            "destination": mask_email(user.email),
            "email_verified_at": user.email_verified_at,
            "pending_token": None,
            "cooldown_seconds": max(
                0,
                int((utc_aware(pending.resend_available_at or now) - now).total_seconds()),
            )
            if pending
            else 0,
        }
    }


@router.post("/auth/email-otp/start")
def start_email_otp_enrollment(
    request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    if not email_otp_allowed(db) or not get_effective_smtp_configuration(db, require_ready=True):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "email_otp_unavailable", "message": "Email OTP is not available."},
        )
    if not user.email:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "email_required", "message": "Add an official account email first."},
        )
    now = datetime.now(UTC)
    existing = db.scalar(
        select(PendingAuthentication)
        .where(
            PendingAuthentication.user_id == user.id,
            PendingAuthentication.required_action == "email_otp_enrollment",
            PendingAuthentication.method == "email",
            PendingAuthentication.consumed_at.is_(None),
        )
        .order_by(PendingAuthentication.created_at.desc())
    )
    if existing and utc_aware(existing.expires_at) > now:
        resend_at = utc_aware(existing.resend_available_at or now)
        if resend_at > now:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                {
                    "code": "resend_cooldown",
                    "message": "Wait before requesting another verification code.",
                    "cooldown_seconds": int((resend_at - now).total_seconds()),
                },
            )
        existing.consumed_at = now
    otp = f"{secrets.randbelow(1_000_000):06d}"
    token, pending = create_pending_authentication(
        db,
        user,
        required_action="email_otp_enrollment",
        method="email",
        source_ip=request_ip(request),
        user_agent=request.headers.get("user-agent"),
        otp=otp,
    )
    send_email_challenge(db, user, otp, require_verified=False, purpose="email_otp_enrollment")
    return {
        "data": {
            "pending_token": token,
            "destination": mask_email(user.email),
            "expires_in_seconds": get_settings().pending_auth_ttl_minutes * 60,
            "cooldown_seconds": get_settings().email_otp_resend_seconds,
            "status": "verification_required",
        }
    }


@router.post("/auth/email-otp/resend")
def resend_email_otp_enrollment(
    payload: ChallengeTokenRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pending = require_owned_email_otp_enrollment(db, payload.pending_token, user)
    now = datetime.now(UTC)
    if pending.resend_available_at and utc_aware(pending.resend_available_at) > now:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            {"code": "resend_cooldown", "message": "Wait before requesting another code."},
        )
    user = db.get(User, pending.user_id)
    otp = f"{secrets.randbelow(1_000_000):06d}"
    send_email_challenge(
        db, user, otp, require_verified=False, purpose="email_otp_enrollment_resend"
    )
    pending.otp_hash = hash_token(otp)
    pending.expires_at = now + timedelta(minutes=get_settings().email_otp_ttl_minutes)
    pending.resend_available_at = now + timedelta(seconds=get_settings().email_otp_resend_seconds)
    pending.attempt_count = 0
    record_audit(
        db,
        action="auth.email_otp_resent",
        actor=user,
        target_type="pending_authentication",
        target_id=str(pending.id),
        source_ip=request_ip(request),
        metadata={"required_action": "email_otp_enrollment"},
    )
    db.commit()
    return {"data": {"resent": True, "cooldown_seconds": get_settings().email_otp_resend_seconds}}


@router.post("/auth/email-otp/verify")
def verify_email_otp_enrollment(
    payload: ChallengeVerifyRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pending = require_owned_email_otp_enrollment(db, payload.pending_token, user)
    user = verify_email_otp(db, pending, payload.code)
    user.email_verified_at = datetime.now(UTC)
    user.two_factor_required = True
    user.two_factor_method = "email"
    record_audit(
        db,
        action="auth.email_otp_verified",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=request_ip(request),
        metadata={"destination": mask_email(user.email)},
    )
    record_audit(
        db,
        action="auth.two_factor_method_changed",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=request_ip(request),
        metadata={"method": "email"},
    )
    db.commit()
    return {
        "data": {"status": "enabled", "method": "email", "destination": mask_email(user.email)}
    }


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"data": user_payload(user)}


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    current: tuple[User, AuthSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user, session = current
    session.revoked_at = datetime.now(UTC)
    record_audit(
        db,
        action="auth.logout",
        actor=user,
        target_type="session",
        target_id=str(session.id),
        source_ip=request_ip(request),
    )
    db.commit()


@router.get("/auth/totp/status")
def get_totp_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"data": totp_status(db, user)}


@router.post("/auth/totp/start")
def start_totp(
    request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return {"data": start_totp_enrollment(db, user, request_ip(request))}


@router.post("/auth/totp/verify")
def verify_totp(
    payload: TotpVerifyRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return {"data": verify_totp_enrollment(db, user, payload.code, request_ip(request))}


@router.post("/auth/password")
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "current_password_invalid", "message": "Current password is incorrect"},
        )
    errors = password_policy_errors(
        payload.new_password, username=user.username, email=user.email or ""
    )
    if errors:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"code": "weak_password", "message": ". ".join(errors)},
        )
    if payload.new_password == payload.current_password:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "password_reused", "message": "New password must be different"},
        )
    user.password_hash = hash_password(payload.new_password)
    user.password_changed_at = datetime.now(UTC)
    user.password_change_required = False
    user.password_expires_at = password_expiry_for(db, user)
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    record_audit(
        db,
        action="auth.password_changed",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=request_ip(request),
    )
    db.commit()
    return {"data": {"password_changed": True, "sessions_revoked": True}}
