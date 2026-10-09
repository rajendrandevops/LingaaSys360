from dataclasses import dataclass
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models.entities import (
    ActivityEvent,
    AgentHeartbeat,
    ApplicationUsage,
    AttendanceRecord,
    Department,
    Device,
    DeviceAssignment,
    DomainUsage,
    Employee,
    ObservedUserSession,
    ScreenshotMetadata,
    UsageObservation,
    UsbEvent,
    User,
)

SMOKE_DEPARTMENT_NAME: Final = "Tech Infra"
SMOKE_EMPLOYEE_CODE: Final = "TEST-001"
SMOKE_EMPLOYEE_NAME: Final = "Test Employee"
SMOKE_DEVICE_UID: Final = "TEST-DEVICE-001"
SMOKE_DEVICE_HOSTNAME: Final = "test-device-001"
LOCAL_ENVIRONMENTS: Final = {"development", "dev", "local", "test"}
TELEMETRY_MODELS: Final = (
    AttendanceRecord,
    ActivityEvent,
    ApplicationUsage,
    DomainUsage,
    UsbEvent,
    ScreenshotMetadata,
    AgentHeartbeat,
    ObservedUserSession,
    UsageObservation,
)


class SmokeFixtureError(RuntimeError):
    """Raised when the local smoke fixture cannot be created safely."""


@dataclass(frozen=True)
class SmokeFixtureResult:
    department_id: str
    employee_id: str
    device_id: str
    assignment_id: str
    created_department: bool
    created_employee: bool
    created_device: bool
    created_assignment: bool
    telemetry_rows_created: int


def ensure_local_environment(environment: str) -> None:
    normalized = environment.strip().lower()
    if normalized not in LOCAL_ENVIRONMENTS:
        raise SmokeFixtureError(
            "Smoke fixture refused: LINGAASYS_ENVIRONMENT must be a local "
            "development or test value."
        )


def active_super_admin(db: Session) -> User:
    users = list(
        db.scalars(
            select(User).where(
                User.is_super_admin.is_(True),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        ).all()
    )
    if len(users) != 1:
        raise SmokeFixtureError(
            "Smoke fixture refused: expected exactly one active Super Admin "
            "to record the device assignment actor."
        )
    return users[0]


def telemetry_row_count(db: Session) -> int:
    total = 0
    for model in TELEMETRY_MODELS:
        total += db.scalar(select(func.count()).select_from(model)) or 0
    return total


def active_assignment_for_device(db: Session, device: Device) -> DeviceAssignment | None:
    return db.scalar(
        select(DeviceAssignment).where(
            DeviceAssignment.device_id == device.id,
            DeviceAssignment.unassigned_at.is_(None),
        )
    )


def active_assignments_for_employee(db: Session, employee: Employee) -> list[DeviceAssignment]:
    return list(
        db.scalars(
            select(DeviceAssignment).where(
                DeviceAssignment.employee_id == employee.id,
                DeviceAssignment.unassigned_at.is_(None),
            )
        ).all()
    )


def create_employee_smoke_fixture(
    db: Session, *, environment: str | None = None
) -> SmokeFixtureResult:
    ensure_local_environment(environment or get_settings().environment)
    actor = active_super_admin(db)
    telemetry_before = telemetry_row_count(db)

    department = db.scalar(
        select(Department).where(Department.name == SMOKE_DEPARTMENT_NAME)
    )
    created_department = department is None
    if department is None:
        department = Department(
            name=SMOKE_DEPARTMENT_NAME,
            description="LOCAL DEVELOPMENT smoke-test department.",
            status="active",
        )
        db.add(department)
        db.flush()

    employee = db.scalar(
        select(Employee).where(Employee.employee_code == SMOKE_EMPLOYEE_CODE)
    )
    created_employee = employee is None
    if employee is None:
        employee = Employee(
            employee_code=SMOKE_EMPLOYEE_CODE,
            display_name=SMOKE_EMPLOYEE_NAME,
            department_id=department.id,
            status="active",
        )
        db.add(employee)
    else:
        employee.display_name = SMOKE_EMPLOYEE_NAME
        employee.department_id = department.id
        employee.status = "active"
    db.flush()

    device = db.scalar(select(Device).where(Device.device_uid == SMOKE_DEVICE_UID))
    created_device = device is None
    if device is None:
        device = Device(
            device_uid=SMOKE_DEVICE_UID,
            hostname=SMOKE_DEVICE_HOSTNAME,
            enrollment_status="assigned",
            connection_status="offline",
        )
        db.add(device)
    else:
        device.hostname = SMOKE_DEVICE_HOSTNAME
        device.enrollment_status = "assigned"
    db.flush()

    active_device_assignment = active_assignment_for_device(db, device)
    if (
        active_device_assignment is not None
        and active_device_assignment.employee_id != employee.id
    ):
        raise SmokeFixtureError(
            "Smoke fixture refused: TEST-DEVICE-001 is already actively "
            "assigned to a different employee."
        )

    active_employee_assignments = active_assignments_for_employee(db, employee)
    non_fixture_assignments = [
        item for item in active_employee_assignments if item.device_id != device.id
    ]
    if non_fixture_assignments:
        raise SmokeFixtureError(
            "Smoke fixture refused: Test Employee already has another active "
            "device assignment."
        )

    assignment = active_device_assignment
    created_assignment = assignment is None
    if assignment is None:
        assignment = DeviceAssignment(
            device_id=device.id,
            employee_id=employee.id,
            department_id=department.id,
            assigned_by_user_id=actor.id,
        )
        db.add(assignment)
    else:
        assignment.department_id = department.id
    db.flush()

    telemetry_after = telemetry_row_count(db)
    telemetry_created = telemetry_after - telemetry_before
    if telemetry_created:
        raise SmokeFixtureError("Smoke fixture attempted to create telemetry rows.")

    return SmokeFixtureResult(
        department_id=str(department.id),
        employee_id=str(employee.id),
        device_id=str(device.id),
        assignment_id=str(assignment.id),
        created_department=created_department,
        created_employee=created_employee,
        created_device=created_device,
        created_assignment=created_assignment,
        telemetry_rows_created=telemetry_created,
    )


def main() -> int:
    try:
        with SessionLocal() as db:
            with db.begin():
                result = create_employee_smoke_fixture(db)
        print("Local employee smoke fixture is ready.")
        print(f"Department: {SMOKE_DEPARTMENT_NAME} ({result.department_id})")
        print(
            f"Employee: {SMOKE_EMPLOYEE_NAME} / {SMOKE_EMPLOYEE_CODE} "
            f"({result.employee_id})"
        )
        print(f"Device: {SMOKE_DEVICE_UID} ({result.device_id})")
        print(f"Assignment: {SMOKE_EMPLOYEE_CODE} -> {SMOKE_DEVICE_UID}")
        print("Employee email skipped: Employee schema does not persist email.")
        print("Monitoring telemetry created: NO")
        return 0
    except SmokeFixtureError as exc:
        print(str(exc))
        return 2
    except SQLAlchemyError:
        print("Smoke fixture failed: local database connection or transaction failed.")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
