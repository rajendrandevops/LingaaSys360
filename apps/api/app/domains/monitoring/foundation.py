"""Bounded, event-scoped monitoring services. No collectors or implicit jobs."""

import base64
import csv
import hashlib
import io
import uuid
import warnings
from datetime import UTC, date, datetime, timedelta

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import protect_secret, reveal_secret
from app.domains.auth.department_scope import allowed_departments
from app.domains.auth.dependencies import (
    get_current_session,
    get_current_user,
    require_permissions,
    require_super_admin,
)
from app.domains.auth.service import utc_aware
from app.domains.devices.directory import literal_pattern
from app.domains.monitoring.models import Observation, ReadAuthorization
from app.models.entities import Device, DeviceAssignment

REVISION = "4b7e91a0c2d3"
SCHEMA_COMPATIBLE_REVISIONS = {REVISION, "c7f31a9b2e60", "e6b4a92f7c31"}
PERMISSIONS = {
    "attendance": "attendance",
    "activity": "activity",
    "usage": "apps_urls",
    "productivity": "productivity",
    "usb": "usb_events",
    "screenshots": "screenshots",
}


def fail(code, message, status=409):
    raise HTTPException(status, {"code": code, "message": message})


def require_foundation(db: Session = Depends(get_db), actor=Depends(get_current_user)):
    if not get_settings().monitoring_foundation_enabled:
        fail("capability_unavailable", "Monitoring foundation is not enabled")
    if db.get_bind().dialect.name == "sqlite" and get_settings().environment != "test":
        fail("migration_required", "Monitoring foundation requires the reviewed PostgreSQL schema")
    if db.get_bind().dialect.name != "sqlite":
        if (
            db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
            not in SCHEMA_COMPATIBLE_REVISIONS
        ):
            fail("migration_required", "Monitoring schema approval and migration are required")


def require_import():
    if not get_settings().monitoring_import_enabled:
        fail("capability_unavailable", "Operator import is disabled; collection is not implemented")


def permit(actor, module, action="read"):
    if module == "usb":
        require_super_admin(actor)
    require_permissions(f"{PERMISSIONS[module]}:view")(actor)
    require_permissions(
        f"{PERMISSIONS[module]}:{'view' if action in {'read', 'content'} else 'export'}"
    )(actor)


def single_organization_context(request: Request):
    if any(key in request.query_params for key in ("tenant_id", "organization_id")) or any(
        key in request.headers for key in ("x-tenant-id", "x-organization-id")
    ):
        fail(
            "tenant_context_unsupported",
            "This deployment has one organization; client-selected tenant context is not supported",
            403,
        )


def scope_filters(db, actor, model):
    allowed = allowed_departments(db, actor)
    return [] if allowed is None else [model.department_id.in_(allowed)]


def audit_event(db, actor, action, target, *, department_id=None, metadata=None):
    record_audit(
        db,
        actor=actor,
        action=action,
        target_type="monitoring",
        target_id=str(target),
        department_id=department_id,
        metadata=metadata,
    )


def commit(db):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        fail("record_conflict", "A conflicting record already exists; refresh before retrying")


def protected_read(module, action="read"):
    def dependency(
        request: Request,
        access_id: uuid.UUID | None = Header(default=None, alias="X-Monitoring-Access"),
        current=Depends(get_current_session),
        db: Session = Depends(get_db),
        _=Depends(require_foundation),
    ):
        actor, session = current
        permit(actor, module, action)
        item = db.get(ReadAuthorization, access_id) if access_id else None
        if (
            not item
            or item.user_id != actor.id
            or item.session_id != session.id
            or item.module != module
            or item.action != action
            or utc_aware(item.expires_at) <= datetime.now(UTC)
        ):
            fail(
                "read_authorization_required",
                "Create a current audited access authorization for this module and action",
                403,
            )
        if action == "content" and str(item.object_id) != request.path_params.get("identity"):
            fail("not_found", "Record was not found", 404)
        return actor

    return dependency


def dates(start, end, *, maximum=31):
    end = end or datetime.now(UTC).date()
    start = start or end - timedelta(days=6)
    if end == date.max or end < start or (end - start).days >= maximum:
        fail(
            "date_range_invalid",
            f"Choose an ordered inclusive UTC range of at most {maximum} days",
            422,
        )
    return start, end


