"""Monitoring control plane and validated operator data, never device collection."""

import io
import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer

from app.core.config import get_settings
from app.core.database import get_db
from app.domains.auth.department_scope import require_department_scope
from app.domains.auth.dependencies import (
    get_current_session,
    get_current_user,
    require_permissions,
    require_super_admin,
)
from app.domains.auth.freshness import (
    check_recent_authentication,
    require_recent_account_security,
    require_recent_mfa,
)
from app.domains.auth.service import (
    absolute_session_deadline,
    session_satisfies_policy,
    session_timeout_minutes,
    user_permissions,
    utc_aware,
)
from app.domains.devices.directory import literal_pattern
from app.domains.monitoring import foundation as service
from app.domains.monitoring.foundation_schemas import (
    AccessRead,
    AccessWrite,
    AnalyticsRead,
    AttendanceCorrection,
    AttendanceRead,
    AttendanceRevisionRead,
    AttendanceWrite,
    CapabilitiesRead,
    ConsentWrite,
    Envelope,
    ErrorEnvelope,
    ImportRead,
    LiveRead,
    LiveRequest,
    ObservationBatch,
    ObservationRead,
    Page,
    RetentionRead,
    ScreenshotRead,
    ScreenshotWrite,
)
from app.domains.monitoring.models import (
    AttendanceEntry,
    AttendanceRevision,
    LiveViewSession,
    Observation,
    PrivateScreenshot,
    ReadAuthorization,
)
from app.models.entities import AttendanceRecord, AuthSession, Device, DeviceAssignment, Employee

router = APIRouter(
    tags=["monitoring foundation"],
    dependencies=[
        Depends(service.require_foundation),
        Depends(service.single_organization_context),
    ],
    responses={code: {"model": ErrorEnvelope} for code in (401, 403, 404, 409, 413, 422, 429, 503)},
)
capability_router = APIRouter(tags=["monitoring foundation"])


@capability_router.get("/monitoring/capabilities", response_model=Envelope[CapabilitiesRead])
def capabilities(db: Session = Depends(get_db), actor=Depends(get_current_user)):
    enabled = get_settings().monitoring_foundation_enabled
    if enabled:
        service.require_foundation(db)
    modules = {}
    for module, permission in service.PERMISSIONS.items():
        if not actor.is_super_admin and (
            module == "usb" or f"{permission}:view" not in user_permissions(actor)
        ):
            continue
        modules[module] = {
            "read_status": "available" if enabled else "disabled",
            "collection_status": "not_implemented",
            "retention_status": "business_policy_pending"
            if module == "attendance"
            else "read_expiry_enforced_purge_manual"
            if enabled
            else "not_enforced",
            "reason": "no_agent_collection",
            "requires_access_authorization": True,
            "data_status": None,
        }
        if enabled:
            model = (
                AttendanceEntry
                if module == "attendance"
                else PrivateScreenshot
                if module == "screenshots"
                else Observation
            )
            filters = service.scope_filters(db, actor, model)
            if model is Observation:
                kinds = (
                    ["application", "domain"] if module in {"usage", "productivity"} else [module]
                )
                filters += [Observation.kind.in_(kinds), Observation.expires_at > datetime.now(UTC)]
            if model is PrivateScreenshot:
                filters += [
                    PrivateScreenshot.deleted_at.is_(None),
                    PrivateScreenshot.expires_at > datetime.now(UTC),
                ]
            exists = db.scalar(select(func.count()).select_from(model).where(*filters)) or 0
            modules[module]["data_status"] = "available" if exists else "none"
    return {
        "data": {
            "modules": modules,
            "live_view": {
                "control_status": "available" if enabled else "disabled",
                "endpoint_consent": "not_implemented",
                "streaming": "not_implemented",
                "can_request": enabled and actor.is_super_admin,
            },
            "schema_revision_required": service.REVISION,
        }
    }


