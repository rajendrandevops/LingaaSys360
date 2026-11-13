import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.entities import Device, DeviceAssignment, Employee


def device_options():
    return (
        joinedload(Device.assignments).joinedload(DeviceAssignment.employee),
        joinedload(Device.assignments).joinedload(DeviceAssignment.department),
    )


def list_devices(
    db: Session,
    *,
    employee_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    q: str | None = None,
    allowed_departments: set[uuid.UUID] | None = None,
) -> list[Device]:
    statement = select(Device).options(*device_options()).order_by(Device.hostname)
    if allowed_departments is not None:
        scoped = select(DeviceAssignment.device_id).where(
            DeviceAssignment.unassigned_at.is_(None),
            DeviceAssignment.department_id.in_(allowed_departments),
        )
        statement = statement.where(Device.id.in_(scoped))
    if employee_id or department_id:
        active = select(DeviceAssignment.device_id).where(DeviceAssignment.unassigned_at.is_(None))
        if employee_id:
            active = active.where(DeviceAssignment.employee_id == employee_id)
        if department_id:
            active = active.where(DeviceAssignment.department_id == department_id)
        statement = statement.where(Device.id.in_(active))
    if q:
        pattern = f"%{q.strip()}%"
        predicates = [
            Device.device_uid.ilike(pattern),
            Device.hostname.ilike(pattern),
            Device.ip_address.ilike(pattern),
            Device.id.in_(
                select(DeviceAssignment.device_id)
                .join(Employee, DeviceAssignment.employee_id == Employee.id)
                .where(
                    DeviceAssignment.unassigned_at.is_(None),
                    or_(Employee.employee_code.ilike(pattern), Employee.ec_number.ilike(pattern)),
                )
            ),
        ]
        try:
            predicates.append(Device.id == uuid.UUID(q.strip()))
        except ValueError:
            pass
        statement = statement.where(or_(*predicates))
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


def list_employees(
    db: Session, allowed_departments: set[uuid.UUID] | None = None
) -> list[Employee]:
    statement = (
        select(Employee)
        .options(
            joinedload(Employee.department),
            joinedload(Employee.assignments).joinedload(DeviceAssignment.device),
        )
        .order_by(Employee.employee_code)
    )
    if allowed_departments is not None:
        statement = statement.where(Employee.department_id.in_(allowed_departments))
    return list(db.scalars(statement).unique().all())


def get_employee_by_code(db: Session, employee_code: str) -> Employee | None:
    statement = (
        select(Employee)
        .where(Employee.employee_code == employee_code)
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


def active_assigned_device_count(db: Session, employee_id: uuid.UUID) -> int:
    """Return the number of devices currently assigned to an employee."""
    return len(
        db.scalars(
            select(DeviceAssignment.device_id).where(
                DeviceAssignment.employee_id == employee_id,
                DeviceAssignment.unassigned_at.is_(None),
            )
        ).all()
    )


def update_employee(
    db: Session,
    *,
    employee_id: uuid.UUID,
    employee_code: str | None = None,
    display_name: str | None = None,
    ec_number: str | None = None,
    category: str | None = None,
    department_id: uuid.UUID | None = None,
    status: str | None = None,
    display_name_set: bool = False,
    ec_number_set: bool = False,
) -> Employee:
    """Persist updated employee attributes without modifying identity.

    Uniqueness of employee_code and ec_number is checked against all other
    records so a transfer does not collide with an existing entry. The
    primary key and device-assignment history are never touched.

    Department changes are blocked when the employee has active device
    assignments. This preserves the device-assignment invariant that a
    device's department must match its employee's department.
    """
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise ValueError("Employee was not found")

    if employee_code is not None and employee_code != employee.employee_code:
        if db.scalar(
            select(Employee.id)
            .where(Employee.employee_code == employee_code)
            .where(Employee.id != employee_id)
        ):
            raise ValueError("Employee ID already exists")

    if ec_number is not None and ec_number != (employee.ec_number or ""):
        if db.scalar(
            select(Employee.id)
            .where(Employee.ec_number == ec_number)
            .where(Employee.id != employee_id)
        ):
            raise ValueError("EC number already exists")

    if department_id is not None and department_id != employee.department_id:
        if active_assigned_device_count(db, employee_id) > 0:
            raise ValueError("Department transfer blocked: employee has active device assignments")

    if employee_code is not None:
        employee.employee_code = employee_code
    if display_name is not None or display_name_set:
        employee.display_name = display_name
    if ec_number is not None or ec_number_set:
        employee.ec_number = ec_number
    if category is not None:
        employee.category = category
    if department_id is not None:
        employee.department_id = department_id
    if status is not None:
        employee.status = status

    db.flush()
    db.refresh(employee)
    return employee
