import uuid
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.domains.auth.department_scope import (
    allowed_departments,
    require_department_scope,
    require_root_for_unassigned,
)
from app.domains.auth.dependencies import request_ip, require_permissions, require_super_admin
from app.domains.auth.freshness import require_recent_mfa
from app.domains.devices import repository, service
from app.domains.devices.schemas import (
    AgentHeartbeatIn,
    AgentHeartbeatRead,
    AgentUninstallAuthorizationConsume,
    AgentUninstallAuthorizationConsumeRead,
    AgentUninstallAuthorizationMetadata,
    AgentUninstallAuthorizationRead,
    AssignmentCreate,
    EmployeeCategoriesUpdate,
    EmployeeCreate,
    EmployeeEnrollmentMetadata,
    EmployeeEnrollmentRead,
    EmployeeUpdate,
    EnrollmentAuthorizationCreate,
    EnrollmentAuthorizationRead,
    EnrollmentConsume,
    EnrollmentConsumeRead,
)
from app.models.entities import (
    AgentEnrollment,
    AgentHeartbeat,
    AgentUninstallAuthorization,
    Department,
    Device,
    DeviceAssignment,
    Employee,
    SystemSetting,
    User,
)

router = APIRouter(tags=["devices"])
DEFAULT_EMPLOYEE_CATEGORIES = ["Employee", "L1", "L2", "L3", "Manager", "HR"]


def employee_categories(db: Session) -> list[str]:
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "employee_categories"))
    value = (
        setting.value_json.get("values")
        if setting and isinstance(setting.value_json, dict)
        else None
    )
    return value if isinstance(value, list) and value else DEFAULT_EMPLOYEE_CATEGORIES


def agent_credential_from_request(request: Request) -> str | None:
    return service.credential_from_authorization(request.headers.get("authorization", ""))


def require_device(db: Session, device_id: uuid.UUID, *, for_update: bool = False) -> Device:
    if for_update:
        db.scalar(select(Device.id).where(Device.id == device_id).with_for_update())
    device = repository.get_device(db, device_id)
    if not device:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "device_not_found", "message": "Device was not found"},
        )
    return device


def latest_platform_metadata(db: Session, device_id: uuid.UUID) -> dict:
    latest = db.scalar(
        select(AgentHeartbeat)
        .where(AgentHeartbeat.device_id == device_id)
        .order_by(AgentHeartbeat.received_at.desc(), AgentHeartbeat.id.desc())
        .limit(1)
    )
    metadata = latest.safe_metadata if latest and isinstance(latest.safe_metadata, dict) else {}
    return {
        "os_version": metadata.get("os_version"),
        "architecture": metadata.get("architecture"),
        "local_ip_addresses": metadata.get("local_ip_addresses", []),
        "observed_source_ip": metadata.get("source_ip"),
        "inventory_updated_at": latest.received_at if latest else None,
        "inventory_status": metadata.get("inventory_status", "unknown"),
        "agent_health": latest.health_status
        if latest and "inventory_status" in metadata
        else "unknown",
        "service_status": metadata.get("service_status", "unknown"),
        "policy_sync_status": metadata.get("policy_sync_status", "not_supported"),
        "queue_depth": metadata.get("queue_depth"),
        "diagnostic_codes": metadata.get("diagnostic_codes", []),
        "hardware_details": None,
    }


def serialize_device(
    device: Device, db: Session, allowed_ids: set[uuid.UUID] | None = None
) -> dict:
    assignment = repository.active_assignment(device)
    history = [
        {
            "id": item.id,
            "employee_code": item.employee.employee_code,
            "employee_name": item.employee.display_name,
            "employee_ec_number": item.employee.ec_number,
            "department_id": item.department_id,
            "department_name": item.department.name,
            "assigned_at": item.assigned_at,
            "unassigned_at": item.unassigned_at,
        }
        for item in sorted(device.assignments, key=lambda row: row.assigned_at, reverse=True)
        if allowed_ids is None or item.department_id in allowed_ids
    ]
    return {
        "id": device.id,
        "device_uid": device.device_uid,
        "hostname": device.hostname,
        "ip_address": device.ip_address,
        "operating_system": device.operating_system,
        **latest_platform_metadata(db, device.id),
        "agent_version": device.agent_version,
        "enrollment_status": device.enrollment_status,
        "connection_status": service.observed_connection_status(device),
        "first_seen_at": service.utc_aware(device.first_seen_at),
        "last_seen_at": service.utc_aware(device.last_seen_at) if device.last_seen_at else None,
        "employee_id": assignment.employee_id if assignment else None,
        "employee_code": assignment.employee.employee_code if assignment else None,
        "employee_name": assignment.employee.display_name if assignment else None,
        "employee_ec_number": assignment.employee.ec_number if assignment else None,
        "employee_category": assignment.employee.category if assignment else None,
        "department_id": assignment.department_id if assignment else None,
        "department_name": assignment.department.name if assignment else None,
        "assigned_at": assignment.assigned_at if assignment else None,
        "assignment_history": history,
    }


