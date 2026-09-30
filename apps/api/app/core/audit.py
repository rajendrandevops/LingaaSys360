from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import AuditLog, User


def record_audit(
    db: Session,
    *,
    action: str,
    actor: User | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    source_ip: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Persist only allow-listed, non-secret metadata supplied by the caller."""
    db.add(
        AuditLog(
            actor_user_id=actor.id if actor else None,
            action=action,
            target_type=target_type,
            target_id=target_id,
            source_ip=source_ip,
            metadata_json=metadata or {},
        )
    )
