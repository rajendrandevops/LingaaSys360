from datetime import UTC, datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.domains.auth.state import invalidate_security, lock_user
from app.models.entities import (
    AuthSession,
    PendingAuthentication,
    RecoveryCode,
    TotpEnrollment,
    User,
)


def reset_user_two_factor(
    db: Session,
    user: User,
    *,
    actor: User | None = None,
    source_ip: str | None = None,
    audit_action: str = "user.two_factor_reset",
    metadata: dict[str, Any] | None = None,
) -> None:
    """Reset 2FA enrollment state while preserving the requirement to re-enroll.

    This does not commit. Callers keep transactional control for API and CLI use.
    It intentionally does not modify password, official email, roles, or SMTP settings.
    """
    user = lock_user(db, user.id)
    if user.is_super_admin:
        user.two_factor_required = True
    now = datetime.now(UTC)
    enrollment = db.query(TotpEnrollment).filter(TotpEnrollment.user_id == user.id).one_or_none()
    if enrollment:
        enrollment.disabled_at = now
        enrollment.pending_secret_ciphertext = None
        enrollment.pending_authentication_id = None
        enrollment.pending_session_id = None
        enrollment.pending_expires_at = None
        enrollment.pending_attempt_count = 0
    db.query(RecoveryCode).filter(RecoveryCode.user_id == user.id).delete()
    if user.two_factor_method == "webauthn":
        from app.domains.auth.webauthn_service import revoke_credentials

        revoke_credentials(db, user, source_ip)
    user.two_factor_method = None
    invalidate_security(db, user)
    db.execute(
        update(PendingAuthentication)
        .where(
            PendingAuthentication.user_id == user.id,
            PendingAuthentication.consumed_at.is_(None),
        )
        .values(consumed_at=now)
    )
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    record_audit(
        db,
        action=audit_action,
        actor=actor,
        target_type="user",
        target_id=str(user.id),
        source_ip=source_ip,
        metadata=metadata or {},
    )