@router.post("/monitoring/access-grants", status_code=201, response_model=Envelope[AccessRead])
def access_grant(
    payload: AccessWrite, db: Session = Depends(get_db), current=Depends(get_current_session)
):
    actor, session = current
    service.permit(actor, payload.module, payload.action)
    if payload.module in {"screenshots", "usb"} or payload.action == "export":
        check_recent_authentication(actor, session, require_mfa=True)
    if payload.object_id:
        if not db.scalar(
            select(PrivateScreenshot.id).where(
                PrivateScreenshot.id == payload.object_id,
                PrivateScreenshot.deleted_at.is_(None),
                PrivateScreenshot.expires_at > datetime.now(UTC),
                *service.scope_filters(db, actor, PrivateScreenshot),
            )
        ):
            service.fail("not_found", "Record was not found", 404)
    item = ReadAuthorization(
        user_id=actor.id,
        session_id=session.id,
        module=payload.module,
        action=payload.action,
        object_id=payload.object_id,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    if payload.module in {"screenshots", "usb"} or payload.action == "export":
        item.expires_at = min(item.expires_at, utc_aware(session.created_at) + timedelta(minutes=5))
    db.add(item)
    db.flush()
    service.audit_event(
        db,
        actor,
        "monitoring.access_authorized",
        item.id,
        metadata={
            "module": payload.module,
            "operation": payload.action,
            "object_id": str(payload.object_id) if payload.object_id else None,
        },
    )
    service.commit(db)
    return {
        "data": {
            "id": item.id,
            "expires_at": item.expires_at,
            "module": item.module,
            "action": item.action,
            "object_id": item.object_id,
            "notice": "Authorization is bound to this authenticated session; it does not replace authentication or department checks",
        }
    }


def attendance_data(row):
    result = {
        key: getattr(row, key)
        for key in (
            "id",
            "employee_id",
            "department_id",
            "work_date",
            "time_zone",
            "clock_in_at",
            "clock_out_at",
            "status",
            "source",
            "revision",
            "updated_at",
        )
    }
    for key in ("clock_in_at", "clock_out_at", "updated_at"):
        result[key] = utc_aware(result[key]) if result[key] else None
    return result


def attendance_query(db, actor, start, end, employee_id, department_id, status, q):
    query = select(AttendanceEntry).where(
        *service.scope_filters(db, actor, AttendanceEntry),
        AttendanceEntry.work_date >= start,
        AttendanceEntry.work_date <= end,
    )
    for column, value in (
        (AttendanceEntry.employee_id, employee_id),
        (AttendanceEntry.department_id, department_id),
        (AttendanceEntry.status, status),
    ):
        if value is not None:
            query = query.where(column == value)
    if q.strip():
        query = query.where(
            AttendanceEntry.employee_id.in_(
                select(Employee.id).where(
                    Employee.employee_code.ilike(literal_pattern(q), escape="\\")
                )
            )
        )
    return query.order_by(AttendanceEntry.work_date.desc(), AttendanceEntry.id)


@router.get("/attendance/records", response_model=Envelope[Page[AttendanceRead]])
@router.get(
    "/attendance/export",
    response_class=Response,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
)
def attendance_records(
    request: Request,
    date_from: date | None = None,
    date_to: date | None = None,
    employee_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    status: str | None = Query(default=None, pattern="^(present|absent|leave|incomplete)$"),
    q: str = Query(default="", max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current=Depends(get_current_session),
    access_id: uuid.UUID | None = Header(default=None, alias="X-Monitoring-Access"),
):
    export = request.url.path.endswith("/export")
    actor = read_actor(
        request, db, current, access_id, "attendance", "export" if export else "read"
    )
    start, end = service.dates(date_from, date_to, maximum=366)
    result = service.page_data(
        db,
        attendance_query(db, actor, start, end, employee_id, department_id, status, q),
        attendance_data,
        page=page,
        page_size=page_size,
        start=start,
        end=end,
        limit=10000 if export else None,
    )
    result["data"]["time_zone"] = "per_record_work_date_timezone"
    if export:
        return service.csv_response(
            result,
            [
                "id",
                "employee_id",
                "department_id",
                "work_date",
                "time_zone",
                "clock_in_at",
                "clock_out_at",
                "status",
                "source",
                "revision",
            ],
        )
    return result


def read_actor(request, db, current, access_id, module, action="read"):
    return service.protected_read(module, action)(request, access_id, current, db, None)


def attendance_save(db, actor, row, reason):
    row.updated_at = datetime.now(UTC)
    db.flush()
    from fastapi.encoders import jsonable_encoder

    db.add(
        AttendanceRevision(
            entry_id=row.id,
            revision=row.revision,
            actor_user_id=actor.id,
            reason=reason,
            snapshot=jsonable_encoder(attendance_data(row)),
        )
    )
    service.audit_event(
        db,
        actor,
        "attendance.created" if row.revision == 1 else "attendance.corrected",
        row.id,
        department_id=row.department_id,
        metadata={"revision": row.revision},
    )
    service.commit(db)
    return {"data": attendance_data(row)}


@router.post("/attendance/records", status_code=201, response_model=Envelope[AttendanceRead])
def attendance_create(
    payload: AttendanceWrite,
    db: Session = Depends(get_db),
    actor=Depends(require_recent_account_security),
):
    require_permissions("attendance:view", "attendance:edit")(actor)
    employee = db.scalar(
        select(Employee).where(Employee.id == payload.employee_id).with_for_update()
    )
    if not employee:
        service.fail("not_found", "Employee was not found", 404)
    require_department_scope(db, actor, employee.department_id)
    if employee.status != "active":
        service.fail("employee_inactive", "Choose an active employee")
    if db.scalar(
        select(AttendanceRecord.id).where(
            AttendanceRecord.employee_id == employee.id,
            AttendanceRecord.work_date == payload.work_date,
        )
    ):
        service.fail(
            "legacy_record_exists",
            "A legacy attendance record requires reviewed provenance before correction",
        )
    row = AttendanceEntry(
        **payload.model_dump(exclude={"correction_reason"}),
        department_id=employee.department_id,
        created_by_user_id=actor.id,
        revision=1,
    )
    # Duplicate dates are caught before flush as well as by the unique constraint.
    if db.scalar(
        select(AttendanceEntry.id).where(
            AttendanceEntry.employee_id == employee.id,
            AttendanceEntry.work_date == payload.work_date,
        )
    ):
        service.fail(
            "attendance_duplicate", "An attendance record already exists for this work date"
        )
    db.add(row)
    return attendance_save(db, actor, row, payload.correction_reason)


@router.patch("/attendance/records/{identity}", response_model=Envelope[AttendanceRead])
def attendance_correct(
    identity: uuid.UUID,
    payload: AttendanceCorrection,
    db: Session = Depends(get_db),
    actor=Depends(require_recent_account_security),
):
    require_permissions("attendance:view", "attendance:edit")(actor)
    row = db.scalar(
        select(AttendanceEntry)
        .where(AttendanceEntry.id == identity, *service.scope_filters(db, actor, AttendanceEntry))
        .with_for_update()
    )
    if not row:
        service.fail("not_found", "Record was not found", 404)
    if (row.employee_id, row.work_date, row.time_zone) != (
        payload.employee_id,
        payload.work_date,
        payload.time_zone,
    ):
        service.fail(
            "identity_immutable", "Employee, work date and timezone cannot be changed by correction"
        )
    if row.revision != payload.expected_revision:
        service.fail("revision_conflict", "Refresh the record before correcting it")
    row.clock_in_at, row.clock_out_at, row.status = (
        payload.clock_in_at,
        payload.clock_out_at,
        payload.status,
    )
    row.revision += 1
    return attendance_save(db, actor, row, payload.correction_reason)


@router.get(
    "/attendance/records/{identity}/history", response_model=Envelope[Page[AttendanceRevisionRead]]
)
def attendance_history(
    identity: uuid.UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor=Depends(service.protected_read("attendance")),
):
    entry = db.scalar(
        select(AttendanceEntry).where(
            AttendanceEntry.id == identity, *service.scope_filters(db, actor, AttendanceEntry)
        )
    )
    if not entry:
        service.fail("not_found", "Record was not found", 404)
    return service.page_data(
        db,
        select(AttendanceRevision)
        .where(AttendanceRevision.entry_id == identity)
        .order_by(AttendanceRevision.revision),
        lambda row: {
            "revision": row.revision,
            "reason": row.reason,
            "snapshot": row.snapshot,
            "created_at": utc_aware(row.created_at),
        },
        page=page,
        page_size=page_size,
        start=entry.work_date,
        end=entry.work_date,
    )


@router.post(
    "/monitoring/observations",
    status_code=201,
    dependencies=[Depends(service.require_import)],
    response_model=Envelope[ImportRead],
)
def observations_import(
    payload: ObservationBatch, db: Session = Depends(get_db), actor=Depends(require_recent_mfa)
):
    require_super_admin(actor)
    rows = []
    created = 0
    for event in payload.observations:
        row, is_new = service.import_observation(db, event)
        created += int(is_new)
        rows.append(row.id)
        if is_new:
            service.audit_event(
                db,
                actor,
                "monitoring.observation_imported",
                row.id,
                department_id=row.department_id,
                metadata={"kind": row.kind},
            )
    service.commit(db)
    return {
        "data": {
            "ids": rows,
            "created": created,
            "duplicate_count": len(rows) - created,
            "source": "operator_import",
            "collection_status": "not_implemented",
        }
    }


@router.get("/monitoring/activity", response_model=Envelope[Page[ObservationRead]])
@router.get(
    "/monitoring/activity/export",
    response_class=Response,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
)
@router.get("/monitoring/usage/directory", response_model=Envelope[Page[ObservationRead]])
@router.get(
    "/monitoring/usage/export",
    response_class=Response,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
)
@router.get("/monitoring/usb-events", response_model=Envelope[Page[ObservationRead]])
@router.get(
    "/monitoring/usb-events/export",
    response_class=Response,
    responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}},
)
def observations(
    request: Request,
    date_from: date | None = None,
    date_to: date | None = None,
    employee_id: uuid.UUID | None = None,
    device_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    kind: str = Query(default="all", pattern="^(all|application|domain)$"),
    state: str | None = Query(
        default=None, pattern="^(ACTIVE|IDLE|LOCKED|BREAK|OFFLINE|UNKNOWN|attached|detached)$"
    ),
    classification: str | None = Query(default=None, pattern="^(productive|neutral|unproductive)$"),
    q: str = Query(default="", max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current=Depends(get_current_session),
    access_id: uuid.UUID | None = Header(default=None, alias="X-Monitoring-Access"),
):
    module = (
        "usb"
        if "/usb-events" in request.url.path
        else "usage"
        if "/usage" in request.url.path
        else "activity"
    )
    export = request.url.path.endswith("/export")
    actor = read_actor(request, db, current, access_id, module, "export" if export else "read")
    start, end = service.dates(date_from, date_to)
    kinds = (
        ["application", "domain"]
        if module == "usage" and kind == "all"
        else [kind]
        if module == "usage"
        else [module]
    )
    statement = service.observation_statement(
        db,
        actor,
        kinds=kinds,
        start=start,
        end=end,
        employee_id=employee_id,
        device_id=device_id,
        department_id=department_id,
        q=q,
        state=state,
        classification=classification,
    )
    result = service.page_data(
        db,
        statement,
        service.observation_data,
        page=page,
        page_size=page_size,
        start=start,
        end=end,
        limit=10000 if export else None,
    )
    if export:
        return service.csv_response(
            result,
            [
                "id",
                "kind",
                "device_id",
                "employee_id",
                "department_id",
                "occurred_at",
                "ended_at",
                "duration_seconds",
                "state",
                "identity",
                "classification",
                "rule_source",
                "serial_display",
                "source",
            ],
        )
    return result


def union_metrics(rows, start, end, *, activity=False):
    lower = datetime.combine(start, datetime.min.time(), UTC)
    upper = datetime.combine(end + timedelta(days=1), datetime.min.time(), UTC)
    edges = []
    for index, row in enumerate(rows):
        value = row.state if activity else row.classification
        begin = max(lower, utc_aware(row.occurred_at))
        finish = min(upper, utc_aware(row.ended_at))
        if begin < finish:
            edges.extend([(begin, 1, index, value), (finish, -1, index, value)])
    edges.sort()
    active = {}
    previous = None
    totals = dict.fromkeys(
        ("ACTIVE", "IDLE", "LOCKED", "BREAK", "OFFLINE", "UNKNOWN")
        if activity
        else ("productive", "neutral", "unproductive"),
        0,
    )
    overlap = 0
    for point, operation, index, classification in edges:
        if previous is not None and active:
            seconds = (point - previous).total_seconds()
            classes = set(active.values())
            key = next(iter(classes)) if len(classes) == 1 else "UNKNOWN" if activity else "neutral"
            totals[key] += seconds
            if len(active) > 1:
                overlap += seconds
        if operation == 1:
            active[index] = classification
        else:
            active.pop(index, None)
        previous = point
    return {
        "observed_seconds": sum(totals.values()),
        "classification_seconds": totals,
        "overlap_seconds": overlap,
        "coverage_percent": None,
        "employee_productivity_score": None,
        "classification_basis": "recorded_operator_observations",
        "limitations": [
            "Not verified device collection or attendance",
            "Overlaps counted once; conflicting classification is neutral",
            "Work-time denominator and completeness are unknown",
        ],
    }


@router.get("/monitoring/activity/daily")
def daily_activity(
    date_from: date | None = None,
    date_to: date | None = None,
    employee_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    actor=Depends(service.protected_read("activity")),
):
    start, end = service.dates(date_from, date_to)
    statement = service.observation_statement(
        db,
        actor,
        kinds=["activity"],
        start=start,
        end=end,
        employee_id=employee_id,
        department_id=department_id,
    )
    rows = list(db.scalars(statement.limit(10001)))
    if len(rows) > 10000:
        service.fail("range_too_large", "Narrow activity report filters", 422)
    groups = {}
    for row in rows:
        day = max(start, utc_aware(row.occurred_at).date())
        last = min(end, (utc_aware(row.ended_at) - timedelta(microseconds=1)).date())
        while day <= last:
            groups.setdefault((row.employee_id, day), []).append(row)
            day += timedelta(days=1)
    items = []
    for (person, day), records in sorted(groups.items()):
        result = union_metrics(records, day, day, activity=True)
        states = result["classification_seconds"]
        items.append(
            {
                "employee_id": str(person),
                "date": day.isoformat(),
                "state_seconds": states,
                "covered_seconds": sum(states.values()),
                "observed_seconds": sum(states[k] for k in ("ACTIVE", "IDLE", "BREAK")),
                "overlap_seconds": result["overlap_seconds"],
            }
        )
    return {
        "data": {
            "items": items,
            "time_zone": "UTC",
            "collection_status": "not_implemented",
            "employee_productivity_score": None,
            "limitations": [
                "Intervals are unioned per employee/day; conflicting states are UNKNOWN",
                "Locked/offline/unobserved time is not active work; no attendance inferred",
            ],
        }
    }


@router.get("/monitoring/usage/summary", response_model=Envelope[AnalyticsRead])
@router.get("/productivity/analytics", response_model=Envelope[AnalyticsRead])
def analytics(
    request: Request,
    date_from: date | None = None,
    date_to: date | None = None,
    department_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
    q: str = Query(default="", max_length=120),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current=Depends(get_current_session),
    access_id: uuid.UUID | None = Header(default=None, alias="X-Monitoring-Access"),
):
    module = "productivity" if request.url.path.startswith("/api/v1/productivity") else "usage"
    actor = read_actor(request, db, current, access_id, module)
    start, end = service.dates(date_from, date_to)
    statement = service.observation_statement(
        db,
        actor,
        kinds=["application", "domain"],
        start=start,
        end=end,
        employee_id=employee_id,
        department_id=department_id,
        q=q,
    )
    rows = list(db.scalars(statement.limit(10001)))
    if len(rows) > 10000:
        service.fail("range_too_large", "Narrow filters to at most 10000 observations", 422)
    # Aggregate per employee before summing; simultaneous different employees
    # must not collapse into the same wall-clock coverage interval.
    people = {}
    groups = {}
    for row in rows:
        people.setdefault(row.employee_id, []).append(row)
        groups.setdefault((row.kind, row.identity), {}).setdefault(row.employee_id, []).append(row)
    overall = {key: 0 for key in ("productive", "neutral", "unproductive")}
    observed = overlap = 0
    for values in people.values():
        summary = union_metrics(values, start, end)
        observed += summary["observed_seconds"]
        overlap += summary["overlap_seconds"]
        for key, value in summary["classification_seconds"].items():
            overall[key] += value
    items = [
        {
            "kind": key[0],
            "identity": key[1],
            "observed_seconds": sum(
                union_metrics(values, start, end)["observed_seconds"]
                for values in people_rows.values()
            ),
        }
        for key, people_rows in sorted(groups.items())
    ]
    result = {
        "data": {
            "items": items[(page - 1) * page_size : page * page_size],
            "total": len(items),
            "page": page,
            "page_size": page_size,
            "applied_range": {"date_from": start, "date_to": end},
            "collection_status": "not_implemented",
            "data_status": "available" if rows else "none",
            "observed_seconds": observed,
            "matched_observations": len(rows),
            "as_of": datetime.now(UTC),
            "time_zone": "UTC",
            "classification_seconds": overall,
            "overlap_seconds": overlap,
            "coverage_percent": None,
            "employee_productivity_score": None,
            "classification_basis": "recorded_operator_observations",
            "limitations": [
                "No employee scores or work-time denominator",
                "Overlapping observations are counted once per employee; conflicting classifications become neutral",
                "No agent collection; legacy usage is not silently merged",
            ],
        }
    }
    return result


@router.post(
    "/monitoring/screenshots",
    status_code=201,
    dependencies=[Depends(service.require_import)],
    response_model=Envelope[ScreenshotRead],
)
def screenshot_import(
    payload: ScreenshotWrite, db: Session = Depends(get_db), actor=Depends(require_recent_mfa)
):
    require_super_admin(actor)
    row, created = service.store_screenshot(db, payload)
    if created:
        service.audit_event(
            db, actor, "screenshot.imported", row.id, department_id=row.department_id
        )
        service.commit(db)
    return {"data": service.screenshot_data(row)}


@router.get("/monitoring/screenshots", response_model=Envelope[Page[ScreenshotRead]])
def screenshots(
    date_from: date | None = None,
    date_to: date | None = None,
    employee_id: uuid.UUID | None = None,
    device_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor=Depends(service.protected_read("screenshots")),
):
    start, end = service.dates(date_from, date_to)
    statement = (
        select(PrivateScreenshot)
        .options(defer(PrivateScreenshot.content_ciphertext))
        .where(
            PrivateScreenshot.deleted_at.is_(None),
            PrivateScreenshot.expires_at > datetime.now(UTC),
            *service.scope_filters(db, actor, PrivateScreenshot),
            *service.time_filters(PrivateScreenshot.captured_at, start, end),
        )
    )
    for column, value in (
        (PrivateScreenshot.employee_id, employee_id),
        (PrivateScreenshot.device_id, device_id),
        (PrivateScreenshot.department_id, department_id),
    ):
        if value is not None:
            statement = statement.where(column == value)
    return service.page_data(
        db,
        statement.order_by(PrivateScreenshot.captured_at.desc(), PrivateScreenshot.id),
        service.screenshot_data,
        page=page,
        page_size=page_size,
        start=start,
        end=end,
    )


@router.get("/monitoring/screenshots/{identity}/content")
def screenshot_content(
    identity: uuid.UUID,
    variant: str = Query(default="original", pattern="^(original|thumbnail)$"),
    db: Session = Depends(get_db),
    actor=Depends(service.protected_read("screenshots", "content")),
):
    row = db.scalar(
        select(PrivateScreenshot).where(
            PrivateScreenshot.id == identity,
            PrivateScreenshot.deleted_at.is_(None),
            PrivateScreenshot.expires_at > datetime.now(UTC),
            *service.scope_filters(db, actor, PrivateScreenshot),
        )
    )
    if not row or not row.content_ciphertext:
        service.fail("not_found", "Media was not found", 404)
    raw = service.decrypt_image(row.content_ciphertext)
    if variant == "thumbnail":
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as image:
            image.thumbnail((320, 240))
            target = io.BytesIO()
            image.save(target, format="PNG")
            raw = target.getvalue()
    return Response(
        raw,
        media_type="image/png",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
        },
    )


