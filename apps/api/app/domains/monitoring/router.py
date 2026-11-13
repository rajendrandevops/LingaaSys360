import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.domains.auth.department_scope import allowed_departments, require_department_scope
from app.domains.auth.dependencies import get_current_session, require_permissions
from app.domains.auth.service import utc_aware
from app.domains.devices import repository as device_repository
from app.domains.devices.directory import inventory_counts, inventory_filters
from app.domains.monitoring.schemas import EmployeeActivityEnvelope, EmployeeActivityRead
from app.models.entities import (
    Alert,
    Department,
    Employee,
    UsageObservation,
    User,
)

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


@router.get("/employees/{employee_id}/activity", response_model=EmployeeActivityEnvelope)
def employee_activity(
    request: Request,
    employee_id: uuid.UUID,
    date: date,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("employees:view", "activity:view")),
    current=Depends(get_current_session),
    access_id: uuid.UUID | None = Header(default=None, alias="X-Monitoring-Access"),
):
    """Employee-scoped empty contract until authorized agent ingestion exists."""
    employee = device_repository.get_employee_by_id(db, employee_id)
    if employee is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "employee_not_found", "message": "Employee was not found"},
        )
    require_department_scope(db, user, employee.department_id)
    if get_settings().monitoring_foundation_enabled:
        from app.domains.monitoring import foundation
        from app.domains.monitoring.foundation_router import read_actor

        foundation.require_foundation(db)
        actor = read_actor(request, db, current, access_id, "activity")
        statement = foundation.observation_statement(
            db, actor, kinds=["activity"], start=date, end=date, employee_id=employee_id
        )
        rows = list(db.scalars(statement.limit(10001)))
        if len(rows) > 10000:
            foundation.fail("timeline_too_large", "Use the paginated activity endpoint", 422)
        return EmployeeActivityEnvelope(
            data=EmployeeActivityRead(
                employee_id=employee_id,
                date=date,
                intervals=[
                    {
                        "id": str(row.id),
                        "state": row.state,
                        "started_at": utc_aware(row.occurred_at),
                        "ended_at": utc_aware(row.ended_at),
                        "detail": "Operator-imported observation; device collection is not implemented",
                    }
                    for row in rows
                ],
            )
        )
    return EmployeeActivityEnvelope(
        data=EmployeeActivityRead(employee_id=employee_id, date=date, intervals=[])
    )


@router.get("/summary")
def summary(
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("dashboard:view")),
):
    if date_to == date.max or (
        date_from and date_to and (date_to < date_from or (date_to - date_from).days > 366)
    ):
        raise HTTPException(422, "Choose an ordered date range of at most 366 days")
    allowed = allowed_departments(db, user)
    counts = inventory_counts(db, inventory_filters(allowed))
    device_total, online, offline = counts["All Devices"], counts["Online"], counts["Offline"]
    never_connected = counts["Never Connected"]
    employee_scope = [] if allowed is None else [Employee.department_id.in_(allowed)]
    department_scope = [] if allowed is None else [Department.id.in_(allowed)]
    employees = db.scalar(select(func.count()).select_from(Employee).where(*employee_scope)) or 0
    departments = (
        db.scalar(select(func.count()).select_from(Department).where(*department_scope)) or 0
    )
    # Historical events are scoped by their event-time department, never by a
    # device or employee's current department. Null legacy rows are root-only.
    alert_scope = [] if allowed is None else [Alert.department_id.in_(allowed)]
    if date_from:
        alert_scope.append(
            Alert.occurred_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=UTC)
        )
    if date_to:
        alert_scope.append(
            Alert.occurred_at
            < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=UTC)
        )
    open_alerts = (
        db.scalar(select(func.count(Alert.id)).where(Alert.status == "open", *alert_scope)) or 0
    )
    observation_scope = [] if allowed is None else [UsageObservation.department_id.in_(allowed)]
    if date_from:
        observation_scope.append(
            UsageObservation.started_at
            >= datetime.combine(date_from, datetime.min.time(), tzinfo=UTC)
        )
    if date_to:
        observation_scope.append(
            UsageObservation.started_at
            < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=UTC)
        )
    observations = db.scalar(select(func.count(UsageObservation.id)).where(*observation_scope)) or 0
    if get_settings().monitoring_foundation_enabled:
        from app.domains.monitoring import foundation
        from app.domains.monitoring.models import Observation

        foundation.require_foundation(db)
        predicates = [
            Observation.kind.in_(["application", "domain"]),
            Observation.expires_at > datetime.now(UTC),
            *foundation.scope_filters(db, user, Observation),
        ]
        if date_from:
            predicates.append(
                Observation.occurred_at >= datetime.combine(date_from, datetime.min.time(), UTC)
            )
        if date_to:
            predicates.append(
                Observation.occurred_at
                < datetime.combine(date_to + timedelta(days=1), datetime.min.time(), UTC)
            )
        observations = db.scalar(select(func.count(Observation.id)).where(*predicates)) or 0
    return {
        "data": {
            "managed_devices": device_total,
            "online_devices": online,
            "offline_devices": offline,
            "stale_devices": counts["Stale"],
            "assigned_devices": counts["Assigned"],
            "unassigned_devices": counts["Unassigned"],
            "employees": employees,
            "departments": departments,
            "as_of": datetime.now(UTC),
            "date_basis": "UTC; dates filter alert and observation records only",
            "never_connected_devices": never_connected,
            "open_alerts": open_alerts,
            "usage_observations": observations,
            "telemetry_available": observations > 0,
            "agent_collection": "not_implemented",
            "usage_source": "validated_operator_import"
            if get_settings().monitoring_foundation_enabled
            else "legacy_not_verified",
        }
    }


@router.get("/usage")
def usage_contract(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("apps_urls:view")),
    current=Depends(get_current_session),
    access_id: uuid.UUID | None = Header(default=None, alias="X-Monitoring-Access"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    if get_settings().monitoring_foundation_enabled:
        from app.domains.monitoring import foundation
        from app.domains.monitoring.foundation_router import read_actor

        foundation.require_foundation(db)
        actor = read_actor(request, db, current, access_id, "usage")
        start, end = foundation.dates(None, None)
        statement = foundation.observation_statement(
            db, actor, kinds=["application", "domain"], start=start, end=end
        )
        result = foundation.page_data(
            db,
            statement,
            foundation.observation_data,
            page=page,
            page_size=page_size,
            start=start,
            end=end,
        )
        result["data"]["records"] = result["data"].pop("items")
        return result
    return {
        "data": {
            "records": [],
            "total": None,
            "read_status": "disabled",
            "collection_status": "not_implemented",
            "notice": "Monitoring foundation migration and activation are required; use the validated directory after approval",
            "classification_model": {
                "resolution_order": ["department_explicit", "organization_default", "neutral"],
                "optional_context_metadata": True,
                "page_content_collection": False,
            },
        }
    }
