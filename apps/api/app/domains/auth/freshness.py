"""Recent authentication gates without extending or replacing session lifetimes."""

from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.domains.auth.dependencies import bearer, get_current_session
from app.domains.auth.service import utc_aware
from app.models.entities import AuthSession, User

FRESH_AUTH_SECONDS = 300


def check_recent_authentication(user: User, session: AuthSession, *, require_mfa: bool) -> None:
    # MFA-strength sessions are issued only after actual factor verification.
    # created_at is deliberately conservative for a session preserved by factor
    # replacement: the user must sign in again if the original login is stale.
    age = (datetime.now(UTC) - utc_aware(session.created_at)).total_seconds()
    if not 0 <= age <= FRESH_AUTH_SECONDS or (
        require_mfa and session.authentication_strength != "mfa"
    ):
        raise HTTPException(
            403,
            {
                "code": "fresh_mfa_required" if require_mfa else "fresh_authentication_required",
                "message": "Sign out and sign in again with the required verification before changing security settings.",
            },
        )


def require_recent_mfa(current: tuple[User, AuthSession] = Depends(get_current_session)) -> User:
    user, session = current
    check_recent_authentication(user, session, require_mfa=True)
    return user


def require_recent_account_security(
    current: tuple[User, AuthSession] = Depends(get_current_session),
) -> User:
    user, session = current
    check_recent_authentication(
        user,
        session,
        require_mfa=bool(user.is_super_admin or user.two_factor_required or user.two_factor_method),
    )
    return user


def require_recent_mfa_for_mutation(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> None:
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_recent_authentication(
            *get_current_session(request, credentials, db), require_mfa=True
        )