def serialize_employee(employee: Employee) -> dict:
    assignments = [
        item
        for item in employee.assignments
        if item.unassigned_at is None and item.department_id == employee.department_id
    ]
    return {
        "id": employee.id,
        "employee_code": employee.employee_code,
        "display_name": employee.display_name,
        "ec_number": employee.ec_number,
        "category": employee.category,
        "department_id": employee.department_id,
        "department_name": employee.department.name,
        "status": employee.status,
        "device_ids": [item.device_id for item in assignments],
        "device_hostnames": [item.device.hostname for item in assignments],
    }


def serialize_employee_device(assignment: DeviceAssignment, db: Session) -> dict:
    device = assignment.device
    return {
        "id": device.id,
        "device_uid": device.device_uid,
        "hostname": device.hostname,
        "ip_address": device.ip_address,
        "operating_system": device.operating_system,
        **latest_platform_metadata(db, device.id),
        "agent_version": device.agent_version,
        "enrollment_status": device.enrollment_status,
        "connection_status": service.observed_connection_status(device),
        "first_seen_at": service.utc_aware(device.first_seen_at),
        "last_seen_at": service.utc_aware(device.last_seen_at) if device.last_seen_at else None,
        "assigned_at": assignment.assigned_at,
        "assignment_status": "assigned",
    }


def serialize_employee_detail(employee: Employee, db: Session) -> dict:
    """Employee 360 profile, keyed off the database primary key.

    Only persisted columns are surfaced. No monitoring telemetry is invented;
    sections that depend on future agent collection stay empty.
    """
    assignments = [
        item
        for item in repository.active_assignments(employee)
        if item.department_id == employee.department_id
    ]
    department = employee.department
    return {
        "id": employee.id,
        "employee_code": employee.employee_code,
        "display_name": employee.display_name,
        "ec_number": employee.ec_number,
        "category": employee.category,
        "department_id": employee.department_id,
        "department_name": department.name if department else None,
        "department_status": department.status if department else None,
        "status": employee.status,
        "created_at": employee.created_at,
        "updated_at": employee.updated_at,
        "assignment": (
            {
                "device_id": assignments[0].device_id,
                "device_hostname": assignments[0].device.hostname,
                "assigned_at": assignments[0].assigned_at,
            }
            if assignments
            else None
        ),
        "devices": [serialize_employee_device(item, db) for item in assignments],
    }


@router.post(
    "/agent-enrollments",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_recent_mfa)],
)
def create_enrollment(
    request: Request,
    payload: EnrollmentAuthorizationCreate | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("agents:configure")),
):
    replacement_id = payload.replacement_device_id if payload else None
    if replacement_id:
        if not user.is_super_admin:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                {"code": "super_admin_required", "message": "Super Admin approval required"},
            )
        require_device(db, replacement_id)
    enrollment, raw_token = service.create_enrollment(
        db, user, replacement_device_id=replacement_id
    )
    record_audit(
        db,
        action="agent.enrollment_created",
        actor=user,
        target_type="agent_enrollment",
        target_id=str(enrollment.id),
        source_ip=request_ip(request),
    )
    db.commit()
    response = EnrollmentAuthorizationRead(
        enrollment_token=raw_token,
        expires_at=enrollment.expires_at,
    )
    return {"data": response.model_dump()}


@router.post(
    "/devices/{device_id}/agent-credential/revoke",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_recent_mfa)],
)
def revoke_agent_credential(
    device_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_super_admin),
):
    device = require_device(db, device_id, for_update=True)
    device.agent_credential_hash = None
    device.enrollment_status = "needs_attention"
    record_audit(
        db,
        action="agent.credential_revoked",
        actor=user,
        target_type="device",
        target_id=str(device.id),
        source_ip=request_ip(request),
    )
    db.commit()


