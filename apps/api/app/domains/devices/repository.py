import uuid

from sqlalchemy import exists, select
from sqlalchemy.orm import Session, joinedload

from app.models.entities import Device, DeviceAssignment, Employee


def device_options():
    return (
        joinedload(Device.assignments).joinedload(DeviceAssignment.employee),
        joinedload(Device.assignments).joinedload(DeviceAssignment.department),
    )


def list_devices(db: Session) -> list[Device]:
    statement = select(Device).options(*device_options()).order_by(Device.hostname)
    return list(db.scalars(statement).unique().all())


def get_device(db: Session, device_id: uuid.UUID) -> Device | None:
    statement = (
        select(Device)
        .where(Device.id == device_id)
        .options(*device_options())
        .execution_options(populate_existing=True)
    )
    return db.scalar(statement)


def active_assignment(device: Device) -> DeviceAssignment | None:
    return next((item for item in device.assignments if item.unassigned_at is None), None)


def list_assigned_employees(db: Session) -> list[Employee]:
    active = exists().where(
        DeviceAssignment.employee_id == Employee.id,
        DeviceAssignment.unassigned_at.is_(None),
    )
    statement = (
        select(Employee)
        .where(active)
        .options(
            joinedload(Employee.department),
            joinedload(Employee.assignments).joinedload(DeviceAssignment.device),
        )
        .order_by(Employee.display_name)
    )
    return list(db.scalars(statement).unique().all())


def get_assigned_employee(db: Session, employee_code: str) -> Employee | None:
    active = exists().where(
        DeviceAssignment.employee_id == Employee.id,
        DeviceAssignment.unassigned_at.is_(None),
    )
    statement = (
        select(Employee)
        .where(Employee.employee_code == employee_code, active)
        .options(
            joinedload(Employee.department),
            joinedload(Employee.assignments).joinedload(DeviceAssignment.device),
        )
    )
    return db.scalar(statement)


def get_employee_by_id(db: Session, employee_id: uuid.UUID) -> Employee | None:
    """Resolve a single employee by database primary key.

    Unlike `get_assigned_employee`, this is keyed by the stable internal
    identity rather than a mutable code, and it returns the employee record
    even when no device is currently assigned.
    """
    return db.scalar(
        select(Employee)
        .where(Employee.id == employee_id)
        .options(
            joinedload(Employee.department),
            joinedload(Employee.assignments).joinedload(DeviceAssignment.device),
        )
        .execution_options(populate_existing=True)
    )


def active_assignments(employee: Employee) -> list[DeviceAssignment]:
    return sorted(
        (item for item in employee.assignments if item.unassigned_at is None),
        key=lambda item: item.assigned_at,
    )
