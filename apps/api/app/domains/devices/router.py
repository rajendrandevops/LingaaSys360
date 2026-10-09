import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.domains.auth.dependencies import request_ip, require_permissions
from app.domains.devices import repository, service
from app.domains.devices.schemas import (
    AgentHeartbeatIn,
    AgentHeartbeatRead,
    AssignmentCreate,
    EnrollmentAuthorizationRead,
    EnrollmentConsume,
    EnrollmentConsumeRead,
)
from app.models.entities import Device, DeviceAssignment, Employee, User

router = APIRouter(tags=["devices"])


def agent_credential_from_request(request: Request) -> str | None:
    value = request.headers.get("authorization", "")
    parts = value.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != service.AGENT_AUTH_SCHEME:
        return None
    credential = parts[1].strip()
    return credential or None


def require_device(db: Session, device_id: uuid.UUID) -> Device:
    device = repository.get_device(db, device_id)
    if not device:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "device_not_found", "message": "Device was not found"},
        )
    return device


def serialize_device(device: Device) -> dict:
    assignment = repository.active_assignment(device)
    history = [
        {
            "id": item.id,
            "employee_code": item.employee.employee_code,
            "employee_name": item.employee.display_name,
            "department_id": item.department_id,
            "department_name": item.department.name,
            "assigned_at": item.assigned_at,
            "unassigned_at": item.unassigned_at,
        }
        for item in sorted(device.assignments, key=lambda row: row.assigned_at, reverse=True)
    ]
    return {
        "id": device.id,
        "device_uid": device.device_uid,
        "hostname": device.hostname,
        "ip_address": device.ip_address,
        "operating_system": device.operating_system,
        "agent_version": device.agent_version,
        "enrollment_status": device.enrollment_status,
        "connection_status": device.connection_status,
        "first_seen_at": device.first_seen_at,
        "last_seen_at": device.last_seen_at,
        "employee_id": assignment.employee_id if assignment else None,
        "employee_code": assignment.employee.employee_code if assignment else None,
        "employee_name": assignment.employee.display_name if assignment else None,
        "department_id": assignment.department_id if assignment else None,
        "department_name": assignment.department.name if assignment else None,
        "assigned_at": assignment.assigned_at if assignment else None,
        "assignment_history": history,
    }


def serialize_employee(employee: Employee) -> dict:
    assignments = [item for item in employee.assignments if item.unassigned_at is None]
    return {
        "id": employee.id,
        "employee_code": employee.employee_code,
        "display_name": employee.display_name,
        "department_id": employee.department_id,
        "department_name": employee.department.name,
        "status": employee.status,
        "device_ids": [item.device_id for item in assignments],
        "device_hostnames": [item.device.hostname for item in assignments],
    }


def serialize_employee_device(assignment: DeviceAssignment) -> dict:
    device = assignment.device
    return {
        "id": device.id,
        "device_uid": device.device_uid,
        "hostname": device.hostname,
        "ip_address": device.ip_address,
        "operating_system": device.operating_system,
        "agent_version": device.agent_version,
        "enrollment_status": device.enrollment_status,
        "connection_status": device.connection_status,
        "first_seen_at": device.first_seen_at,
        "last_seen_at": device.last_seen_at,
        "assigned_at": assignment.assigned_at,
        "assignment_status": "assigned",
    }


def serialize_employee_detail(employee: Employee) -> dict:
    """Employee 360 profile, keyed off the database primary key.

    Only persisted columns are surfaced. No monitoring telemetry is invented;
    sections that depend on future agent collection stay empty.
    """
    assignments = repository.active_assignments(employee)
    department = employee.department
    return {
        "id": employee.id,
        "employee_code": employee.employee_code,
        "display_name": employee.display_name,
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
        "devices": [serialize_employee_device(item) for item in assignments],
    }


@router.post("/agent-enrollments", status_code=status.HTTP_201_CREATED)
def create_enrollment(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("agents:configure")),
):
    enrollment, raw_token = service.create_enrollment(db, user)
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
        agent_credential=raw_credential,
    )
    return {"data": response.model_dump()}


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
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("devices:view")),
):
    if service.refresh_offline_devices(db):
        db.commit()
    return {"data": [serialize_device(item) for item in repository.list_devices(db)]}


@router.get("/devices/{device_id}")
def device(
    device_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("devices:view")),
):
    if service.refresh_offline_devices(db):
        db.commit()
    return {"data": serialize_device(require_device(db, device_id))}


@router.post("/devices/{device_id}/assignment", status_code=status.HTTP_201_CREATED)
def assign(
    device_id: uuid.UUID,
    payload: AssignmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:edit")),
):
    device = require_device(db, device_id)
    assignment, employee = service.assign_device(
        db,
        device=device,
        payload=payload,
        user=user,
    )
    record_audit(
        db,
        action="device.assigned",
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
    return {"data": serialize_device(require_device(db, device.id))}


@router.delete("/devices/{device_id}/assignment", status_code=status.HTTP_204_NO_CONTENT)
def unassign(
    device_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:edit")),
):
    device = require_device(db, device_id)
    assignment = repository.active_assignment(device)
    if not assignment:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "device_not_assigned", "message": "Device has no active assignment"},
        )
    assignment.unassigned_at = datetime.now(UTC)
    device.enrollment_status = "unassigned"
    record_audit(
        db,
        action="device.unassigned",
        actor=user,
        target_type="device",
        target_id=str(device.id),
        source_ip=request_ip(request),
        metadata={"employee_id": str(assignment.employee_id)},
    )
    db.commit()


@router.get("/employees")
def employees(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("employees:view")),
):
    records = repository.list_assigned_employees(db)
    return {"data": [serialize_employee(item) for item in records]}


@router.get("/employees/{employee_code}")
def employee(
    employee_code: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("employees:view")),
):
    record = repository.get_assigned_employee(db, employee_code)
    if not record:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "employee_not_found", "message": "Assigned employee was not found"},
        )
    return {"data": serialize_employee(record)}


@router.get("/employees/id/{employee_id}")
def employee_by_id(
    employee_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("employees:view")),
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
    return {"data": serialize_employee_detail(record)}


@router.get("/employees/id/{employee_id}/devices")
def employee_devices_by_id(
    employee_id: uuid.UUID,
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("employees:view")),
):
    """Devices assigned to one employee, scoped by database primary key."""
    record = repository.get_employee_by_id(db, employee_id)
    if not record:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "employee_not_found", "message": "Employee was not found"},
        )
    return {"data": [serialize_employee_device(item) for item in repository.active_assignments(record)]}


@router.put("/devices/{device_id}/assignment")
def update_assignment(
    device_id: uuid.UUID,
    payload: AssignmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:edit")),
):
    device = require_device(db, device_id)
    assignment, employee = service.update_assignment(
        db,
        device=device,
        payload=payload,
    )
    record_audit(
        db,
        action="device.assignment_updated",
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
    return {"data": serialize_device(require_device(db, device.id))}
