from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    effective_password_policy,
    hash_password,
    password_policy_errors,
    user_password_policy,
    verify_password,
)
from app.domains.auth.dependencies import get_current_session, get_current_user, request_ip
from app.domains.auth.freshness import require_recent_account_security
from app.domains.auth.profile import update_own_profile
from app.domains.auth.schemas import (
    BootstrapRequest,
    ChallengeTokenRequest,
    ChallengeTotpStartRequest,
    ChallengeVerifyRequest,
    LoginRequest,
    PasswordChangeRequest,
    PendingPasswordChangeRequest,
    ProfileUpdateRequest,
    TotpVerifyRequest,
)
from app.domains.auth.service import (
    absolute_session_deadline,
    authenticate,
    authentication_action,
    bootstrap_admin,
    bootstrap_open,
    cancel_totp_enrollment,
    create_pending_authentication,
    create_session,
    disable_totp_enrollment,
    password_change_needed,
    password_expiry_for,
    require_pending_authentication,
    session_expiry_for,
    session_timeout_minutes,
    start_totp_enrollment,
    totp_status,
    user_payload,
    utc_aware,
    verify_login_totp,
    verify_totp_enrollment,
)
from app.domains.auth.state import invalidate_security
from app.models.entities import (
    AuthSession,
    User,
)

router = APIRouter(tags=["authentication"])
login_attempts: dict[str, deque[datetime]] = defaultdict(deque)


def session_response(
    db: Session, user: User, request: Request, response: Response, *, strength: str = "password"
) -> dict:
    token, session = create_session(
        db, user, request_ip(request), request.headers.get("user-agent"), strength=strength
    )
    if (
        request.headers.get("x-lingaasys-request") == "browser"
        and request.headers.get("origin") in get_settings().allowed_origins
    ):
        response.set_cookie(
            "lingaasys_session",
            token,
            httponly=True,
            secure=get_settings().environment not in {"development", "test"},
            samesite="strict",
            path="/api/v1",
        )
    response.headers["Cache-Control"] = "no-store"
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in_seconds": max(
            1, int((utc_aware(session.expires_at) - datetime.now(UTC)).total_seconds())
        ),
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


def email_otp_unavailable() -> None:
    raise HTTPException(
        status.HTTP_404_NOT_FOUND,
        {
            "code": "email_otp_disabled",
            "message": "Email OTP is not available in this release.",
        },
    )