def time_filters(column, start, end):
    return [
        column >= datetime.combine(start, datetime.min.time(), UTC),
        column < datetime.combine(end + timedelta(days=1), datetime.min.time(), UTC),
    ]


def page_data(db, statement, serializer, *, page, page_size, start, end, limit=None):
    total = db.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0
    if limit and total > limit:
        fail("export_too_large", "Narrow export filters to at most 10000 rows", 422)
    items = [
        serializer(row)
        for row in db.scalars(
            statement.offset(0 if limit else (page - 1) * page_size).limit(limit or page_size)
        )
    ]
    return {
        "data": {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "as_of": datetime.now(UTC),
            "time_zone": "UTC",
            "collection_status": "not_implemented",
            "data_status": "available" if total else "none",
            "applied_range": {"date_from": start, "date_to": end},
            "limitations": [
                "Persisted operator/device submissions; native collection is not qualified",
                "Legacy records without reviewed provenance are excluded",
            ],
        }
    }


def csv_response(data, columns):
    from fastapi import Response

    def cell(value):
        value = "" if value is None else str(value)
        return (
            "'" + value
            if value.lstrip().startswith(("=", "+", "-", "@"))
            or value.startswith(("\t", "\r", "\n"))
            else value
        )

    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(columns)
    writer.writerows([cell(row.get(key)) for key in columns] for row in data["data"]["items"])
    return Response(
        stream.getvalue(),
        media_type="text/csv",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": 'attachment; filename="lingaasys360-monitoring.csv"',
        },
    )


def assignment_at(db, device_id, occurred_at, ended_at=None):
    # Lock device first so simultaneous approved imports serialize per device.
    device = db.scalar(select(Device).where(Device.id == device_id).with_for_update())
    if not device:
        fail("not_found", "Device was not found", 404)
    rows = list(
        db.scalars(
            select(DeviceAssignment)
            .where(
                DeviceAssignment.device_id == device_id,
                DeviceAssignment.assigned_at <= occurred_at,
                or_(
                    DeviceAssignment.unassigned_at.is_(None),
                    DeviceAssignment.unassigned_at > occurred_at,
                ),
            )
            .with_for_update()
        )
    )
    if len(rows) != 1:
        fail("assignment_ambiguous", "A single event-time assignment is required")
    row = rows[0]
    if ended_at and row.unassigned_at and ended_at > utc_aware(row.unassigned_at):
        fail(
            "assignment_boundary",
            "Interval crosses an assignment boundary; split it at the boundary",
        )
    return row


def observation_data(row):
    return {
        "id": row.id,
        "event_id": row.event_id,
        "kind": row.kind,
        "device_id": row.device_id,
        "employee_id": row.employee_id,
        "department_id": row.department_id,
        "occurred_at": utc_aware(row.occurred_at),
        "ended_at": utc_aware(row.ended_at) if row.ended_at else None,
        "duration_seconds": row.duration_seconds,
        "state": row.state,
        "identity": row.identity,
        "classification": row.classification,
        "rule_source": row.rule_source,
        "classification_version": row.classification_version,
        "serial_display": "[redacted]" if row.serial_present else None,
        "source": row.source,
        "expires_at": utc_aware(row.expires_at),
    }


def observation_statement(
    db,
    actor,
    *,
    kinds,
    start,
    end,
    employee_id=None,
    device_id=None,
    department_id=None,
    q="",
    state=None,
    classification=None,
):
    query = select(Observation).where(
        Observation.kind.in_(kinds),
        Observation.expires_at > datetime.now(UTC),
        *scope_filters(db, actor, Observation),
        Observation.occurred_at
        < datetime.combine(end + timedelta(days=1), datetime.min.time(), UTC),
        or_(
            Observation.ended_at > datetime.combine(start, datetime.min.time(), UTC),
            (Observation.ended_at.is_(None))
            & (Observation.occurred_at >= datetime.combine(start, datetime.min.time(), UTC)),
        ),
    )
    for column, value in (
        (Observation.employee_id, employee_id),
        (Observation.device_id, device_id),
        (Observation.department_id, department_id),
        (Observation.state, state),
        (Observation.classification, classification),
    ):
        if value is not None:
            query = query.where(column == value)
    if q.strip():
        query = query.where(Observation.identity.ilike(literal_pattern(q), escape="\\"))
    return query.order_by(Observation.occurred_at.desc(), Observation.id)