@router.post("/agent-enrollments/consume", status_code=status.HTTP_201_CREATED)
def consume_enrollment(payload: EnrollmentConsume, db: Session = Depends(get_db)):
    device, raw_credential = service.consume_enrollment(db, payload)
    record_audit(
        db,
        action="agent.enrollment_consumed",
        target_type="device",
        target_id=str(device.id),
    )
    db.commit()
    response = EnrollmentConsumeRead(
        device_id=device.id,
        device_uid=device.device_uid,
        agent_credential=raw_credential,
        enrollment_status=device.enrollment_status,
    )
    return {"data": response.model_dump()}


_uninstall_attempts: defaultdict[uuid.UUID, deque[datetime]] = defaultdict(deque)


def check_uninstall_authorization_rate_limit(device_id: uuid.UUID) -> None:
    now = datetime.now(UTC)
    attempts = _uninstall_attempts[device_id]
    while attempts and attempts[0] < now - HEARTBEAT_RATE_LIMIT_WINDOW:
        attempts.popleft()
    if len(attempts) >= HEARTBEAT_RATE_LIMIT_MAX:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            {"code": "authorization_rate_limited", "message": "Too many authorization attempts"},
            headers={"Retry-After": "30"},
        )
    attempts.append(now)


@router.post("/agent/uninstall-authorizations/consume")
def consume_agent_uninstall_authorization(
    payload: AgentUninstallAuthorizationConsume,
    request: Request,
    db: Session = Depends(get_db),
):
    device = service.authenticate_agent_credential(db, agent_credential_from_request(request))
    check_uninstall_authorization_rate_limit(device.id)
    if not service.consume_uninstall_authorization(
        db, device=device, authorization_code=payload.authorization_code
    ):
        record_audit(
            db,
            action="agent.uninstall_authorization_rejected",
            target_type="device",
            target_id=str(device.id),
            source_ip=request_ip(request),
        )
        db.commit()
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {
                "code": "authorization_invalid",
                "message": "Uninstall authorization is invalid or expired",
            },
        )
    record_audit(
        db,
        action="agent.uninstall_authorization_consumed",
        target_type="device",
        target_id=str(device.id),
        source_ip=request_ip(request),
    )
    db.commit()
    return {"data": AgentUninstallAuthorizationConsumeRead(authorized=True).model_dump()}


# Per-device heartbeat rate limiting (sliding window, in-memory per worker)
# For multi-worker deployments, replace with Redis or database-backed store.
_heartbeat_attempts: defaultdict[uuid.UUID, deque[datetime]] = defaultdict(deque)
HEARTBEAT_RATE_LIMIT_WINDOW = timedelta(seconds=30)
HEARTBEAT_RATE_LIMIT_MAX = 5  # Allow up to 5 heartbeats per 30-second window (burst tolerance)


def check_heartbeat_rate_limit(device_id: uuid.UUID) -> None:
    now = datetime.now(UTC)
    attempts = _heartbeat_attempts[device_id]
    while attempts and attempts[0] < now - HEARTBEAT_RATE_LIMIT_WINDOW:
        attempts.popleft()
    if len(attempts) >= HEARTBEAT_RATE_LIMIT_MAX:
        retry_after = int((attempts[0] + HEARTBEAT_RATE_LIMIT_WINDOW - now).total_seconds()) + 1
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            {
                "code": "heartbeat_rate_limited",
                "message": "Too many heartbeat requests. Try again later.",
            },
            headers={"Retry-After": str(retry_after)},
        )
    attempts.append(now)


@router.post("/agent/heartbeat")
def agent_heartbeat(
    payload: AgentHeartbeatIn,
    request: Request,
    db: Session = Depends(get_db),
):
    device = service.authenticate_agent_credential(
        db,
        agent_credential_from_request(request),
    )
    check_heartbeat_rate_limit(device.id)
    service.record_heartbeat(
        db,
        device=device,
        payload=payload,
        source_ip=request_ip(request),
    )
    db.commit()
    db.refresh(device)
    response = AgentHeartbeatRead(
        device_id=device.id,
        connection_status=device.connection_status,
        last_seen_at=device.last_seen_at,
        next_heartbeat_seconds=get_settings().agent_heartbeat_interval_seconds,
    )
    return {"data": response.model_dump()}


