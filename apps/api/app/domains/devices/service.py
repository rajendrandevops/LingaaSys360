import secrets
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_token
from app.domains.auth.service import utc_aware
from app.domains.devices.schemas import AgentHeartbeatIn, AssignmentCreate, EnrollmentConsume
from app.models.entities import (
    AgentEnrollment,
    AgentHeartbeat,
    AgentUninstallAuthorization,
    Device,
    DeviceAssignment,
    Employee,
    User,
)

AGENT_AUTH_SCHEME = "lingaasys360-agent"
EMPLOYEE_AGENT_DEVICE_LIMIT = 5
ENROLLMENT_LIFETIME = timedelta(minutes=20)
UNINSTALL_AUTHORIZATION_LIFETIME = timedelta(minutes=5)


def create_enrollment(
    db: Session, user: User, *, replacement_device_id=None
) -> tuple[AgentEnrollment, str]:
    raw_token = secrets.token_urlsafe(48)
    enrollment = AgentEnrollment(
        token_hash=hash_token(raw_token),
        created_by_user_id=user.id,
        device_id=replacement_device_id,
        expires_at=datetime.now(UTC) + ENROLLMENT_LIFETIME,
    )
    db.add(enrollment)
    db.flush()
    return enrollment, raw_token


def create_employee_enrollment(
    db: Session, user: User, *, employee_id
) -> tuple[AgentEnrollment, str]:
    employee = db.scalar(select(Employee).where(Employee.id == employee_id).with_for_update())
    if (
        not employee
        or employee.status != "active"
        or not employee.department
        or employee.department.status != "active"
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "employee_unavailable", "message": "This employee cannot enroll endpoints"},
        )
    assigned_count = (
        db.scalar(
            select(func.count())
            .select_from(DeviceAssignment)
            .where(
                DeviceAssignment.employee_id == employee.id,
                DeviceAssignment.unassigned_at.is_(None),
            )
        )
        or 0
    )
    remaining = EMPLOYEE_AGENT_DEVICE_LIMIT - assigned_count
    if remaining <= 0:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "employee_device_limit",
                "message": "This employee has reached the endpoint limit",
            },
        )
    now = datetime.now(UTC)
    active = db.scalars(
        select(AgentEnrollment)
        .where(
            AgentEnrollment.employee_id == employee.id,
            AgentEnrollment.revoked_at.is_(None),
            AgentEnrollment.consumed_at.is_(None),
        )
        .with_for_update()
    ).all()
    for previous in active:
        previous.revoked_at = now
    raw_token = secrets.token_urlsafe(48)
    enrollment = AgentEnrollment(
        token_hash=hash_token(raw_token),
        created_by_user_id=user.id,
        employee_id=employee.id,
        department_id=employee.department_id,
        expires_at=now + ENROLLMENT_LIFETIME,
        max_uses=remaining,
        used_count=0,
    )
    db.add(enrollment)
    db.flush()
    return enrollment, raw_token


def employee_enrollment_status(enrollment: AgentEnrollment, *, now=None) -> str:
    now = now or datetime.now(UTC)
    if enrollment.revoked_at:
        return "revoked"
    if enrollment.consumed_at or enrollment.used_count >= enrollment.max_uses:
        return "used"
    if utc_aware(enrollment.expires_at) <= now:
        return "expired"
    return "active"


def revoke_employee_enrollment(db: Session, enrollment: AgentEnrollment) -> None:
    if employee_enrollment_status(enrollment) != "active":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "enrollment_not_active", "message": "Enrollment is no longer active"},
        )
    enrollment.revoked_at = datetime.now(UTC)


