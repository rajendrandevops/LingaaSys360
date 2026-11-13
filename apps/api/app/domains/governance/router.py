"""Governance over existing persisted records; no endpoint monitoring collector."""

import csv
import io
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import record_audit, redact_metadata
from app.core.database import get_db
from app.core.security import roles_are_privileged
from app.domains.admin.router import DEFAULT_ROLES, create_role, validate_role_grant
from app.domains.admin.schemas import RoleWrite
from app.domains.auth.department_scope import allowed_departments
from app.domains.auth.dependencies import request_ip, require_permissions, require_super_admin
from app.domains.auth.freshness import require_recent_mfa_for_mutation
from app.domains.auth.state import invalidate_security, lock_user
from app.domains.devices.directory import inventory_filters, literal_pattern
from app.domains.devices.repository import active_assignment, device_options
from app.domains.devices.service import observed_connection_status
from app.domains.governance.pdf import MAX_ROWS, export_slot, render_pdf
from app.models.entities import (
    Alert,
    AlertEvent,
    AuditLog,
    Device,
    DeviceAssignment,
    Permission,
    Policy,
    Role,
    User,
)

router = APIRouter(
    prefix="/governance",
    tags=["governance"],
    dependencies=[Depends(require_recent_mfa_for_mutation)],
)


class PdfReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["inventory", "assignments", "alerts"] = "inventory"
    q: str = Field(default="", max_length=120)
    date_from: date | None = None
    date_to: date | None = None


@router.post(
    "/reports/pdf",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}
    },
)
def export_pdf(
    payload: PdfReportRequest,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("reports:view", "reports:export")),
):
    # POST is intentional: successful export preparation adds an audit event.
    # The governance router's existing fresh-MFA gate remains in force.
    with export_slot():
        rows, columns, total, basis = report_data(
            db, actor, **payload.model_dump(), export_limit=MAX_ROWS
        )
        generated_at = datetime.now(UTC)
        result = render_pdf(
            kind=payload.kind,
            rows=rows,
            columns=columns,
            filters=payload,
            basis=basis,
            generated_at=generated_at,
        )
        allowed = allowed_departments(db, actor)
        record_audit(
            db,
            action="report.pdf_exported",
            actor=actor,
            target_type="report",
            source_ip=request_ip(request),
            department_id=next(iter(allowed))
            if allowed is not None and len(allowed) == 1
            else None,
            metadata={
                "kind": payload.kind,
                "row_count": total,
                "date_from": str(payload.date_from) if payload.date_from else None,
                "date_to": str(payload.date_to) if payload.date_to else None,
                "search_applied": bool(payload.q.strip()),
                "format": "pdf",
            },
        )
        db.commit()
    return Response(
        result,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="lingaasys360-{payload.kind}.pdf"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


def date_filters(column, start, end):
    if end == date.max or (start and end and (end < start or (end - start).days > 366)):
        raise HTTPException(422, "Choose an ordered UTC date range of at most 366 days")
    return (
        [column >= datetime.combine(start, datetime.min.time(), tzinfo=UTC)] if start else []
    ) + (
        [column < datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=UTC)]
        if end
        else []
    )


def role_data(role):
    return {
        "id": role.id,
        "name": role.name,
        "description": role.description,
        "permission_keys": sorted(item.key for item in role.permissions),
        "user_count": len(role.users),
        "built_in": role.name.casefold() in {name.casefold() for name in DEFAULT_ROLES},
    }


