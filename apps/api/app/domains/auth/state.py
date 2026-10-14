"""Serialize account security changes and invalidate prior authentication evidence."""

from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.entities import AuthSession, PendingAuthentication, User


def lock_user(db: Session, user_id) -> User | None:
    return db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def invalidate_security(
    db: Session,
    user: User,
    *,
    preserve_session: AuthSession | None = None,
    strength: str | None = None,
) -> None:
    """Caller holds the user lock. Commit together with the security change."""
    user.security_generation += 1
    db.flush()
    now = datetime.now(UTC)
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.execute(
        update(PendingAuthentication)
        .where(
            PendingAuthentication.user_id == user.id, PendingAuthentication.consumed_at.is_(None)
        )
        .values(consumed_at=now)
    )
    if preserve_session:
        preserve_session.revoked_at = None
        preserve_session.security_generation = user.security_generation
        preserve_session.authentication_strength = (
            strength or preserve_session.authentication_strength
        )