def classify(db, kind, identity, department_id):
    from app.domains.productivity.service import resolve_rule
    from app.models.entities import ApplicationIdentity, DomainIdentity

    model = ApplicationIdentity if kind == "application" else DomainIdentity
    column = model.canonical_name if kind == "application" else model.domain
    item = db.scalar(select(model).where(func.lower(column) == identity.casefold()))
    if not item or not item.category_id:
        return None, "neutral", "system_default"
    classification, source, _ = resolve_rule(
        db, category_id=item.category_id, department_id=department_id
    )
    return item.category_id, classification, source


def require_active_assignment(db, assignment):
    from app.models.entities import Department, Employee

    employee = db.get(Employee, assignment.employee_id)
    department = db.get(Department, assignment.department_id)
    if (
        not employee
        or employee.status != "active"
        or not department
        or department.status != "active"
    ):
        fail(
            "assignment_inactive",
            "Device collection requires an active employee and department",
            403,
        )


def import_observation(db, payload, *, source="operator_import"):
    if source not in {"operator_import", "device_agent"}:
        fail("source_invalid", "Unsupported observation source", 422)
    now = datetime.now(UTC)
    expiry = payload.occurred_at + timedelta(days=get_settings().monitoring_retention_days)
    if (
        payload.occurred_at > now + timedelta(minutes=2)
        or expiry <= now
        or (payload.ended_at and payload.ended_at > now + timedelta(minutes=2))
    ):
        fail(
            "event_time_invalid",
            "Observation must be within the retention window and not in the future",
            422,
        )
    assignment = assignment_at(db, payload.device_id, payload.occurred_at, payload.ended_at)
    if source == "device_agent":
        require_active_assignment(db, assignment)
    existing = db.scalar(
        select(Observation).where(
            Observation.device_id == payload.device_id, Observation.event_id == payload.event_id
        )
    )
    minimized = (
        payload.kind,
        payload.occurred_at,
        payload.ended_at,
        payload.state,
        payload.identity,
        bool(payload.serial_number),
        source,
    )
    if existing:
        old = (
            existing.kind,
            utc_aware(existing.occurred_at),
            utc_aware(existing.ended_at) if existing.ended_at else None,
            existing.state,
            existing.identity,
            existing.serial_present,
            existing.source,
        )
        if old != minimized:
            fail("event_conflict", "Event identity already has different content")
        return existing, False
    seconds = (
        int((payload.ended_at - payload.occurred_at).total_seconds()) if payload.ended_at else 0
    )
    if payload.ended_at and seconds < 1:
        fail("interval_too_short", "Intervals must span at least one second", 422)
    category, classification, rule_source = (
        classify(db, payload.kind, payload.identity, assignment.department_id)
        if payload.kind in {"application", "domain"}
        else (None, "neutral", "system_default")
    )
    row = Observation(
        event_id=payload.event_id,
        kind=payload.kind,
        device_id=payload.device_id,
        assignment_id=assignment.id,
        employee_id=assignment.employee_id,
        department_id=assignment.department_id,
        occurred_at=payload.occurred_at,
        ended_at=payload.ended_at,
        expires_at=expiry,
        duration_seconds=seconds,
        state=payload.state,
        identity=payload.identity,
        serial_present=bool(payload.serial_number),
        category_id=category,
        classification=classification,
        rule_source=rule_source,
        source=source,
    )
    db.add(row)
    db.flush()
    return row, True


