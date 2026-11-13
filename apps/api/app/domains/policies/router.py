import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.database import get_db
from app.domains.auth.department_scope import allowed_departments, require_department_scope
from app.domains.auth.dependencies import request_ip, require_permissions
from app.domains.auth.freshness import require_recent_mfa_for_mutation
from app.domains.policies.schemas import PolicyWrite
from app.models.entities import Alert, Department, Policy, PolicyScope, User

router = APIRouter(
    prefix="/policies", tags=["policies"], dependencies=[Depends(require_recent_mfa_for_mutation)]
)


def serialize(db: Session, policy: Policy) -> dict:
    scope = policy.scopes[0] if policy.scopes else None
    department = db.get(Department, scope.department_id) if scope and scope.department_id else None
    return {
        "id": policy.id,
        "name": policy.name,
        "description": policy.description,
        "policy_type": policy.policy_type,
        "target": policy.target,
        "action": policy.action,
        "scope_type": scope.scope_type if scope else "organization",
        "department_id": scope.department_id if scope else None,
        "department_name": department.name if department else None,
        "alert_enabled": policy.alert_enabled,
        "notification_enabled": policy.notification_enabled,
        "is_active": policy.is_active,
        "created_by_user_id": policy.created_by_user_id,
        "created_at": policy.created_at,
        "updated_at": policy.updated_at,
        "enforcement_status": "configuration_only",
    }


def validate_department(db: Session, payload: PolicyWrite) -> None:
    if payload.department_id:
        department = db.get(Department, payload.department_id)
        if not department or department.status != "active":
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                {"code": "department_invalid", "message": "Choose an active department."},
            )


def require_policy(db: Session, policy_id: uuid.UUID) -> Policy:
    policy = db.get(Policy, policy_id)
    if not policy:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Policy not found")
    return policy


def require_policy_scope(db: Session, user: User, policy: Policy) -> None:
    scope = policy.scopes[0] if policy.scopes else None
    if scope is None or scope.department_id is None:
        if not user.is_super_admin:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Policy not found")
    else:
        require_department_scope(db, user, scope.department_id)


def require_write_scope(db: Session, user: User, payload: PolicyWrite) -> None:
    if payload.department_id is None:
        if not user.is_super_admin:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Organization policies require Super Admin"
            )
    else:
        require_department_scope(db, user, payload.department_id)


def validate_conflicts(db, payload, excluding=None):
    if not payload.is_active:
        return
    query = select(Policy.id).where(
        Policy.is_active.is_(True),
        Policy.policy_type == payload.policy_type,
        func.lower(func.coalesce(Policy.target, "")) == (payload.target or "").strip().lower(),
    )
    query = query.where(Policy.scopes.any(PolicyScope.department_id == payload.department_id))
    if excluding:
        query = query.where(Policy.id != excluding)
    if db.scalar(query):
        raise HTTPException(
            409,
            "An active policy already configures this target and scope; edit or deactivate it first",
        )