@router.get("/devices")
def devices(
    employee_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    q: str | None = Query(default=None, max_length=120),
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:view")),
):
    allowed = allowed_departments(db, user)
    return {
        "data": [
            serialize_device(item, db, allowed)
            for item in repository.list_devices(
                db,
                employee_id=employee_id,
                department_id=department_id,
                q=q,
                allowed_departments=allowed,
            )
        ]
    }


@router.get("/devices/directory")
def device_directory(
    q: str = Query(default="", max_length=120),
    department_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
    view: str = Query(default="All Devices"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:view")),
):
    from app.domains.devices.directory import (
        category_predicates,
        inventory_counts,
        inventory_filters,
    )

    allowed = allowed_departments(db, user)
    if department_id:
        require_department_scope(db, user, department_id)
    predicates = category_predicates()
    if view not in predicates:
        raise HTTPException(422, "Choose a supported device view")
    filters = inventory_filters(allowed, department_id=department_id, employee_id=employee_id, q=q)
    counts = inventory_counts(db, filters)
    total = counts[view]
    records = (
        db.scalars(
            select(Device)
            .options(*repository.device_options())
            .where(*filters, predicates[view])
            .order_by(func.lower(Device.hostname), Device.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return {
        "data": {
            "items": [serialize_device(item, db, allowed) for item in records],
            "total": total,
            "counts": counts,
            "page": page,
            "page_size": page_size,
            "as_of": datetime.now(UTC),
        }
    }


@router.get("/devices/{device_id}")
def device(
    device_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:view")),
):
    record = require_device(db, device_id)
    assignment = repository.active_assignment(record)
    if assignment:
        require_department_scope(db, user, assignment.department_id)
    else:
        require_root_for_unassigned(user)
    return {"data": serialize_device(record, db, allowed_departments(db, user))}


@router.post("/devices/{device_id}/assignment", status_code=status.HTTP_201_CREATED)
def assign(
    device_id: uuid.UUID,
    payload: AssignmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:edit")),
):
    device = require_device(db, device_id, for_update=True)
    existing = repository.active_assignment(device)
    if existing:
        require_department_scope(db, user, existing.department_id)
    else:
        require_root_for_unassigned(user)
    employee_target = db.get(Employee, payload.employee_id)
    if employee_target:
        require_department_scope(db, user, employee_target.department_id)
    assignment, employee = service.assign_device(
        db,
        device=device,
        payload=payload,
        user=user,
    )
    record_audit(
        db,
        action="device.assigned",
        department_id=assignment.department_id
        if not existing or existing.department_id == assignment.department_id
        else None,
        actor=user,
        target_type="device",
        target_id=str(device.id),
        source_ip=request_ip(request),
        metadata={
            "employee_id": str(employee.id),
            "department_id": str(assignment.department_id),
        },
    )
    db.commit()
    return {
        "data": serialize_device(require_device(db, device.id), db, allowed_departments(db, user))
    }


@router.delete("/devices/{device_id}/assignment", status_code=status.HTTP_204_NO_CONTENT)
def unassign(
    device_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:edit")),
):
    device = require_device(db, device_id, for_update=True)
    assignment = repository.active_assignment(device)
    if not assignment:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "device_not_assigned", "message": "Device has no active assignment"},
        )
    require_department_scope(db, user, assignment.department_id)
    assignment.unassigned_at = datetime.now(UTC)
    device.enrollment_status = "unassigned"
    record_audit(
        db,
        action="device.unassigned",
        department_id=assignment.department_id,
        actor=user,
        target_type="device",
        target_id=str(device.id),
        source_ip=request_ip(request),
        metadata={"employee_id": str(assignment.employee_id)},
    )
    db.commit()


@router.get("/employees/directory")
def employee_directory(
    q: str = Query(default="", max_length=120),
    department_id: uuid.UUID | None = None,
    status_filter: str = Query(default="all", alias="status", pattern="^(all|active|inactive)$"),
    category: str | None = Query(default=None, max_length=80),
    assignment: str = Query(default="all", pattern="^(all|assigned|unassigned)$"),
    include_devices: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("employees:view")),
):
    if include_devices:
        require_permissions("devices:view")(user)
    allowed = allowed_departments(db, user)
    filters = [] if allowed is None else [Employee.department_id.in_(allowed)]
    if department_id is not None:
        require_department_scope(db, user, department_id)
        filters.append(Employee.department_id == department_id)
    total_all = db.scalar(select(func.count()).select_from(Employee).where(*filters)) or 0
    active = (
        db.scalar(
            select(func.count()).select_from(Employee).where(*filters, Employee.status == "active")
        )
        or 0
    )
    assigned_devices = (
        db.scalar(
            select(func.count())
            .select_from(DeviceAssignment)
            .where(
                DeviceAssignment.unassigned_at.is_(None),
                DeviceAssignment.employee_id.in_(select(Employee.id).where(*filters)),
            )
        )
        or 0
    )
    if assignment != "all":
        has_device = (
            select(DeviceAssignment.id)
            .where(
                DeviceAssignment.employee_id == Employee.id,
                DeviceAssignment.department_id == Employee.department_id,
                DeviceAssignment.unassigned_at.is_(None),
            )
            .exists()
        )
        filters.append(has_device if assignment == "assigned" else ~has_device)
    if status_filter != "all":
        filters.append(Employee.status == status_filter)
    if category:
        filters.append(Employee.category == category)
    if q.strip():
        pattern = (
            "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        )
        device_matches = (
            select(DeviceAssignment.employee_id)
            .join(Device)
            .where(
                DeviceAssignment.unassigned_at.is_(None),
                or_(
                    *(
                        column.ilike(pattern, escape="\\")
                        for column in (Device.hostname, Device.device_uid, Device.ip_address)
                    )
                ),
            )
        )
        filters.append(
            or_(
                *(
                    column.ilike(pattern, escape="\\")
                    for column in (
                        Employee.employee_code,
                        Employee.display_name,
                        Employee.ec_number,
                        Employee.category,
                    )
                ),
                Employee.id.in_(device_matches),
            )
        )
    total = db.scalar(select(func.count()).select_from(Employee).where(*filters)) or 0
    statement = (
        select(Employee)
        .where(*filters)
        .order_by(func.lower(Employee.employee_code), Employee.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = []
    for employee in db.scalars(statement).unique():
        item = serialize_employee(employee)
        if include_devices:
            first = next(
                (
                    a.device
                    for a in employee.assignments
                    if a.unassigned_at is None and a.department_id == employee.department_id
                ),
                None,
            )
            item["device_summary"] = (
                {
                    "id": first.id,
                    "hostname": first.hostname,
                    "connection_status": service.observed_connection_status(first),
                }
                if first
                else None
            )
        items.append(item)
    return {
        "data": {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "counts": {
                "total": total_all,
                "active": active,
                "inactive": total_all - active,
                "assigned_devices": assigned_devices,
            },
        }
    }


@router.get("/employees")
def employees(
    department_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("employees:view")),
):
    records = repository.list_employees(db, allowed_departments(db, user))
    if department_id is not None:
        require_department_scope(db, user, department_id)
        records = [item for item in records if item.department_id == department_id]
    return {"data": [serialize_employee(item) for item in records]}


@router.get("/employee-categories")
def list_employee_categories(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("employees:view")),
):
    return {"data": employee_categories(db)}


@router.put("/employee-categories")
def update_employee_categories(
    payload: EmployeeCategoriesUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("employees:create")),
):
    if not user.is_super_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {
                "code": "category_configuration_forbidden",
                "message": "Only Super Admin can configure employee categories",
            },
        )
    in_use = set(db.scalars(select(Employee.category).distinct()).all())
    if not in_use.issubset(set(payload.values)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "category_in_use",
                "message": "A category assigned to employees cannot be removed",
            },
        )
    setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "employee_categories"))
    if setting is None:
        setting = SystemSetting(key="employee_categories", value_json={"values": payload.values})
        db.add(setting)
    else:
        setting.value_json = {"values": payload.values}
    record_audit(
        db,
        action="employee.categories_updated",
        actor=user,
        target_type="system_setting",
        target_id="employee_categories",
        source_ip=request_ip(request),
    )
    db.commit()
    return {"data": payload.values}


