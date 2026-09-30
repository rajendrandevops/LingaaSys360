from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.domains.auth.dependencies import require_permissions
from app.domains.auth.service import user_permissions
from app.models.entities import Device, Employee, User

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
def search(
    q: str = Query(min_length=2, max_length=120),
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("devices:view")),
):
    pattern = f"%{q.strip()}%"
    employees = db.scalars(
        select(Employee)
        .where(
            or_(
                Employee.employee_code.ilike(pattern),
                Employee.display_name.ilike(pattern),
            )
        )
        .order_by(Employee.display_name)
        .limit(8)
    ).all() if user.is_super_admin or "employees:view" in user_permissions(user) else []
    devices = db.scalars(
        select(Device)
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
            "title": item.display_name,
            "subtitle": item.employee_code,
            "href": f"/employees?employee={item.employee_code}",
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