@router.get("/roles")
def roles(
    q: str = Query(default="", max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("roles:view")),
):
    filters = (
        [
            or_(
                Role.name.ilike(literal_pattern(q), escape="\\"),
                Role.description.ilike(literal_pattern(q), escape="\\"),
            )
        ]
        if q.strip()
        else []
    )
    total = db.scalar(select(func.count()).select_from(Role).where(*filters)) or 0
    rows = db.scalars(
        select(Role)
        .where(*filters)
        .order_by(func.lower(Role.name), Role.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).unique()
    return {
        "data": {
            "items": [role_data(item) for item in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    }


@router.post("/roles", status_code=201)
def add_role(
    payload: RoleWrite,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    return create_role(payload, request, db, actor)


def managed_role(db, identity, actor):
    role = db.scalar(select(Role).where(Role.id == identity).with_for_update())
    if not role:
        raise HTTPException(404, "Role not found")
    if role_data(role)["built_in"] or any(user.is_super_admin for user in role.users):
        raise HTTPException(409, "Built-in and Super Admin roles are protected")
    validate_role_grant(actor, role.permissions)
    return role


@router.put("/roles/{identity}")
def edit_role(
    identity: uuid.UUID,
    payload: RoleWrite,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    role = managed_role(db, identity, actor)
    if payload.name.casefold() in {name.casefold() for name in DEFAULT_ROLES} or db.scalar(
        select(Role.id).where(func.lower(Role.name) == payload.name.lower(), Role.id != identity)
    ):
        raise HTTPException(409, "Role name is reserved or already in use")
    permissions = list(
        db.scalars(select(Permission).where(Permission.key.in_(payload.permission_keys)))
    )
    if len(permissions) != len(payload.permission_keys):
        raise HTTPException(422, "Choose existing permissions")
    validate_role_grant(actor, permissions)
    users = list(role.users)
    was_privileged = {item.id: roles_are_privileged(item.roles) for item in users}
    changed = {item.key for item in role.permissions} != set(payload.permission_keys)
    role.name, role.description, role.permissions = payload.name, payload.description, permissions
    if changed:
        for item in sorted(users, key=lambda item: str(item.id)):
            locked = lock_user(db, item.id)
            if roles_are_privileged(locked.roles) and not was_privileged[item.id]:
                locked.password_change_required = True
            invalidate_security(db, locked)
    record_audit(
        db,
        action="role.updated",
        actor=actor,
        target_type="role",
        target_id=str(identity),
        source_ip=request_ip(request),
        metadata={
            "permissions": payload.permission_keys,
            "affected_accounts": len(users) if changed else 0,
        },
    )
    db.commit()
    return {"data": role_data(role)}


@router.delete("/roles/{identity}", status_code=204)
def delete_role(
    identity: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    role = managed_role(db, identity, actor)
    if role.users:
        raise HTTPException(409, "Reassign all associated accounts before deleting this role")
    record_audit(
        db,
        action="role.deleted",
        actor=actor,
        target_type="role",
        target_id=str(identity),
        source_ip=request_ip(request),
    )
    db.delete(role)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Role is still referenced; no deletion was performed") from None


@router.get("/audit")
def audit(
    q: str = Query(default="", max_length=120),
    actor_name: str = Query(default="", max_length=80),
    action: str = Query(default="", max_length=120),
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("audit_logs:view")),
):
    allowed = allowed_departments(db, actor)
    filters = date_filters(AuditLog.occurred_at, date_from, date_to)
    if allowed is not None:
        filters.append(
            AuditLog.metadata_json["_department_scope_id"]
            .as_string()
            .in_([str(item) for item in allowed])
        )
    if action:
        filters.append(AuditLog.action == action)
    if actor_name:
        filters.append(
            AuditLog.actor_user_id.in_(
                select(User.id).where(User.username.ilike(literal_pattern(actor_name), escape="\\"))
            )
        )
    if q.strip():
        filters.append(
            or_(
                *(
                    column.ilike(literal_pattern(q), escape="\\")
                    for column in (AuditLog.action, AuditLog.target_id, AuditLog.target_type)
                )
            )
        )
    total = db.scalar(select(func.count()).select_from(AuditLog).where(*filters)) or 0
    rows = db.execute(
        select(AuditLog, User.username)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(*filters)
        .order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return {
        "data": {
            "items": [
                {
                    "id": item.id,
                    "action": item.action,
                    "actor_username": name,
                    "actor_user_id": item.actor_user_id,
                    "target_type": item.target_type,
                    "target_id": item.target_id,
                    "occurred_at": item.occurred_at,
                    "source_ip": item.source_ip if actor.is_super_admin else None,
                    "metadata": redact_metadata(item.metadata_json),
                }
                for item, name in rows
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
            "scope_notice": "Legacy and global security events remain Super Admin only. Scoped events use immutable event-time department metadata.",
        }
    }


def alert_filters(db, actor, q="", status="all", severity="all", start=None, end=None):
    allowed = allowed_departments(db, actor)
    filters = date_filters(Alert.occurred_at, start, end)
    if allowed is not None:
        filters.append(Alert.department_id.in_(allowed))
    if q.strip():
        filters.append(
            or_(
                Alert.rule_name.ilike(literal_pattern(q), escape="\\"),
                Alert.event_summary.ilike(literal_pattern(q), escape="\\"),
            )
        )
    if status != "all":
        filters.append(Alert.status == status)
    if severity != "all":
        filters.append(Alert.severity == severity)
    return filters


def alert_data(item):
    return {
        "id": item.id,
        "rule_name": item.rule_name,
        "event_summary": item.event_summary,
        "severity": item.severity,
        "status": item.status,
        "department_id": item.department_id,
        "device_id": item.device_id,
        "occurred_at": item.occurred_at,
    }


@router.get("/alerts")
def alerts(
    q: str = Query(default="", max_length=120),
    status_filter: Literal["all", "open", "acknowledged", "resolved"] = Query(
        default="all", alias="status"
    ),
    severity: Literal["all", "info", "warning", "critical"] = "all",
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("alerts:view")),
):
    filters = alert_filters(db, actor, q, status_filter, severity, date_from, date_to)
    total = db.scalar(select(func.count()).select_from(Alert).where(*filters)) or 0
    rows = db.scalars(
        select(Alert)
        .where(*filters)
        .order_by(Alert.occurred_at.desc(), Alert.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return {
        "data": {
            "items": [alert_data(item) for item in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    }


class AlertTransition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["acknowledged", "resolved"]


@router.patch("/alerts/{identity}")
def transition_alert(
    identity: uuid.UUID,
    payload: AlertTransition,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("alerts:view", "alerts:edit")),
):
    item = db.scalar(
        select(Alert).where(Alert.id == identity, *alert_filters(db, actor)).with_for_update()
    )
    if not item:
        raise HTTPException(404, "Alert not found")
    if item.status == payload.status:
        return {"data": alert_data(item)}
    if item.status not in {"open", "acknowledged"}:
        raise HTTPException(409, "Resolved alerts cannot be reopened or acknowledged")
    previous = item.status
    item.status = payload.status
    db.add(
        AlertEvent(
            alert_id=item.id,
            actor_user_id=actor.id,
            event_type=payload.status,
            safe_metadata={"previous_status": previous},
        )
    )
    record_audit(
        db,
        action=f"alert.{payload.status}",
        actor=actor,
        target_type="alert",
        target_id=str(item.id),
        department_id=item.department_id,
        source_ip=request_ip(request),
        metadata={"previous_status": previous},
    )
    db.commit()
    return {"data": alert_data(item)}


@router.get("/alerts/{identity}/history")
def alert_history(
    identity: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("alerts:view")),
):
    if not db.scalar(select(Alert.id).where(Alert.id == identity, *alert_filters(db, actor))):
        raise HTTPException(404, "Alert not found")
    return {
        "data": [
            {
                "event_type": item.event_type,
                "occurred_at": item.occurred_at,
                "actor_user_id": item.actor_user_id,
            }
            for item in db.scalars(
                select(AlertEvent)
                .where(AlertEvent.alert_id == identity)
                .order_by(AlertEvent.occurred_at, AlertEvent.id)
            )
        ]
    }


@router.post("/alerts/evaluate")
def evaluate_alerts(
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("alerts:edit")),
):
    if not actor.is_super_admin:
        raise HTTPException(403, "Organization-wide evaluation requires Super Admin")
    created = 0
    for policy in db.scalars(
        select(Policy)
        .where(
            Policy.policy_type == "device_status",
            Policy.is_active.is_(True),
            Policy.alert_enabled.is_(True),
        )
        .order_by(Policy.id)
        .with_for_update()
    ).unique():
        scope = policy.scopes[0] if policy.scopes else None
        filters = inventory_filters(None, department_id=scope.department_id if scope else None)
        for device in db.scalars(
            select(Device).options(*device_options()).where(*filters)
        ).unique():
            if observed_connection_status(device) == "online" or db.scalar(
                select(Alert.id).where(
                    Alert.policy_id == policy.id,
                    Alert.device_id == device.id,
                    Alert.status.in_(["open", "acknowledged"]),
                )
            ):
                continue
            assigned = active_assignment(device)
            item = Alert(
                policy_id=policy.id,
                device_id=device.id,
                employee_id=assigned.employee_id if assigned else None,
                department_id=assigned.department_id if assigned else None,
                severity="warning",
                status="open",
                rule_name=policy.name,
                event_summary=f"Server heartbeat status: {observed_connection_status(device)}. Evaluation is a point-in-time server check.",
                occurred_at=datetime.now(UTC),
            )
            db.add(item)
            db.flush()
            db.add(
                AlertEvent(
                    alert_id=item.id,
                    actor_user_id=actor.id,
                    event_type="evaluated",
                    safe_metadata={"source": "server_heartbeat"},
                )
            )
            record_audit(
                db,
                action="alert.evaluated",
                actor=actor,
                target_type="alert",
                target_id=str(item.id),
                department_id=item.department_id,
                source_ip=request_ip(request),
            )
            created += 1
    db.commit()
    return {
        "data": {
            "created": created,
            "source": "active device_status policies and server heartbeat records only",
            "monitoring_collection": "unavailable",
        }
    }


def report_data(db, actor, *, kind, q, date_from, date_to, page=1, page_size=20, export_limit=None):
    allowed = allowed_departments(db, actor)
    if kind == "inventory":
        statement = (
            select(Device)
            .options(*device_options())
            .where(
                *inventory_filters(allowed, q=q),
                *date_filters(Device.first_seen_at, date_from, date_to),
            )
            .order_by(Device.first_seen_at.desc(), Device.id)
        )
        columns = [
            "id",
            "hostname",
            "device_uid",
            "agent_version",
            "connection_status",
            "last_seen_at",
            "employee_id",
            "department_id",
        ]

        def row(item):
            assignment = active_assignment(item)
            return {
                "id": item.id,
                "hostname": item.hostname,
                "device_uid": item.device_uid,
                "agent_version": item.agent_version,
                "connection_status": observed_connection_status(item),
                "last_seen_at": item.last_seen_at,
                "employee_id": assignment.employee_id if assignment else None,
                "department_id": assignment.department_id if assignment else None,
            }

        basis = "UTC first enrollment date; current assignment/connectivity snapshot"
    elif kind == "assignments":
        filters = date_filters(DeviceAssignment.assigned_at, date_from, date_to)
        if allowed is not None:
            filters.append(DeviceAssignment.department_id.in_(allowed))
        if q.strip():
            filters.append(
                DeviceAssignment.device_id.in_(
                    select(Device.id).where(Device.hostname.ilike(literal_pattern(q), escape="\\"))
                )
            )
        statement = (
            select(DeviceAssignment)
            .where(*filters)
            .order_by(DeviceAssignment.assigned_at.desc(), DeviceAssignment.id)
        )
        columns = [
            "id",
            "device_id",
            "employee_id",
            "department_id",
            "assigned_at",
            "unassigned_at",
        ]

        def row(item):
            return {column: getattr(item, column) for column in columns}

        basis = "UTC assignment start date; immutable assignment department"
    else:
        statement = (
            select(Alert)
            .where(*alert_filters(db, actor, q, start=date_from, end=date_to))
            .order_by(Alert.occurred_at.desc(), Alert.id)
        )
        columns = [
            "id",
            "rule_name",
            "event_summary",
            "severity",
            "status",
            "device_id",
            "department_id",
            "occurred_at",
        ]

        def row(item):
            return {column: getattr(item, column) for column in columns}

        basis = "UTC alert event date and event-time department"
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    if export_limit is not None and total > export_limit:
        raise HTTPException(422, f"Narrow filters to at most {export_limit} rows before exporting")
    rows = [
        row(item)
        for item in db.scalars(
            statement.offset(0 if export_limit is not None else (page - 1) * page_size).limit(
                export_limit + 1 if export_limit is not None else page_size
            )
        ).unique()
    ]
    if export_limit is not None and len(rows) > export_limit:
        raise HTTPException(422, f"Narrow filters to at most {export_limit} rows before exporting")
    return rows, columns, total, basis


@router.get("/reports")
def reports(
    kind: Literal["inventory", "assignments", "alerts"] = "inventory",
    q: str = Query(default="", max_length=120),
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    format: Literal["json", "csv", "csv_data"] = "json",
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("reports:view")),
):
    if format != "json":
        require_permissions("reports:export")(actor)
    rows, columns, total, basis = report_data(
        db,
        actor,
        kind=kind,
        q=q,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
        export_limit=10000 if format != "json" else None,
    )
    if format != "json":

        def cell(value):
            text = "" if value is None else str(value)
            return (
                "'" + text
                if text.lstrip().startswith(("=", "+", "-", "@"))
                or text.startswith(("\t", "\r", "\n"))
                else text
            )

        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(columns)
        writer.writerows([cell(item[column]) for column in columns] for item in rows)
        if format == "csv_data":
            return {"data": {"csv": output.getvalue(), "filename": f"lingaasys360-{kind}.csv"}}
        return Response(
            output.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="lingaasys360-{kind}.csv"',
                "Cache-Control": "no-store",
            },
        )
    return {
        "data": {
            "items": rows,
            "columns": columns,
            "total": total,
            "page": page,
            "page_size": page_size,
            "date_basis": basis,
            "export_formats": ["csv", "pdf"],
            "notice": "Persisted administration records only. Activity, screenshots, attendance and productivity telemetry reports are unavailable.",
        }
    }
