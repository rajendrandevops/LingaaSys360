import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.domains.auth.department_scope import allowed_departments, require_department_scope
from app.domains.auth.dependencies import require_permissions
from app.domains.devices import repository as device_repository
from app.domains.monitoring.schemas import EmployeeActivityEnvelope, EmployeeActivityRead
from app.models.entities import Alert, Device, DeviceAssignment, UsageObservation, User

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


@router.get("/employees/{employee_id}/activity", response_model=EmployeeActivityEnvelope)
def employee_activity(
    employee_id: uuid.UUID,
    date: date,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("employees:view", "activity:view")),
):
    """Employee-scoped empty contract until authorized agent ingestion exists."""
    employee = device_repository.get_employee_by_id(db, employee_id)
    if employee is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "employee_not_found", "message": "Employee was not found"},
        )
    require_department_scope(db, user, employee.department_id)
    return EmployeeActivityEnvelope(
        data=EmployeeActivityRead(employee_id=employee_id, date=date, intervals=[])
    )


@router.get("/summary")
def summary(
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("dashboard:view")),
):
    allowed = allowed_departments(db, user)
    device_scope = (
        []
        if allowed is None
        else [
            Device.id.in_(
                select(DeviceAssignment.device_id).where(
                    DeviceAssignment.unassigned_at.is_(None),
                    DeviceAssignment.department_id.in_(allowed),
                )
            )
        ]
    )
    device_total = db.scalar(select(func.count(Device.id)).where(*device_scope)) or 0
    now = datetime.now(UTC)
    threshold = get_settings().agent_offline_threshold_seconds
    cutoff = now - timedelta(seconds=threshold)
    older_cutoff = now - timedelta(seconds=2 * threshold)
    future_cutoff = now + timedelta(seconds=threshold)
    online = (
        db.scalar(
            select(func.count(Device.id)).where(
                Device.last_seen_at >= cutoff,
                Device.last_seen_at <= future_cutoff,
                *device_scope,
            )
        )
        or 0
    )
    offline = db.scalar(select(func.count(Device.id)).where(Device.last_seen_at < older_cutoff, *device_scope)) or 0
    never_connected = db.scalar(select(func.count(Device.id)).where(Device.last_seen_at.is_(None), *device_scope)) or 0
    # Historical events are scoped by their event-time department, never by a
    # device or employee's current department. Null legacy rows are root-only.
    alert_scope = [] if allowed is None else [Alert.department_id.in_(allowed)]
    open_alerts = db.scalar(select(func.count(Alert.id)).where(Alert.status == "open", *alert_scope)) or 0
    observation_scope = [] if allowed is None else [UsageObservation.department_id.in_(allowed)]
    observations = db.scalar(select(func.count(UsageObservation.id)).where(*observation_scope)) or 0
    return {
        "data": {
            "managed_devices": device_total,
            "online_devices": online,
            "offline_devices": offline,
            "stale_devices": max(device_total - online - offline - never_connected, 0),
            "never_connected_devices": never_connected,
            "open_alerts": open_alerts,
            "usage_observations": observations,
            "telemetry_available": observations > 0,
            "agent_collection": "not_implemented",
        }
    }


@router.get("/usage")
def usage_contract(
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("apps_urls:view")),
):
    allowed = allowed_departments(db, user)
    statement = select(UsageObservation)
    if allowed is not None:
        statement = statement.where(UsageObservation.department_id.in_(allowed))
    records = db.scalars(
        statement.order_by(UsageObservation.started_at.desc()).limit(100)
    ).all()
    return {
        "data": {
            "records": [],
            "total": len(records),
            "classification_model": {
                "resolution_order": ["department_explicit", "organization_default", "neutral"],
                "optional_context_metadata": True,
                "page_content_collection": False,
            },
        }
    }
