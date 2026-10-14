import secrets
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_token
from app.domains.auth.service import utc_aware
from app.domains.devices.schemas import AgentHeartbeatIn, AssignmentCreate, EnrollmentConsume
from app.models.entities import (
    AgentEnrollment,
    AgentHeartbeat,
    Device,
    DeviceAssignment,
    Employee,
    User,
)

AGENT_AUTH_SCHEME = "lingaasys360-agent"


def create_enrollment(
    db: Session, user: User, *, replacement_device_id=None
) -> tuple[AgentEnrollment, str]:
    raw_token = secrets.token_urlsafe(48)
    enrollment = AgentEnrollment(
        token_hash=hash_token(raw_token),
        created_by_user_id=user.id,
        device_id=replacement_device_id,
        expires_at=datetime.now(UTC) + timedelta(minutes=20),
    )
    db.add(enrollment)
    db.flush()
    return enrollment, raw_token


def consume_enrollment(
    db: Session,
    payload: EnrollmentConsume,
) -> tuple[Device, str]:
    enrollment = db.scalar(
        select(AgentEnrollment)
        .where(AgentEnrollment.token_hash == hash_token(payload.enrollment_token))
        .with_for_update()
    )
    now = datetime.now(UTC)
    if (
        not enrollment
        or enrollment.revoked_at
        or enrollment.consumed_at
        or utc_aware(enrollment.expires_at) <= now
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {
                "code": "enrollment_invalid",
                "message": "Enrollment authorization is invalid or expired",
            },
        )
    existing = db.scalar(
        select(Device).where(Device.device_uid == payload.device_uid).with_for_update()
    )
    if enrollment.device_id:
        if not existing or existing.id != enrollment.device_id:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                {"code": "enrollment_invalid", "message": "Enrollment authorization is invalid"},
            )
    elif existing:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "device_already_enrolled",
                "message": "This device identity is already enrolled",
            },
        )
    raw_credential = secrets.token_urlsafe(64)
    if existing:
        device = existing
        device.agent_credential_hash = hash_token(raw_credential)
        device.hostname = payload.hostname
        device.operating_system = payload.operating_system
        device.agent_version = payload.agent_version
        device.enrollment_status = (
            "assigned"
            if any(item.unassigned_at is None for item in device.assignments)
            else "unassigned"
        )
    else:
        device = Device(
            device_uid=payload.device_uid,
            hostname=payload.hostname,
            ip_address=None,
            operating_system=payload.operating_system,
            agent_version=payload.agent_version,
            agent_credential_hash=hash_token(raw_credential),
            enrollment_status="unassigned",
            connection_status="offline",
        )
        db.add(device)
    db.flush()
    enrollment.device_id = device.id
    enrollment.consumed_at = now
    return device, raw_credential


def authenticate_agent_credential(db: Session, credential: str | None) -> Device:
    if not credential:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "agent_not_authenticated", "message": "Agent authentication required"},
        )
    device = db.scalar(select(Device).where(Device.agent_credential_hash == hash_token(credential)))
    if not device:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "agent_not_authenticated", "message": "Agent authentication required"},
        )
    return device


def record_heartbeat(
    db: Session,
    *,
    device: Device,
    payload: AgentHeartbeatIn,
    source_ip: str | None,
) -> AgentHeartbeat:
    if payload.device_uid != device.device_uid:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "agent_not_authenticated", "message": "Agent authentication required"},
        )
    now = datetime.now(UTC)
    device.hostname = payload.hostname
    device.operating_system = payload.operating_system
    device.agent_version = payload.agent_version
    if source_ip:
        device.ip_address = source_ip
    device.last_seen_at = now
    device.connection_status = "online"
    if (
        payload.service_status == "error"
        or payload.inventory_status == "error"
        or payload.policy_sync_status == "error"
    ):
        health_status = "error"
    elif (
        payload.service_status == "running"
        and payload.inventory_status == "current"
        and payload.policy_sync_status in {"current", "not_supported"}
        and payload.queue_depth == 0
        and not payload.diagnostic_codes
    ):
        health_status = "healthy"
    elif (
        payload.service_status == "unknown" or payload.inventory_status == "unknown"
    ) and not payload.diagnostic_codes:
        health_status = "unknown"
    else:
        health_status = "degraded"
    heartbeat = AgentHeartbeat(
        device_id=device.id,
        agent_version=payload.agent_version,
        health_status=health_status,
        safe_metadata={
            "device_uid": payload.device_uid,
            "hostname": payload.hostname,
            "operating_system": payload.operating_system,
            "os_version": payload.os_version,
            "architecture": payload.architecture,
            "source_ip": source_ip,
            "local_ip_addresses": [str(address) for address in payload.local_ip_addresses],
            "inventory_status": payload.inventory_status,
            "service_status": payload.service_status,
            "policy_sync_status": payload.policy_sync_status,
            "queue_depth": payload.queue_depth,
            "diagnostic_codes": payload.diagnostic_codes,
        },
    )
    db.add(heartbeat)
    db.flush()
    return heartbeat


def observed_connection_status(device: Device, *, now: datetime | None = None) -> str:
    """Derive connectivity from a server-received heartbeat without writing on GET."""
    if device.last_seen_at is None:
        return "never_connected"
    age = (now or datetime.now(UTC)) - utc_aware(device.last_seen_at)
    threshold = get_settings().agent_offline_threshold_seconds
    if age.total_seconds() < -threshold:
        return "stale"
    if age.total_seconds() <= threshold:
        return "online"
    if age.total_seconds() <= 2 * threshold:
        return "stale"
    return "offline"


def employee_for_assignment(db: Session, employee_id) -> Employee:
    employee = db.get(Employee, employee_id)
    if not employee or employee.status != "active" or employee.department.status != "active":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "employee_unavailable", "message": "Choose an existing active employee"},
        )
    return employee


def assign_device(
    db: Session,
    *,
    device: Device,
    payload: AssignmentCreate,
    user: User,
) -> tuple[DeviceAssignment, Employee]:
    if any(item.unassigned_at is None for item in device.assignments):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "device_already_assigned",
                "message": "Device already has an active assignment",
            },
        )
    employee = employee_for_assignment(db, payload.employee_id)
    assignment = DeviceAssignment(
        device_id=device.id,
        employee_id=employee.id,
        department_id=employee.department_id,
        assigned_by_user_id=user.id,
    )
    db.add(assignment)
    device.enrollment_status = "assigned"
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "device_already_assigned",
                "message": "Device already has an active assignment",
            },
        ) from exc
    return assignment, employee


def update_assignment(
    db: Session,
    *,
    device: Device,
    payload: AssignmentCreate,
    user: User,
) -> tuple[DeviceAssignment, Employee]:
    assignment = next(
        (item for item in device.assignments if item.unassigned_at is None),
        None,
    )
    if not assignment:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "device_not_assigned", "message": "Device has no active assignment"},
        )
    employee = employee_for_assignment(db, payload.employee_id)
    if assignment.employee_id != employee.id or assignment.department_id != employee.department_id:
        assignment.unassigned_at = datetime.now(UTC)
        db.flush()
        assignment = DeviceAssignment(
            device_id=device.id,
            employee_id=employee.id,
            department_id=employee.department_id,
            assigned_by_user_id=user.id,
        )
        db.add(assignment)
    else:
        assignment.department_id = employee.department_id
    db.flush()
    return assignment, employee