@router.post("/employees", status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("employees:create")),
):
    department = db.get(Department, payload.department_id)
    if department is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "department_not_found", "message": "Department was not found"},
        )
    require_department_scope(db, user, department.id)
    if department.status != "active":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "department_inactive", "message": "Choose an active department"},
        )
    if db.scalar(select(Employee.id).where(Employee.employee_code == payload.employee_code)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "employee_conflict", "message": "Employee ID already exists"},
        )
    if payload.category not in employee_categories(db):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {
                "code": "employee_category_invalid",
                "message": "Choose an available employee category",
            },
        )
    if payload.ec_number and db.scalar(
        select(Employee.id).where(Employee.ec_number == payload.ec_number)
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "ec_number_conflict", "message": "EC number already exists"},
        )
    employee = Employee(**payload.model_dump())
    db.add(employee)
    try:
        db.flush()
        record_audit(
            db,
            action="employee.created",
            department_id=employee.department_id,
            actor=user,
            target_type="employee",
            target_id=str(employee.id),
            source_ip=request_ip(request),
            metadata={"department_id": str(department.id)},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "employee_conflict", "message": "Employee ID or EC number already exists"},
        ) from None
    return {"data": serialize_employee(repository.get_employee_by_id(db, employee.id))}


@router.patch("/employees/id/{employee_id}")
def update_employee(
    employee_id: uuid.UUID,
    payload: EmployeeUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("employees:edit")),
):
    # Fetch employee to check source department scope
    employee = repository.get_employee_by_id(db, employee_id)
    if employee is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "employee_not_found", "message": "Employee was not found"},
        )

    # Check source department scope (employee's current department)
    require_department_scope(db, user, employee.department_id)
    if payload.category is not None and payload.category not in employee_categories(db):
        raise HTTPException(
            422,
            {
                "code": "employee_category_invalid",
                "message": "Choose an available employee category",
            },
        )
    if payload.status == "inactive" and repository.active_assigned_device_count(db, employee.id):
        raise HTTPException(
            409,
            {
                "code": "employee_has_assignments",
                "message": "Unassign this employee's devices before deactivation. Device identity and history will be preserved.",
            },
        )

    # If changing department, validate destination department
    if payload.department_id is not None and payload.department_id != employee.department_id:
        destination_dept = db.get(Department, payload.department_id)
        if destination_dept is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                {"code": "department_not_found", "message": "Department was not found"},
            )
        if destination_dept.status != "active":
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {"code": "department_inactive", "message": "Choose an active department"},
            )
        # Check destination department scope
        require_department_scope(db, user, destination_dept.id)

    previous_department_id = employee.department_id
    # Update employee
    try:
        employee = repository.update_employee(
            db,
            employee_id=employee_id,
            employee_code=payload.employee_code,
            display_name=payload.display_name,
            ec_number=payload.ec_number,
            category=payload.category,
            department_id=payload.department_id,
            status=payload.status,
            display_name_set="display_name" in payload.model_fields_set,
            ec_number_set="ec_number" in payload.model_fields_set,
        )
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409, {"code": "employee_conflict", "message": "Employee ID or EC number already exists"}
        ) from None
    except ValueError as exc:
        msg = str(exc)
        if "already exists" in msg:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {"code": "employee_conflict", "message": "Employee ID or EC number already exists"},
            ) from None
        if "Department transfer blocked" in msg:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {"code": "employee_conflict", "message": msg},
            ) from None
        raise

    # Collect changed fields for audit logging
    changes: dict[str, str | None] = {}
    if payload.employee_code is not None:
        changes["employee_code"] = payload.employee_code
    if "display_name" in payload.model_fields_set:
        changes["display_name"] = payload.display_name
    if "ec_number" in payload.model_fields_set:
        changes["ec_number"] = payload.ec_number
    if payload.category is not None:
        changes["category"] = payload.category
    if payload.department_id is not None:
        changes["department_id"] = str(payload.department_id)
    if payload.status is not None:
        changes["status"] = payload.status

    if changes:
        record_audit(
            db,
            action="employee.updated",
            department_id=employee.department_id
            if employee.department_id == previous_department_id
            else None,
            actor=user,
            target_type="employee",
            target_id=str(employee.id),
            source_ip=request_ip(request),
            metadata=changes,
        )

    db.commit()
    return {"data": serialize_employee(repository.get_employee_by_id(db, employee.id))}


