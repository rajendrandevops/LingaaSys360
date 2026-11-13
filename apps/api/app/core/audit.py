from typing import Any

from sqlalchemy.orm import Session

from app.models.entities import AuditLog, User


def redact_metadata(value):
    """Defense in depth for stored and legacy metadata; no secret values in API output."""
    if isinstance(value, dict):
        return {
            str(key): redact_metadata(item)
            for key, item in value.items()
            if key in {"password_expiry_days"}
            or not any(
                term in str(key).lower()
                for term in (
                    "password",
                    "secret",
                    "token",
                    "recovery_code",
                    "otp",
                    "credential",
                    "authorization",
                    "cookie",
                )
            )
        }
    if isinstance(value, list):
        return [redact_metadata(item) for item in value]
    return value


def record_audit(
    db: Session,
    *,
    action: str,
    actor: User | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    source_ip: str | None = None,
    metadata: dict[str, Any] | None = None,
    department_id=None,
) -> None:
    """Persist only allow-listed, non-secret metadata supplied by the caller."""
    safe = redact_metadata(metadata or {})
    safe.pop("_department_scope_id", None)
    if department_id is not None:
        safe["_department_scope_id"] = str(department_id)
    db.add(
        AuditLog(
            actor_user_id=actor.id if actor else None,
            action=action,
            target_type=target_type,
            target_id=target_id,
            source_ip=source_ip,
            metadata_json=safe,
        )
    )
