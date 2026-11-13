from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import hash_token
from app.domains.auth.service import (
    absolute_session_deadline,
    session_satisfies_policy,
    session_timeout_minutes,
    user_permissions,
    utc_aware,
)
from app.domains.auth.state import lock_user
from app.models.entities import AuthSession, User

bearer = HTTPBearer(auto_error=False)


def get_current_session(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> tuple[User, AuthSession]:
    token = (
        credentials.credentials
        if credentials and credentials.scheme.lower() == "bearer"
        else request.cookies.get("lingaasys_session")
    )
    if not token:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "not_authenticated", "message": "Authentication required"},
        )
    if not credentials and request.method not in {"GET", "HEAD", "OPTIONS"}:
        if (
            request.headers.get("origin") not in get_settings().allowed_origins
            or request.headers.get("x-lingaasys-request") != "browser"
        ):
            raise HTTPException(
                403, {"code": "csrf_rejected", "message": "Request origin could not be verified."}
            )
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    now = datetime.now(UTC)
    if (
        not session
        or session.revoked_at
        or min(
            utc_aware(session.expires_at),
            utc_aware(session.last_activity_at) + timedelta(minutes=session_timeout_minutes(db)),
        )
        <= now
    ):
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "session_invalid", "message": "Session is invalid or expired"},
        )
    user = lock_user(db, session.user_id)
    session = db.scalar(
        select(AuthSession)
        .where(AuthSession.id == session.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)
    if not user or not user.is_active or user.deleted_at:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "account_inactive", "message": "Account is unavailable"},
        )
    if (
        session.revoked_at
        or min(
            utc_aware(session.expires_at),
            utc_aware(session.last_activity_at) + timedelta(minutes=session_timeout_minutes(db)),
        )
        <= now
        or session.verification_attempt_count >= 5
        or (
            absolute_session_deadline(user, session) is not None
            and absolute_session_deadline(user, session) <= now
        )
        or not session_satisfies_policy(db, user, session)
    ):
        raise HTTPException(
            401, {"code": "session_invalid", "message": "Account security changed. Sign in again."}
        )
    return user, session


def get_current_user(current: tuple[User, AuthSession] = Depends(get_current_session)) -> User:
    return current[0]


def require_permissions(*required: str) -> Callable:
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.is_super_admin or set(required).issubset(user_permissions(user)):
            return user
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"code": "permission_denied", "message": "You do not have permission for this action"},
        )

    return dependency


def require_super_admin(user: User = Depends(get_current_user)) -> User:
    """Root-account guard for sensitive security surfaces.

    Catalog permissions such as ``usb_events:view`` are intentionally *not*
    sufficient for these surfaces: ordinary role membership must never grant
    them. Any future USB Events endpoint must depend on this guard so that the
    server, not the browser, makes the decision.
    """
    if not user.is_super_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {
                "code": "super_admin_required",
                "message": "Only the root Super Admin account may access this security surface.",
            },
        )
    return user


def request_ip(request: Request) -> str | None:
    return request.client.host if request.client else None