@router.get("/employees/{employee_code}")
def employee(
    employee_code: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("employees:view")),
):
    record = repository.get_employee_by_code(db, employee_code)
    if not record:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "employee_not_found", "message": "Employee was not found"},
        )
    require_department_scope(db, user, record.department_id)
    return {"data": serialize_employee(record)}


@router.get("/employees/id/{employee_id}")
def employee_by_id(
    employee_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("employees:view")),
):
    """Employee 360 profile keyed by the stable database primary key.

    Employee detail navigation and deep links must use this route so identity
    never depends on a mutable code or a display name. Responses carry only
    this employee's own assignments; other employees' devices are unreachable.
    """
    record = repository.get_employee_by_id(db, employee_id)
    if not record:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "employee_not_found", "message": "Employee was not found"},
        )
    require_department_scope(db, user, record.department_id)
    return {"data": serialize_employee_detail(record, db)}


@router.get("/employees/id/{employee_id}/devices")
def employee_devices_by_id(
    employee_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("employees:view")),
):
    """Devices assigned to one employee, scoped by database primary key."""
    record = repository.get_employee_by_id(db, employee_id)
    if not record:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "employee_not_found", "message": "Employee was not found"},
        )
    require_department_scope(db, user, record.department_id)
    return {
        "data": [
            serialize_employee_device(item, db)
            for item in repository.active_assignments(record)
            if item.department_id == record.department_id
        ]
    }


