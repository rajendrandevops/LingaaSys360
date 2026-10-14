"""Fail-closed department access based on explicit database assignments."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import User, UserDepartmentAssignment


def allowed_departments(db: Session, user: User) -> set[uuid.UUID] | None:
    """None means root scope; an empty set denies all department data."""
    if user.is_super_admin:
        return None
    return set(
        db.scalars(
            select(UserDepartmentAssignment.department_id).where(
                UserDepartmentAssignment.user_id == user.id
            )
        ).all()
    )


def require_department_scope(db: Session, user: User, department_id: uuid.UUID) -> None:
    allowed = allowed_departments(db, user)
    if allowed is not None and department_id not in allowed:
        # Do not disclose whether an unrelated object exists.
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "not_found", "message": "Record was not found"},
        )


def require_root_for_unassigned(user: User) -> None:
    if not user.is_super_admin:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "not_found", "message": "Record was not found"},
        )