def clean_image(value, *, expected_type=None):
    from PIL import Image, UnidentifiedImageError

    try:
        raw = base64.b64decode(value, validate=True)
        if not raw or len(raw) > 2_097_152:
            raise ValueError()
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                if (
                    image.format not in {"PNG", "JPEG"}
                    or (
                        expected_type is not None
                        and expected_type
                        != {"PNG": "image/png", "JPEG": "image/jpeg"}.get(image.format)
                    )
                    or getattr(image, "n_frames", 1) != 1
                    or image.width > 4096
                    or image.height > 4096
                    or image.width * image.height > 4_194_304
                ):
                    raise ValueError()
                image.load()
                clean = Image.new("RGB", image.size)
                clean.paste(image.convert("RGB"))
                output = io.BytesIO()
                clean.save(output, format="PNG")
                result = output.getvalue()
                if len(result) > 2_097_152:
                    raise ValueError()
                return result, clean.width, clean.height
    except (
        ValueError,
        OSError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        fail(
            "image_invalid",
            "Use a valid bounded PNG/JPEG image without unsupported dimensions",
            422,
        )


def encrypt_image(raw):
    return protect_secret(base64.b64encode(raw).decode("ascii"))


def decrypt_image(raw):
    try:
        return base64.b64decode(reveal_secret(raw), validate=True)
    except (ValueError, RuntimeError):
        fail("media_unavailable", "Stored media is unavailable", 503)


def store_screenshot(db, payload, *, expected_type=None, quota_bytes=None, device_submission=False):
    """One decoder/encryption/idempotency path for operator and device ingress."""
    from app.domains.monitoring.models import PrivateScreenshot

    now = datetime.now(UTC)
    expiry = payload.captured_at + timedelta(days=get_settings().screenshot_retention_days)
    if payload.captured_at > now or expiry <= now:
        fail("capture_time_invalid", "Capture must be within the approved retention window", 422)
    assignment = assignment_at(db, payload.device_id, payload.captured_at)
    if device_submission:
        require_active_assignment(db, assignment)
    raw, width, height = clean_image(
        payload.image_base64.get_secret_value(), expected_type=expected_type
    )
    checksum = hashlib.sha256(raw).hexdigest()
    old = db.scalar(
        select(PrivateScreenshot).where(
            PrivateScreenshot.device_id == payload.device_id,
            PrivateScreenshot.event_id == payload.event_id,
        )
    )
    if old:
        if old.sha256 != checksum or utc_aware(old.captured_at) != payload.captured_at:
            fail("event_conflict", "Screenshot event already has different content")
        if old.deleted_at or old.content_ciphertext is None or utc_aware(old.expires_at) <= now:
            fail("media_gone", "The screenshot is no longer available", 410)
        return old, False
    if quota_bytes is not None:
        stored = db.scalar(
            select(func.coalesce(func.sum(PrivateScreenshot.byte_size), 0)).where(
                PrivateScreenshot.device_id == payload.device_id,
                PrivateScreenshot.content_ciphertext.is_not(None),
            )
        )
        if stored + len(raw) > quota_bytes:
            fail("storage_quota", "Device screenshot storage limit reached", 429)
        total = db.scalar(
            select(func.coalesce(func.sum(PrivateScreenshot.byte_size), 0)).where(
                PrivateScreenshot.content_ciphertext.is_not(None),
            )
        )
        if total + len(raw) > 512 * 1024 * 1024:
            fail("storage_quota", "Screenshot storage limit reached", 429)
    row = PrivateScreenshot(
        event_id=payload.event_id,
        device_id=payload.device_id,
        assignment_id=assignment.id,
        employee_id=assignment.employee_id,
        department_id=assignment.department_id,
        captured_at=payload.captured_at,
        expires_at=expiry,
        content_ciphertext=encrypt_image(raw),
        sha256=checksum,
        width=width,
        height=height,
        byte_size=len(raw),
    )
    db.add(row)
    db.flush()
    return row, True


def screenshot_data(row):
    return {
        "id": row.id,
        "device_id": row.device_id,
        "employee_id": row.employee_id,
        "department_id": row.department_id,
        "captured_at": utc_aware(row.captured_at),
        "expires_at": utc_aware(row.expires_at),
        "byte_size": row.byte_size,
        "width": row.width,
        "height": row.height,
        "content_type": row.content_type,
        "availability": "deleted"
        if row.deleted_at
        else "expired"
        if utc_aware(row.expires_at) <= datetime.now(UTC)
        else "available",
    }