def create_uninstall_authorization(
    db: Session, *, device: Device, user: User
) -> tuple[AgentUninstallAuthorization, str]:
    if not device.agent_credential_hash:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "agent_credential_unavailable",
                "message": "This endpoint has no active Agent credential",
            },
        )
    now = datetime.now(UTC)
    pending = db.scalars(
        select(AgentUninstallAuthorization)
        .where(
            AgentUninstallAuthorization.device_id == device.id,
            AgentUninstallAuthorization.revoked_at.is_(None),
            AgentUninstallAuthorization.used_at.is_(None),
        )
        .with_for_update()
    ).all()
    for old in pending:
        old.revoked_at = now
    code = secrets.token_urlsafe(32)
    grant = AgentUninstallAuthorization(
        code_hash=hash_token(code),
        device_id=device.id,
        credential_hash=device.agent_credential_hash,
        created_by_user_id=user.id,
        created_at=now,
        expires_at=now + UNINSTALL_AUTHORIZATION_LIFETIME,
    )
    db.add(grant)
    db.flush()
    return grant, code


def consume_uninstall_authorization(
    db: Session, *, device: Device, authorization_code: str
) -> bool:
    grant = db.scalar(
        select(AgentUninstallAuthorization)
        .where(AgentUninstallAuthorization.code_hash == hash_token(authorization_code))
        .with_for_update()
    )
    now = datetime.now(UTC)
    if (
        not grant
        or grant.device_id != device.id
        or grant.revoked_at
        or grant.used_at
        or utc_aware(grant.expires_at) <= now
        or not device.agent_credential_hash
        or grant.credential_hash != device.agent_credential_hash
    ):
        return False
    # Legacy grants cannot prove session/policy generation. At least retire them
    # when their recorded issuer has lost current authority. Do not grant MSI
    # readiness from this narrower check; the durable v2 contract is still absent.
    issuer = db.scalar(
        select(User)
        .where(User.id == grant.created_by_user_id)
        .execution_options(populate_existing=True)
    )
    if (
        not issuer
        or not issuer.is_active
        or not issuer.is_super_admin
        or issuer.deleted_at is not None
        or issuer.password_change_required
    ):
        grant.revoked_at = now
        return False
    grant.used_at = now
    return True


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
        or enrollment.used_count >= enrollment.max_uses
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
    employee = None
    if enrollment.employee_id:
        employee = db.scalar(
            select(Employee).where(Employee.id == enrollment.employee_id).with_for_update()
        )
        if (
            not employee
            or employee.status != "active"
            or employee.department_id != enrollment.department_id
            or not employee.department
            or employee.department.status != "active"
        ):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {
                    "code": "employee_unavailable",
                    "message": "Enrollment employee scope is no longer valid",
                },
            )
        assigned_count = (
            db.scalar(
                select(func.count())
                .select_from(DeviceAssignment)
                .where(
                    DeviceAssignment.employee_id == employee.id,
                    DeviceAssignment.unassigned_at.is_(None),
                )
            )
            or 0
        )
        if assigned_count >= EMPLOYEE_AGENT_DEVICE_LIMIT:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                {
                    "code": "employee_device_limit",
                    "message": "This employee has reached the endpoint limit",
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
            enrollment_status="assigned" if employee else "unassigned",
            connection_status="offline",
        )
        db.add(device)
    db.flush()
    if employee:
        db.add(
            DeviceAssignment(
                device_id=device.id,
                employee_id=employee.id,
                department_id=employee.department_id,
                assigned_by_user_id=enrollment.created_by_user_id,
            )
        )
    else:
        enrollment.device_id = device.id
    enrollment.used_count += 1
    if enrollment.used_count >= enrollment.max_uses:
        enrollment.consumed_at = now
    return device, raw_credential


def credential_from_authorization(value: str) -> str | None:
    parts = value.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != AGENT_AUTH_SCHEME:
        return None
    return parts[1].strip() or None


def authenticate_agent_credential(db: Session, credential: str | None) -> Device:
    if not credential:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            {"code": "agent_not_authenticated", "message": "Agent authentication required"},
        )
    # Serialize per-device receipts (and credential revocation) in PostgreSQL.
    device = db.scalar(
        select(Device)
        .where(Device.agent_credential_hash == hash_token(credential))
        .with_for_update()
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
    if device.last_seen_at is not None and now <= utc_aware(device.last_seen_at):
        # Windows wall-clock resolution can tie successive receipts. Preserve
        # ordering without relying on random heartbeat UUIDs as a tie breaker.
        now = utc_aware(device.last_seen_at) + timedelta(microseconds=1)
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
        received_at=now,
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
