import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.database import get_db
from app.domains.auth.department_scope import allowed_departments, require_department_scope
from app.domains.auth.dependencies import request_ip, require_permissions
from app.domains.departments import repository
from app.domains.departments.schemas import DepartmentCreate, DepartmentRead, DepartmentUpdate
from app.models.entities import Department, DeviceAssignment, User, UserDepartmentAssignment

router = APIRouter(prefix="/departments", tags=["departments"])


def serialize(department: Department, count: int = 0) -> dict:
    data = DepartmentRead.model_validate(department).model_dump()
    data["employee_count"] = count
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
    return {"data": [serialize(item, count) for item, count in rows]}


@router.get("/{department_id}")
def show(
    department_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("departments:view")),
):
    require_department_scope(db, user, department_id)
    department = require_department(db, department_id)
    return {"data": serialize(department, repository.employee_count(db, department.id))}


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
        target_type="department",
        target_id=str(department.id),
        source_ip=request_ip(request),
    )
    db.commit()
    db.refresh(department)
    return {"data": serialize(department)}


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
        target_type="department",
        target_id=str(department.id),
        source_ip=request_ip(request),
    )
    db.commit()
    db.refresh(department)
    count = repository.employee_count(db, department.id)
    return {"data": serialize(department, count)}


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
            {"code": "department_history_in_use", "message": "Department has device assignment history and cannot be deleted"},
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
    record_audit(
        db,
        action="department.deleted",
        actor=user,
        target_type="department",
        target_id=str(department.id),
        source_ip=request_ip(request),
    )
    db.delete(department)
    db.commit()
