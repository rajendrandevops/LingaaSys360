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
    Department,
    Device,
    DeviceAssignment,
    Employee,
    User,
)

AGENT_AUTH_SCHEME = "lingaasys360-agent"


def create_enrollment(db: Session, user: User) -> tuple[AgentEnrollment, str]:
    raw_token = secrets.token_urlsafe(48)
    enrollment = AgentEnrollment(
        token_hash=hash_token(raw_token),
        created_by_user_id=user.id,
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
        select(AgentEnrollment).where(
            AgentEnrollment.token_hash == hash_token(payload.enrollment_token)
        )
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
    if db.scalar(select(Device.id).where(Device.device_uid == payload.device_uid)):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "device_already_enrolled",
                "message": "This device identity is already enrolled",
            },
        )
    raw_credential = secrets.token_urlsafe(64)
    device = Device(
        device_uid=payload.device_uid,
        hostname=payload.hostname,
        ip_address=payload.ip_address,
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
    device = db.scalar(
        select(Device).where(Device.agent_credential_hash == hash_token(credential))
    )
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
    heartbeat = AgentHeartbeat(
        device_id=device.id,
        agent_version=payload.agent_version,
        health_status="healthy",
        safe_metadata={
            "device_uid": payload.device_uid,
            "hostname": payload.hostname,
            "operating_system": payload.operating_system,
            "os_version": payload.os_version,
            "architecture": payload.architecture,
            "source_ip": source_ip,
        },
    )
    db.add(heartbeat)
    db.flush()
    return heartbeat


def refresh_offline_devices(db: Session) -> int:
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.agent_offline_threshold_seconds)
    records = list(
        db.scalars(
            select(Device).where(
                Device.last_seen_at.is_not(None),
                Device.connection_status != "offline",
            )
        ).all()
    )
    changed = 0
    for device in records:
        if utc_aware(device.last_seen_at) <= cutoff:
            device.connection_status = "offline"
            changed += 1
    if changed:
        db.flush()
    return changed


def validate_department_for_assignment(
    db: Session,
    department_id,
) -> Department:
    department = db.get(Department, department_id)
    if not department or department.status != "active":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "department_unavailable", "message": "Choose an active department"},
        )
    return department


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
    department = validate_department_for_assignment(db, payload.department_id)
    employee = db.scalar(select(Employee).where(Employee.employee_code == payload.employee_code))
    if employee:
        employee.display_name = payload.display_name
        employee.department_id = department.id
        employee.status = "active"
    else:
        employee = Employee(
            employee_code=payload.employee_code,
            display_name=payload.display_name,
            department_id=department.id,
        )
        db.add(employee)
        db.flush()
    assignment = DeviceAssignment(
        device_id=device.id,
        employee_id=employee.id,
        department_id=department.id,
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
    department = validate_department_for_assignment(db, payload.department_id)
    employee = db.scalar(select(Employee).where(Employee.employee_code == payload.employee_code))
    if employee:
        employee.display_name = payload.display_name
        employee.department_id = department.id
        employee.status = "active"
    else:
        employee = Employee(
            employee_code=payload.employee_code,
            display_name=payload.display_name,
            department_id=department.id,
        )
        db.add(employee)
        db.flush()
    assignment.employee_id = employee.id
    assignment.department_id = department.id
    db.flush()
    return assignment, employee