def scoped_employee(db: Session, user: User, employee_id: uuid.UUID) -> Employee:
    employee = repository.get_employee_by_id(db, employee_id)
    if not employee:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "employee_not_found", "message": "Employee was not found"},
        )
    require_department_scope(db, user, employee.department_id)
    return employee


@router.get("/employees/id/{employee_id}/agent-enrollments")
def employee_agent_enrollments(
    employee_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("agents:view")),
):
    employee = scoped_employee(db, user, employee_id)
    rows = db.scalars(
        select(AgentEnrollment)
        .where(AgentEnrollment.employee_id == employee.id)
        .order_by(AgentEnrollment.created_at.desc())
        .limit(10)
    ).all()
    now = datetime.now(UTC)
    return {
        "data": [
            EmployeeEnrollmentMetadata(
                id=row.id,
                created_at=row.created_at,
                expires_at=row.expires_at,
                max_uses=row.max_uses,
                used_count=row.used_count,
                remaining_uses=max(0, row.max_uses - row.used_count),
                status=service.employee_enrollment_status(row, now=now),
            ).model_dump()
            for row in rows
        ]
    }


@router.post(
    "/employees/id/{employee_id}/agent-enrollments",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_recent_mfa)],
)
def create_employee_agent_enrollment(
    employee_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("agents:configure")),
):
    employee = scoped_employee(db, user, employee_id)
    enrollment, raw_token = service.create_employee_enrollment(db, user, employee_id=employee.id)
    record_audit(
        db,
        action="agent.employee_enrollment_created",
        actor=user,
        target_type="employee",
        target_id=str(employee.id),
        department_id=employee.department_id,
        source_ip=request_ip(request),
        metadata={"authorization_id": str(enrollment.id), "max_uses": enrollment.max_uses},
    )
    db.commit()
    return {
        "data": EmployeeEnrollmentRead(
            id=enrollment.id,
            enrollment_token=raw_token,
            expires_at=enrollment.expires_at,
            max_uses=enrollment.max_uses,
            used_count=enrollment.used_count,
            remaining_uses=enrollment.max_uses - enrollment.used_count,
        ).model_dump()
    }


@router.post(
    "/employees/id/{employee_id}/agent-enrollments/{enrollment_id}/revoke",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_recent_mfa)],
)
def revoke_employee_agent_enrollment(
    employee_id: uuid.UUID,
    enrollment_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("agents:configure")),
):
    employee = scoped_employee(db, user, employee_id)
    enrollment = db.scalar(
        select(AgentEnrollment)
        .where(
            AgentEnrollment.id == enrollment_id,
            AgentEnrollment.employee_id == employee.id,
        )
        .with_for_update()
    )
    if not enrollment:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "enrollment_not_found", "message": "Enrollment was not found"},
        )
    service.revoke_employee_enrollment(db, enrollment)
    record_audit(
        db,
        action="agent.employee_enrollment_revoked",
        actor=user,
        target_type="employee",
        target_id=str(employee.id),
        department_id=employee.department_id,
        source_ip=request_ip(request),
        metadata={"authorization_id": str(enrollment.id)},
    )
    db.commit()


def scoped_employee_device(
    db: Session, user: User, employee_id: uuid.UUID, device_id: uuid.UUID
) -> tuple[Employee, Device]:
    employee = scoped_employee(db, user, employee_id)
    device = require_device(db, device_id, for_update=True)
    assignment = repository.active_assignment(device)
    if (
        employee.status != "active"
        or not assignment
        or assignment.employee_id != employee.id
        or assignment.department_id != employee.department_id
    ):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "not_found", "message": "Endpoint was not found for this employee"},
        )
    return employee, device


