from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.domains.auth.department_scope import allowed_departments
from app.domains.auth.dependencies import require_permissions
from app.domains.auth.service import user_permissions
from app.models.entities import Device, DeviceAssignment, Employee, User

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
def search(
    q: str = Query(min_length=2, max_length=120),
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:view")),
):
    pattern = f"%{q.strip()}%"
    allowed = allowed_departments(db, user)
    employee_scope = [] if allowed is None else [Employee.department_id.in_(allowed)]
    device_scope = [] if allowed is None else [
        Device.id.in_(
            select(DeviceAssignment.device_id).where(
                DeviceAssignment.unassigned_at.is_(None),
                DeviceAssignment.department_id.in_(allowed),
            )
        )
    ]
    employees = (
        db.scalars(
            select(Employee)
            .where(*employee_scope)
            .where(
                or_(
                    Employee.employee_code.ilike(pattern),
                    Employee.ec_number.ilike(pattern),
                    Employee.display_name.ilike(pattern),
                )
            )
            .order_by(Employee.employee_code)
            .limit(8)
        ).all()
        if user.is_super_admin or "employees:view" in user_permissions(user)
        else []
    )
    devices = db.scalars(
        select(Device)
        .where(*device_scope)
        .where(
            or_(
                Device.device_uid.ilike(pattern),
                Device.hostname.ilike(pattern),
                Device.ip_address.ilike(pattern),
            )
        )
        .order_by(Device.hostname)
        .limit(8)
    ).all()
    results = [
        {
            "id": str(item.id),
            "kind": "employee",
            "title": item.employee_code,
            "subtitle": " · ".join(part for part in [item.ec_number, item.display_name] if part)
            or "Employee record",
            "href": f"/employees/{item.id}",
        }
        for item in employees
    ]
    results.extend(
        {
            "id": str(item.id),
            "kind": "device",
            "title": item.hostname,
            "subtitle": item.ip_address or item.device_uid,
            "href": f"/devices?device={item.id}",
        }
        for item in devices
    )
    return {"data": results}