@router.delete("/monitoring/screenshots/{identity}", status_code=204)
def screenshot_delete(
    identity: uuid.UUID, db: Session = Depends(get_db), actor=Depends(require_recent_mfa)
):
    require_permissions("screenshots:view", "screenshots:delete")(actor)
    row = db.scalar(
        select(PrivateScreenshot)
        .where(
            PrivateScreenshot.id == identity, *service.scope_filters(db, actor, PrivateScreenshot)
        )
        .with_for_update()
    )
    if not row:
        service.fail("not_found", "Record was not found", 404)
    if not row.deleted_at:
        row.deleted_at = datetime.now(UTC)
        row.content_ciphertext = None
        service.audit_event(
            db, actor, "screenshot.deleted", row.id, department_id=row.department_id
        )
        service.commit(db)


def live_data(db, row):
    state = row.state
    reason = row.end_reason
    auth = db.get(AuthSession, row.auth_session_id)
    assignment = db.get(DeviceAssignment, row.assignment_id)
    if state == "pending_consent":
        if utc_aware(row.expires_at) <= datetime.now(UTC):
            state, reason = "expired", "hard_expiry"
        elif not assignment or assignment.unassigned_at is not None:
            state, reason = "ended", "assignment_changed"
        elif (
            not auth
            or auth.revoked_at
            or utc_aware(auth.expires_at) <= datetime.now(UTC)
            or (datetime.now(UTC) - utc_aware(auth.last_activity_at)).total_seconds()
            > session_timeout_minutes(db) * 60
        ):
            state, reason = "ended", "requester_session_invalid"
        else:
            from app.models.entities import User

            user = db.get(User, row.requester_id)
            absolute = absolute_session_deadline(user, auth) if user else None
            if (
                not user
                or not user.is_active
                or user.deleted_at
                or user.security_generation != auth.security_generation
                or (absolute and absolute <= datetime.now(UTC))
                or not session_satisfies_policy(db, user, auth)
            ):
                state, reason = "ended", "requester_session_invalid"
    return {
        "id": row.id,
        "device_id": row.device_id,
        "department_id": row.department_id,
        "requester_id": row.requester_id,
        "purpose": row.purpose,
        "state": state,
        "operator_approved": row.approved_at is not None,
        "endpoint_consent": "not_implemented",
        "streaming_status": "not_implemented",
        "expires_at": utc_aware(row.expires_at),
        "ended_at": utc_aware(row.ended_at) if row.ended_at else None,
        "end_reason": reason,
    }


