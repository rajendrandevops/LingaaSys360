from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_token
from app.domains.auth.service import session_expiry_for, user_permissions, utc_aware
from app.models.entities import AuthSession, User

bearer = HTTPBearer(auto_error=False)


def get_current_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> tuple[User, AuthSession]:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "not_authenticated", "message": "Authentication required"},
        )
    session = db.scalar(
        select(AuthSession).where(AuthSession.token_hash == hash_token(credentials.credentials))
    )
    now = datetime.now(UTC)
    if not session or session.revoked_at or utc_aware(session.expires_at) <= now:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "session_invalid", "message": "Session is invalid or expired"},
        )
    user = db.get(User, session.user_id)
    if not user or not user.is_active or user.deleted_at:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "account_inactive", "message": "Account is unavailable"},
        )
    session.last_activity_at = now
    session.expires_at = session_expiry_for(db)
    db.commit()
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
