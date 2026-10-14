import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.entities import Department, Employee


def list_departments(
    db: Session, allowed_ids: set[uuid.UUID] | None = None
) -> list[tuple[Department, int]]:
    statement = (
        select(Department, func.count(Employee.id))
        .outerjoin(Employee)
        .group_by(Department.id)
        .order_by(Department.name)
    )
    if allowed_ids is not None:
        statement = statement.where(Department.id.in_(allowed_ids))
    return list(db.execute(statement).all())


def get_department(db: Session, department_id: uuid.UUID) -> Department | None:
    return db.get(Department, department_id)


def name_or_code_exists(
    db: Session,
    *,
    name: str,
    code: str | None,
    excluding: uuid.UUID | None = None,
) -> bool:
    conditions = [func.lower(Department.name) == name.lower()]
    if code:
        conditions.append(func.lower(Department.code) == code.lower())
    statement = select(Department.id).where(or_(*conditions))
    if excluding:
        statement = statement.where(Department.id != excluding)
    return db.scalar(statement) is not None


def employee_count(db: Session, department_id: uuid.UUID) -> int:
    statement = select(func.count(Employee.id)).where(Employee.department_id == department_id)
    return db.scalar(statement) or 0