@router.get("/employees/id/{employee_id}/devices/{device_id}/agent-uninstall-authorizations")
def list_agent_uninstall_authorizations(
    employee_id: uuid.UUID,
    device_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:view")),
):
    _, device = scoped_employee_device(db, user, employee_id, device_id)
    rows = db.scalars(
        select(AgentUninstallAuthorization)
        .where(AgentUninstallAuthorization.device_id == device.id)
        .order_by(AgentUninstallAuthorization.created_at.desc())
        .limit(10)
    ).all()
    now = datetime.now(UTC)
    return {
        "data": [
            AgentUninstallAuthorizationMetadata(
                id=row.id,
                created_at=row.created_at,
                expires_at=row.expires_at,
                status=(
                    "revoked"
                    if row.revoked_at
                    else "used"
                    if row.used_at
                    else "expired"
                    if service.utc_aware(row.expires_at) <= now
                    else "active"
                ),
            ).model_dump()
            for row in rows
        ]
    }


@router.post(
    "/employees/id/{employee_id}/devices/{device_id}/agent-uninstall-authorizations",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_recent_mfa)],
)
def create_agent_uninstall_authorization(
    employee_id: uuid.UUID,
    device_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_super_admin),
):
    employee, device = scoped_employee_device(db, user, employee_id, device_id)
    grant, code = service.create_uninstall_authorization(db, device=device, user=user)
    record_audit(
        db,
        action="agent.uninstall_authorization_issued",
        actor=user,
        target_type="device",
        target_id=str(device.id),
        department_id=employee.department_id,
        source_ip=request_ip(request),
        metadata={"authorization_id": str(grant.id), "expires_at": grant.expires_at.isoformat()},
    )
    db.commit()
    return {
        "data": AgentUninstallAuthorizationRead(
            id=grant.id, authorization_code=code, expires_at=grant.expires_at
        ).model_dump()
    }


@router.post(
    "/employees/id/{employee_id}/devices/{device_id}/agent-uninstall-authorizations/{authorization_id}/revoke",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_recent_mfa)],
)
def revoke_agent_uninstall_authorization(
    employee_id: uuid.UUID,
    device_id: uuid.UUID,
    authorization_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_super_admin),
):
    employee, device = scoped_employee_device(db, user, employee_id, device_id)
    grant = db.scalar(
        select(AgentUninstallAuthorization)
        .where(
            AgentUninstallAuthorization.id == authorization_id,
            AgentUninstallAuthorization.device_id == device.id,
        )
        .with_for_update()
    )
    if not grant:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "authorization_not_found", "message": "Authorization was not found"},
        )
    if (
        grant.used_at
        or grant.revoked_at
        or service.utc_aware(grant.expires_at) <= datetime.now(UTC)
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "authorization_not_active", "message": "Authorization is no longer active"},
        )
    grant.revoked_at = datetime.now(UTC)
    record_audit(
        db,
        action="agent.uninstall_authorization_revoked",
        actor=user,
        target_type="device",
        target_id=str(device.id),
        department_id=employee.department_id,
        source_ip=request_ip(request),
        metadata={"authorization_id": str(grant.id)},
    )
    db.commit()


@router.put("/devices/{device_id}/assignment")
def update_assignment(
    device_id: uuid.UUID,
    payload: AssignmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:edit")),
):
    device = require_device(db, device_id, for_update=True)
    current = repository.active_assignment(device)
    if current:
        require_department_scope(db, user, current.department_id)
    else:
        require_root_for_unassigned(user)
    employee_target = db.get(Employee, payload.employee_id)
    if employee_target:
        require_department_scope(db, user, employee_target.department_id)
    assignment, employee = service.update_assignment(
        db,
        device=device,
        payload=payload,
        user=user,
    )
    record_audit(
        db,
        action="device.assignment_updated",
        department_id=assignment.department_id
        if not current or current.department_id == assignment.department_id
        else None,
        actor=user,
        target_type="device",
        target_id=str(device.id),
        source_ip=request_ip(request),
        metadata={
            "employee_id": str(employee.id),
            "department_id": str(assignment.department_id),
        },
    )
    db.commit()
    return {
        "data": serialize_device(require_device(db, device.id), db, allowed_departments(db, user))
    }