def next_authentication_step(db: Session, user: User, request: Request, response: Response) -> dict:
    action = authentication_action(db, user)
    if action == "password_change":
        token, _ = create_pending_authentication(
            db,
            user,
            required_action="password_change",
            method=None,
            source_ip=request_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
        return challenge_response(token, user, state="password_change_required")
    if action in {"second_factor", "two_factor_enrollment"}:
        token, _ = create_pending_authentication(
            db,
            user,
            required_action=action,
            method=user.two_factor_method if action == "second_factor" else "totp",
            source_ip=request_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
        return challenge_response(
            token,
            user,
            state="second_factor_required"
            if action == "second_factor"
            else "two_factor_enrollment_required",
            method=user.two_factor_method if action == "second_factor" else "totp",
        )
    return session_response(db, user, request, response)


def verified_mfa_step(db: Session, user: User, request: Request, response: Response) -> dict:
    if user.is_super_admin and password_change_needed(user):
        token, _ = create_pending_authentication(
            db,
            user,
            required_action="password_change",
            method="mfa",
            source_ip=request_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
        return challenge_response(token, user, state="password_change_required")
    return session_response(db, user, request, response, strength="mfa")


@router.get("/bootstrap/status")
def bootstrap_status(db: Session = Depends(get_db)):
    return {
        "data": {
            "bootstrap_required": bootstrap_open(db),
            "password_policy": effective_password_policy(),
        }
    }


@router.post("/bootstrap", status_code=status.HTTP_201_CREATED)
def bootstrap(payload: BootstrapRequest, request: Request, db: Session = Depends(get_db)):
    user = bootstrap_admin(
        db, **payload.model_dump(exclude={"confirm_password"}), source_ip=request_ip(request)
    )
    return {"data": user_payload(user)}


@router.post("/auth/login")
def login(
    payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)
):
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
    return {"data": next_authentication_step(db, user, request, response)}


@router.post("/auth/challenge/verify")
def verify_challenge(
    payload: ChallengeVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    pending = require_pending_authentication(
        db, payload.pending_token, required_action="second_factor"
    )
    if pending.method not in {"totp", "webauthn"}:
        raise HTTPException(status.HTTP_409_CONFLICT, "Unsupported verification method")
    user = verify_login_totp(db, pending, payload.code)
    record_audit(
        db,
        action="auth.second_factor_verified",
        actor=user,
        target_type="pending_authentication",
        target_id=str(pending.id),
        source_ip=request_ip(request),
        metadata={"method": pending.method},
    )
    return {"data": verified_mfa_step(db, user, request, response)}


@router.post("/auth/challenge/resend")
def resend_challenge():
    raise HTTPException(
        status.HTTP_404_NOT_FOUND,
        {"code": "email_otp_disabled", "message": "Email OTP is not available in this release."},
    )


@router.post("/auth/challenge/password")
def pending_password_change(
    payload: PendingPasswordChangeRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    pending = require_pending_authentication(
        db, payload.pending_token, required_action="password_change"
    )
    user = db.get(User, pending.user_id)
    errors = password_policy_errors(
        payload.new_password,
        username=user.username,
        email=user.email or "",
        display_name=user.display_name,
        policy=user_password_policy(user),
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
    invalidate_security(db, user)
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
    db.flush()
    if user.is_super_admin and pending.method == "mfa":
        return {"data": session_response(db, user, request, response, strength="mfa")}
    return {"data": next_authentication_step(db, user, request, response)}


@router.post("/auth/challenge/totp/start")
def challenge_totp_start(
    payload: ChallengeTotpStartRequest, request: Request, db: Session = Depends(get_db)
):
    pending = require_pending_authentication(
        db, payload.pending_token, required_action="two_factor_enrollment"
    )
    user = db.get(User, pending.user_id)
    return {
        "data": start_totp_enrollment(
            db, user, request_ip(request), pending=pending, restart=payload.restart
        )
    }


@router.post("/auth/challenge/totp/verify")
def challenge_totp_verify(
    payload: ChallengeVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    pending = require_pending_authentication(
        db, payload.pending_token, required_action="two_factor_enrollment"
    )
    user = db.get(User, pending.user_id)
    result = verify_totp_enrollment(db, user, payload.code, request_ip(request), pending=pending)
    pending.consumed_at = datetime.now(UTC)
    return {
        "data": verified_mfa_step(db, user, request, response)
        | {"recovery_codes": result["recovery_codes"]}
    }


@router.get("/auth/two-factor/methods")
def two_factor_methods(_: User = Depends(get_current_user)):
    return {"data": {"totp": True, "webauthn": get_settings().webauthn_enabled}}


@router.put("/auth/two-factor/method")
def set_two_factor_method():
    raise HTTPException(
        status.HTTP_404_NOT_FOUND,
        {
            "code": "method_selection_disabled",
            "message": "Use the verified method replacement workflow in My Account.",
        },
    )


@router.get("/auth/email-otp/status")
def email_otp_status():
    email_otp_unavailable()


@router.post("/auth/email-otp/start")
def start_email_otp_enrollment():
    email_otp_unavailable()


@router.post("/auth/email-otp/resend")
def resend_email_otp_enrollment():
    email_otp_unavailable()


@router.post("/auth/email-otp/verify")
def verify_email_otp_enrollment():
    email_otp_unavailable()


@router.post("/auth/email-otp/disable/start")
def start_email_otp_disable():
    email_otp_unavailable()


@router.post("/auth/email-otp/disable/verify")
def verify_email_otp_disable():
    email_otp_unavailable()


@router.get("/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"data": user_payload(user)}


@router.patch("/auth/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    response: Response,
    current: tuple[User, AuthSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user, session = current
    try:
        revoked = update_own_profile(db, user, session, payload, request_ip(request))
        result = {"user": user_payload(user), "sessions_revoked": revoked}
        db.commit()
    except IntegrityError:
        # A concurrent creation/rename may claim the username after the check.
        # Roll back both profile fields, audit and session revocation together.
        db.rollback()
        raise HTTPException(
            409, {"code": "username_unavailable", "message": "That username is already in use."}
        ) from None
    if revoked:
        response.delete_cookie("lingaasys_session", path="/api/v1")
    response.headers["Cache-Control"] = "no-store"
    return {"data": result}


def session_metadata(db: Session, session: AuthSession) -> dict:
    timeout = session_timeout_minutes(db)
    deadline = min(
        utc_aware(session.expires_at),
        utc_aware(session.last_activity_at) + timedelta(minutes=timeout),
    )
    absolute = absolute_session_deadline(db.get(User, session.user_id), session)
    if absolute is not None:
        deadline = min(deadline, absolute)
    return {
        "timeout_seconds": timeout * 60,
        "remaining_seconds": max(0, (deadline - datetime.now(UTC)).total_seconds()),
    }


@router.get("/auth/session")
def inspect_session(
    response: Response,
    current: tuple[User, AuthSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    return {"data": session_metadata(db, current[1])}


@router.post("/auth/activity")
def record_activity(
    response: Response,
    current: tuple[User, AuthSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    session = current[1]
    session.last_activity_at = datetime.now(UTC)
    session.expires_at = session_expiry_for(db)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"data": session_metadata(db, session)}


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    current: tuple[User, AuthSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user, session = current
    session.revoked_at = datetime.now(UTC)
    response.delete_cookie("lingaasys_session", path="/api/v1")
    record_audit(
        db,
        action="auth.logout",
        actor=user,
        target_type="session",
        target_id=str(session.id),
        source_ip=request_ip(request),
    )
    db.commit()


@router.post("/auth/session-timeout", status_code=status.HTTP_204_NO_CONTENT)
def session_timeout(
    request: Request,
    current: tuple[User, AuthSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user, session = current
    session.revoked_at = datetime.now(UTC)
    record_audit(
        db,
        action="auth.session_timeout",
        actor=user,
        target_type="session",
        target_id=str(session.id),
        source_ip=request_ip(request),
        metadata={"reason": "inactivity"},
    )
    db.commit()


@router.get("/auth/totp/status")
def get_totp_status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"data": totp_status(db, user)}


@router.post("/auth/totp/start", dependencies=[Depends(require_recent_account_security)])
def start_totp(
    request: Request,
    current: tuple[User, AuthSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user, session = current
    return {"data": start_totp_enrollment(db, user, request_ip(request), session=session)}


@router.post("/auth/totp/verify", dependencies=[Depends(require_recent_account_security)])
def verify_totp(
    payload: TotpVerifyRequest,
    request: Request,
    current: tuple[User, AuthSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user, session = current
    return {
        "data": verify_totp_enrollment(db, user, payload.code, request_ip(request), session=session)
    }


@router.post("/auth/totp/cancel")
def cancel_totp(
    request: Request,
    current: tuple[User, AuthSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user, session = current
    return {"data": cancel_totp_enrollment(db, user, request_ip(request), session=session)}


@router.post("/auth/totp/disable", dependencies=[Depends(require_recent_account_security)])
def disable_totp(
    payload: TotpVerifyRequest,
    request: Request,
    current: tuple[User, AuthSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user, session = current
    return {
        "data": disable_totp_enrollment(
            db, user, payload.code, request_ip(request), session=session
        )
    }


@router.post("/auth/challenge/totp/cancel")
def cancel_challenge_totp(
    payload: ChallengeTokenRequest, request: Request, db: Session = Depends(get_db)
):
    pending = require_pending_authentication(
        db, payload.pending_token, required_action="two_factor_enrollment"
    )
    user = db.get(User, pending.user_id)
    return {"data": cancel_totp_enrollment(db, user, request_ip(request), pending=pending)}


@router.get("/auth/password-policy")
def get_password_policy(user: User = Depends(get_current_user)):
    # Fresh metadata only: no password/session mutation or user-supplied role flag.
    return {"data": user_password_policy(user)}


@router.post("/auth/password", dependencies=[Depends(require_recent_account_security)])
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
        payload.new_password,
        username=user.username,
        email=user.email or "",
        display_name=user.display_name,
        policy=user_password_policy(user),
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
    invalidate_security(db, user)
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
