"""Self-service identity updates on the authenticated, locked user row."""

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.security import verify_password
from app.domains.auth.freshness import check_recent_authentication
from app.domains.auth.schemas import ProfileUpdateRequest
from app.domains.auth.state import invalidate_security
from app.models.entities import AuthSession, User


def update_own_profile(
    db: Session,
    user: User,
    session: AuthSession,
    payload: ProfileUpdateRequest,
    source_ip: str | None,
) -> bool:
    """Return whether sessions were revoked; caller commits changes and audit together."""
    username = payload.username.lower()
    renamed = username != user.username
    if renamed:
        check_recent_authentication(
            user,
            session,
            require_mfa=bool(
                user.is_super_admin or user.two_factor_required or user.two_factor_method
            ),
        )
        if not payload.current_password or not verify_password(
            payload.current_password.get_secret_value(),
            user.password_hash,
        ):
            # Use the existing per-session verification budget. Failed password
            # guesses cannot be repeated indefinitely on an authenticated session.
            session.verification_attempt_count += 1
            record_audit(
                db,
                action="auth.profile_update_failed",
                actor=user,
                target_type="user",
                target_id=str(user.id),
                source_ip=source_ip,
                metadata={"reason": "current_password_invalid"},
            )
            db.commit()
            raise HTTPException(
                400,
                {"code": "current_password_invalid", "message": "Current password is incorrect."},
            )
        collision = db.scalar(
            select(User.id).where(
                User.id != user.id,
                (func.lower(User.username) == username) | (func.lower(User.email) == username),
            )
        )
        if collision:
            raise HTTPException(
                409, {"code": "username_unavailable", "message": "That username is already in use."}
            )
    changes = {}
    if renamed:
        changes["username"] = {"previous": user.username, "current": username}
    if payload.display_name != user.display_name:
        changes["display_name"] = {"previous": user.display_name, "current": payload.display_name}
    if not changes:
        return False
    user.username = username
    user.display_name = payload.display_name
    if renamed:
        invalidate_security(db, user)
    record_audit(
        db,
        action="auth.profile_updated",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip=source_ip,
        metadata={"changes": changes, "sessions_revoked": renamed},
    )
    db.flush()
    return renamed