def live_row(db, actor, identity):
    require_super_admin(actor)
    row = db.scalar(select(LiveViewSession).where(LiveViewSession.id == identity).with_for_update())
    if not row:
        service.fail("not_found", "Session was not found", 404)
    return row


@router.post("/live-view/sessions", status_code=201, response_model=Envelope[LiveRead])
def live_request(
    payload: LiveRequest, db: Session = Depends(get_db), current=Depends(get_current_session)
):
    actor, auth = current
    require_super_admin(actor)
    check_recent_authentication(actor, auth, require_mfa=True)
    device = db.scalar(select(Device).where(Device.id == payload.device_id).with_for_update())
    if not device:
        service.fail("not_found", "Device was not found", 404)
    old = db.scalar(
        select(LiveViewSession).where(
            LiveViewSession.requester_id == actor.id,
            LiveViewSession.request_id == payload.request_id,
        )
    )
    if old:
        if old.device_id != payload.device_id or old.purpose != payload.purpose:
            service.fail("request_conflict", "Request ID already has different content")
        return {"data": live_data(db, old)}
    existing = list(
        db.scalars(
            select(LiveViewSession).where(
                LiveViewSession.device_id == payload.device_id,
                LiveViewSession.state == "pending_consent",
            )
        )
    )
    if any(live_data(db, item)["state"] == "pending_consent" for item in existing):
        service.fail("session_in_use", "This device already has a pending request")
    assignment = service.assignment_at(db, payload.device_id, datetime.now(UTC))
    row = LiveViewSession(
        device_id=payload.device_id,
        department_id=assignment.department_id,
        assignment_id=assignment.id,
        requester_id=actor.id,
        auth_session_id=auth.id,
        request_id=payload.request_id,
        purpose=payload.purpose,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    db.add(row)
    db.flush()
    service.audit_event(db, actor, "live_view.requested", row.id, department_id=row.department_id)
    service.commit(db)
    return {"data": live_data(db, row)}


@router.get("/live-view/sessions/{identity}", response_model=Envelope[LiveRead])
def live_status(
    identity: uuid.UUID, db: Session = Depends(get_db), actor=Depends(get_current_user)
):
    return {"data": live_data(db, live_row(db, actor, identity))}


@router.post("/live-view/sessions/{identity}/approval", response_model=Envelope[LiveRead])
def live_approve(
    identity: uuid.UUID, db: Session = Depends(get_db), actor=Depends(require_recent_mfa)
):
    row = live_row(db, actor, identity)
    if live_data(db, row)["state"] != "pending_consent":
        service.fail("session_not_pending", "Session is no longer pending")
    if not row.approved_at:
        row.approved_at = datetime.now(UTC)
        service.audit_event(
            db, actor, "live_view.operator_approved", row.id, department_id=row.department_id
        )
        service.commit(db)
    return {"data": live_data(db, row)}


@router.post("/live-view/sessions/{identity}/consent", response_model=Envelope[LiveRead])
def live_deny(
    identity: uuid.UUID,
    payload: ConsentWrite,
    db: Session = Depends(get_db),
    actor=Depends(get_current_user),
):
    row = live_row(db, actor, identity)
    if payload.consent == "approve":
        service.fail(
            "capability_unavailable",
            "Viewers cannot supply endpoint consent; the endpoint consent channel is not implemented",
        )
    if live_data(db, row)["state"] != "pending_consent":
        service.fail("session_not_pending", "Session is no longer pending")
    row.state = "denied"
    row.ended_at = datetime.now(UTC)
    row.end_reason = "request_withdrawn"
    service.audit_event(db, actor, "live_view.denied", row.id, department_id=row.department_id)
    service.commit(db)
    return {"data": live_data(db, row)}


@router.delete("/live-view/sessions/{identity}", status_code=204)
def live_end(identity: uuid.UUID, db: Session = Depends(get_db), actor=Depends(get_current_user)):
    row = live_row(db, actor, identity)
    if row.state == "pending_consent":
        row.state = "ended"
        row.ended_at = datetime.now(UTC)
        row.end_reason = "operator_stop"
        service.audit_event(db, actor, "live_view.ended", row.id, department_id=row.department_id)
        service.commit(db)


@router.post("/live-view/sessions/{identity}/start")
def live_start(
    identity: uuid.UUID, db: Session = Depends(get_db), actor=Depends(require_recent_mfa)
):
    live_row(db, actor, identity)
    service.fail("capability_unavailable", "Endpoint consent and streaming are not implemented")


@router.post("/monitoring/retention/run", response_model=Envelope[RetentionRead])
def retention_run(
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
    actor=Depends(require_recent_mfa),
):
    require_super_admin(actor)
    now = datetime.now(UTC)
    observations = list(
        db.scalars(
            select(Observation)
            .where(Observation.expires_at <= now)
            .order_by(Observation.expires_at, Observation.id)
            .limit(limit)
            .with_for_update()
        )
    )
    for row in observations:
        service.audit_event(
            db, actor, "monitoring.observation_expired", row.id, department_id=row.department_id
        )
        db.delete(row)
    images = list(
        db.scalars(
            select(PrivateScreenshot)
            .options(defer(PrivateScreenshot.content_ciphertext))
            .where(
                PrivateScreenshot.expires_at <= now,
                PrivateScreenshot.content_ciphertext.is_not(None),
            )
            .order_by(PrivateScreenshot.expires_at, PrivateScreenshot.id)
            .limit(limit)
            .with_for_update()
        )
    )
    for row in images:
        row.content_ciphertext = None
        row.deleted_at = now
        service.audit_event(
            db, actor, "screenshot.expired", row.id, department_id=row.department_id
        )
    auths = list(
        db.scalars(
            select(ReadAuthorization).where(ReadAuthorization.expires_at <= now).limit(limit)
        )
    )
    for row in auths:
        db.delete(row)
    live = list(
        db.scalars(
            select(LiveViewSession)
            .where(LiveViewSession.state == "pending_consent")
            .order_by(LiveViewSession.created_at, LiveViewSession.id)
            .limit(limit)
            .with_for_update()
        )
    )
    ended = 0
    for row in live:
        effective = live_data(db, row)
        if effective["state"] != "pending_consent":
            row.state = effective["state"]
            row.end_reason = effective["end_reason"]
            row.ended_at = now
            ended += 1
            service.audit_event(
                db, actor, "live_view.expired", row.id, department_id=row.department_id
            )
    service.commit(db)
    return {
        "data": {
            "observations_purged": len(observations),
            "media_purged": len(images),
            "access_authorizations_purged": len(auths),
            "live_sessions_ended": ended,
            "execution": "bounded_manual_only",
            "attendance": "preserved; business retention requires separate approval",
        }
    }