@router.get("/directory")
def policy_directory(
    q: str = Query(default="", max_length=120),
    status_filter: str = Query(default="all", alias="status", pattern="^(all|enabled|disabled)$"),
    scope: str = Query(default="all", pattern="^(all|organization|department)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("policies:view")),
):
    from app.domains.devices.directory import literal_pattern

    allowed = allowed_departments(db, user)
    filters = [] if allowed is None else [Policy.scopes.any(PolicyScope.department_id.in_(allowed))]
    if q.strip():
        filters.append(
            or_(
                Policy.scopes.any(
                    PolicyScope.department_id.in_(
                        select(Department.id).where(
                            Department.name.ilike(literal_pattern(q), escape="\\")
                        )
                    )
                ),
                *(
                    column.ilike(literal_pattern(q), escape="\\")
                    for column in (
                        Policy.name,
                        Policy.target,
                        Policy.description,
                        Policy.policy_type,
                    )
                ),
            )
        )
    if status_filter != "all":
        filters.append(Policy.is_active.is_(status_filter == "enabled"))
    if scope != "all":
        filters.append(Policy.scopes.any(PolicyScope.scope_type == scope))
    total = db.scalar(select(func.count()).select_from(Policy).where(*filters)) or 0
    records = db.scalars(
        select(Policy)
        .where(*filters)
        .order_by(Policy.updated_at.desc(), Policy.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).unique()
    return {
        "data": {
            "items": [serialize(db, item) for item in records],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    }


@router.get("")
def list_policies(
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("policies:view")),
):
    statement = select(Policy).order_by(Policy.updated_at.desc())
    allowed = allowed_departments(db, user)
    if allowed is not None:
        statement = statement.where(Policy.scopes.any(PolicyScope.department_id.in_(allowed)))
    records = db.scalars(statement).unique().all()
    return {"data": [serialize(db, item) for item in records]}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_policy(
    payload: PolicyWrite,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("policies:create")),
):
    require_write_scope(db, user, payload)
    validate_department(db, payload)
    validate_conflicts(db, payload)
    if db.scalar(select(Policy).where(func.lower(Policy.name) == payload.name.strip().lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Policy name already exists")
    policy = Policy(
        name=payload.name.strip(),
        description=payload.description.strip(),
        policy_type=payload.policy_type,
        target=payload.target.strip().lower() if payload.target else None,
        action=payload.action,
        alert_enabled=payload.alert_enabled,
        notification_enabled=payload.notification_enabled,
        is_active=payload.is_active,
        created_by_user_id=user.id,
        scopes=[
            PolicyScope(
                scope_type=payload.scope_type,
                department_id=payload.department_id,
                scope_identifier=str(payload.department_id) if payload.department_id else None,
            )
        ],
    )
    db.add(policy)
    db.flush()
    record_audit(
        db,
        action="policy.created",
        actor=user,
        department_id=payload.department_id,
        target_type="policy",
        target_id=str(policy.id),
        source_ip=request_ip(request),
        metadata={"scope_type": payload.scope_type},
    )
    db.commit()
    db.refresh(policy)
    return {"data": serialize(db, policy)}


@router.put("/{policy_id}")
def update_policy(
    policy_id: uuid.UUID,
    payload: PolicyWrite,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("policies:edit")),
):
    policy = require_policy(db, policy_id)
    require_policy_scope(db, user, policy)
    previous_department_id = policy.scopes[0].department_id if policy.scopes else None
    require_write_scope(db, user, payload)
    validate_department(db, payload)
    validate_conflicts(db, payload, excluding=policy_id)
    duplicate = db.scalar(
        select(Policy).where(
            func.lower(Policy.name) == payload.name.strip().lower(), Policy.id != policy.id
        )
    )
    if duplicate:
        raise HTTPException(status.HTTP_409_CONFLICT, "Policy name already exists")
    for key in (
        "name",
        "description",
        "policy_type",
        "action",
        "alert_enabled",
        "notification_enabled",
        "is_active",
    ):
        setattr(policy, key, getattr(payload, key))
    policy.target = payload.target.strip().lower() if payload.target else None
    policy.scopes[:] = [
        PolicyScope(
            scope_type=payload.scope_type,
            department_id=payload.department_id,
            scope_identifier=str(payload.department_id) if payload.department_id else None,
        )
    ]
    record_audit(
        db,
        action="policy.updated",
        department_id=payload.department_id
        if payload.department_id == previous_department_id
        else None,
        actor=user,
        target_type="policy",
        target_id=str(policy.id),
        source_ip=request_ip(request),
        metadata={"scope_type": payload.scope_type},
    )
    db.commit()
    db.refresh(policy)
    return {"data": serialize(db, policy)}


@router.delete("/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_policy(
    policy_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("policies:delete")),
):
    policy = require_policy(db, policy_id)
    require_policy_scope(db, user, policy)
    record_audit(
        db,
        action="policy.deleted",
        actor=user,
        target_type="policy",
        target_id=str(policy.id),
        source_ip=request_ip(request),
    )
    if db.scalar(select(Alert.id).where(Alert.policy_id == policy.id).limit(1)):
        raise HTTPException(409, "Policy has alert history; deactivate it instead of deleting it")
    db.delete(policy)
    db.commit()
