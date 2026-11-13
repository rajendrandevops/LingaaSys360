import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.database import Base, get_db
from app.domains.auth.department_scope import allowed_departments, require_department_scope
from app.domains.auth.dependencies import request_ip, require_permissions
from app.domains.departments import repository
from app.domains.departments.schemas import DepartmentCreate, DepartmentRead, DepartmentUpdate
from app.models.entities import (
    Department,
    DeviceAssignment,
    Employee,
    User,
    UserDepartmentAssignment,
)

router = APIRouter(prefix="/departments", tags=["departments"])


def department_dependencies(db: Session, department_id: uuid.UUID) -> list[dict]:
    """Protect every modeled department reference, including historical records."""
    result = []
    for table in Base.metadata.sorted_tables:
        columns = [
            column
            for column in table.columns
            if any(fk.target_fullname == "departments.id" for fk in column.foreign_keys)
        ]
        if columns:
            count = (
                db.scalar(
                    select(func.count())
                    .select_from(table)
                    .where(or_(*(column == department_id for column in columns)))
                )
                or 0
            )
            if count:
                result.append({"name": table.name, "count": count})
    return result


@router.get("/directory")
def directory(
    q: str = Query(default="", max_length=120),
    status_filter: str = Query(default="all", alias="status", pattern="^(all|active|inactive)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("departments:view")),
):
    allowed = allowed_departments(db, user)
    scoped = select(Department.id)
    if allowed is not None:
        scoped = scoped.where(Department.id.in_(allowed))
    total_all = db.scalar(select(func.count()).select_from(scoped.subquery())) or 0
    active = (
        db.scalar(
            select(func.count())
            .select_from(Department)
            .where(Department.id.in_(scoped), Department.status == "active")
        )
        or 0
    )
    filters = [Department.id.in_(scoped)]
    if q.strip():
        pattern = (
            "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        )
        filters.append(
            or_(
                *(
                    column.ilike(pattern, escape="\\")
                    for column in (
                        Department.name,
                        Department.code,
                        Department.manager_name,
                        Department.description,
                    )
                )
            )
        )
    if status_filter != "all":
        filters.append(Department.status == status_filter)
    total = db.scalar(select(func.count()).select_from(Department).where(*filters)) or 0
    statement = (
        select(Department, func.count(Employee.id))
        .outerjoin(Employee)
        .where(*filters)
        .group_by(Department.id)
        .order_by(func.lower(Department.name), Department.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return {
        "data": {
            "items": [serialize(item, count, db=db) for item, count in db.execute(statement)],
            "total": total,
            "page": page,
            "page_size": page_size,
            "counts": {"total": total_all, "active": active, "inactive": total_all - active},
        }
    }


@router.get("/{department_id}/dependencies")
def dependencies(
    department_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("departments:delete")),
):
    require_department_scope(db, user, department_id)
    require_department(db, department_id)
    records = department_dependencies(db, department_id)
    return {"data": {"can_delete": not records, "dependencies": records}}


def serialize(department: Department, count: int = 0, *, db: Session | None = None) -> dict:
    data = DepartmentRead.model_validate(department).model_dump()
    data["employee_count"] = count
    if db is not None:
        data["device_count"] = (
            db.scalar(
                select(func.count())
                .select_from(DeviceAssignment)
                .where(
                    DeviceAssignment.department_id == department.id,
                    DeviceAssignment.unassigned_at.is_(None),
                )
            )
            or 0
        )
    return data


def require_department(db: Session, department_id: uuid.UUID) -> Department:
    department = repository.get_department(db, department_id)
    if not department:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "department_not_found", "message": "Department was not found"},
        )
    return department


@router.get("")
def index(
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("departments:view")),
):
    rows = repository.list_departments(db, allowed_departments(db, user))
    return {"data": [serialize(item, count, db=db) for item, count in rows]}


@router.get("/{department_id}")
def show(
    department_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("departments:view")),
):
    require_department_scope(db, user, department_id)
    department = require_department(db, department_id)
    return {"data": serialize(department, repository.employee_count(db, department.id), db=db)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create(
    payload: DepartmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("departments:create")),
):
    if repository.name_or_code_exists(db, name=payload.name, code=payload.code):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "department_conflict", "message": "Department name or code already exists"},
        )
    department = Department(**payload.model_dump())
    db.add(department)
    db.flush()
    if not user.is_super_admin:
        db.add(
            UserDepartmentAssignment(
                user_id=user.id,
                department_id=department.id,
                assigned_by_user_id=user.id,
            )
        )
    record_audit(
        db,
        action="department.created",
        actor=user,
        department_id=department.id,
        target_type="department",
        target_id=str(department.id),
        source_ip=request_ip(request),
    )
    db.commit()
    db.refresh(department)
    return {"data": serialize(department, db=db)}


@router.patch("/{department_id}")
def update(
    department_id: uuid.UUID,
    payload: DepartmentUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("departments:edit")),
):
    require_department_scope(db, user, department_id)
    department = require_department(db, department_id)
    values = payload.model_dump(exclude_unset=True)
    name = values.get("name", department.name).strip()
    code_value = values.get("code", department.code)
    code = code_value.strip().upper() if code_value else None
    if repository.name_or_code_exists(
        db,
        name=name,
        code=code,
        excluding=department.id,
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "department_conflict", "message": "Department name or code already exists"},
        )
    values["name"] = name
    if "code" in values:
        values["code"] = code
    for key, value in values.items():
        setattr(department, key, value.strip() if isinstance(value, str) else value)
    record_audit(
        db,
        action="department.updated",
        actor=user,
        department_id=department.id,
        target_type="department",
        target_id=str(department.id),
        source_ip=request_ip(request),
    )
    db.commit()
    db.refresh(department)
    count = repository.employee_count(db, department.id)
    return {"data": serialize(department, count, db=db)}


@router.delete("/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(
    department_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("departments:delete")),
):
    require_department_scope(db, user, department_id)
    department = require_department(db, department_id)
    if repository.employee_count(db, department.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "department_in_use", "message": "Remove employee assignments first"},
        )
    if db.scalar(
        select(DeviceAssignment.id).where(DeviceAssignment.department_id == department.id).limit(1)
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "department_history_in_use",
                "message": "Department has device assignment history and cannot be deleted",
            },
        )
    if db.scalar(
        select(UserDepartmentAssignment.user_id).where(
            UserDepartmentAssignment.department_id == department.id
        )
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "department_access_in_use", "message": "Remove user access assignments first"},
        )
    if department_dependencies(db, department.id):
        raise HTTPException(
            409,
            {
                "code": "department_dependencies",
                "message": "Department is referenced by protected configuration or historical records. Deactivate it instead of deleting it.",
            },
        )
    record_audit(
        db,
        action="department.deleted",
        actor=user,
        department_id=department.id,
        target_type="department",
        target_id=str(department.id),
        source_ip=request_ip(request),
    )
    db.delete(department)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            {
                "code": "department_dependencies",
                "message": "Department is still referenced. Refresh dependency details; no deletion was performed.",
            },
        ) from None
