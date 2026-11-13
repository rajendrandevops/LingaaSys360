import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.audit import record_audit, redact_metadata
from app.core.database import get_db
from app.core.security import (
    effective_password_policy,
    hash_password,
    password_policy_errors,
    roles_are_privileged,
    user_password_policy,
)
from app.domains.admin.schemas import (
    PasswordReset,
    RoleWrite,
    UserCreate,
    UserDepartmentAccess,
    UserUpdate,
)
from app.domains.auth.dependencies import request_ip, require_permissions, require_super_admin
from app.domains.auth.freshness import require_recent_mfa_for_mutation
from app.domains.auth.recovery import reset_user_two_factor
from app.domains.auth.service import (
    BASE_PERMISSIONS,
    password_expiry_for,
    user_payload,
    user_permissions,
    utc_aware,
)
from app.domains.auth.state import invalidate_security, lock_user
from app.models.entities import (
    AuditLog,
    AuthSession,
    Department,
    PendingAuthentication,
    Permission,
    RecoveryCode,
    Role,
    TotpEnrollment,
    User,
    UserDepartmentAssignment,
)

router = APIRouter(
    prefix="/admin",
    tags=["administration"],
    dependencies=[Depends(require_recent_mfa_for_mutation)],
)

DEFAULT_ROLES = {
    "Super Admin": None,
    "Administrator": {
        key for key in BASE_PERMISSIONS if not key.startswith(("roles:", "security_settings:"))
    },
    "Security Administrator": {
        key
        for key in BASE_PERMISSIONS
        if key.startswith(("users:", "roles:", "security_settings:", "audit_logs:", "audit:"))
    },
    "Monitoring Manager": {
        key
        for key in BASE_PERMISSIONS
        if key.split(":", 1)[0]
        in {
            "dashboard",
            "departments",
            "employees",
            "devices",
            "activity",
            "screenshots",
            "apps_urls",
            "usb_events",
            "attendance",
            "productivity",
            "alerts",
            "policies",
            "reports",
            "agents",
        }
    },
    "Department Manager": {
        key
        for key in BASE_PERMISSIONS
        if key
        in {
            "dashboard:view",
            "departments:view",
            "employees:view",
            "devices:view",
            "activity:view",
            "apps_urls:view",
            "attendance:view",
            "productivity:view",
            "alerts:view",
            "reports:view",
        }
    },
    "Auditor / Read Only": {
        key for key in BASE_PERMISSIONS if key.endswith(":view") or key.endswith(":read")
    },
}


def ensure_default_roles(db: Session) -> None:
    permissions = {item.key: item for item in db.scalars(select(Permission)).all()}
    for key, description in BASE_PERMISSIONS.items():
        if key not in permissions:
            permissions[key] = Permission(key=key, description=description)
            db.add(permissions[key])
    roles = {item.name: item for item in db.scalars(select(Role)).unique().all()}
    for name, keys in DEFAULT_ROLES.items():
        role = roles.get(name)
        if not role:
            role = Role(name=name, description=f"{name} access profile")
            db.add(role)
        allowed = set(permissions) if keys is None else keys
        role.permissions = [permissions[key] for key in sorted(allowed)]
    db.commit()


def require_user(db: Session, user_id: uuid.UUID) -> User:
    user = lock_user(db, user_id)
    if not user or user.deleted_at:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return user


def require_managed_user(db: Session, user_id: uuid.UUID) -> User:
    user = require_user(db, user_id)
    if user.is_super_admin:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Super Admin accounts are managed through protected account security flows",
        )
    return user


def require_root_audit_scope(user: User) -> None:
    # Audit records lack an immutable event-time department key. Filtering by
    # the actor or a target's current department would expose other scopes.
    if not user.is_super_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"code": "audit_scope_unavailable", "message": "Scoped audit access is not available"},
        )


def user_summary(db: Session, item: User) -> dict:
    return user_payload(item) | {
        "created_at": item.created_at,
        "updated_at": item.updated_at,
        "last_login_at": db.scalar(
            select(func.max(AuthSession.created_at)).where(AuthSession.user_id == item.id)
        ),
    }


def revoke_user_sessions_and_challenges(db: Session, user: User) -> None:
    db.execute(
        update(PendingAuthentication)
        .where(
            PendingAuthentication.user_id == user.id,
            PendingAuthentication.consumed_at.is_(None),
        )
        .values(consumed_at=datetime.now(UTC))
    )
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def active_super_admin_count(db: Session) -> int:
    return (
        db.scalar(
            select(func.count(User.id)).where(
                User.is_super_admin.is_(True), User.is_active.is_(True)
            )
        )
        or 0
    )


def guard_final_super_admin(db: Session, target: User, *, removing_access: bool) -> None:
    if removing_access and target.is_super_admin and active_super_admin_count(db) <= 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "final_super_admin",
                "message": "The final active Super Admin must remain active.",
            },
        )


def validate_role_grant(actor: User, permissions) -> None:
    if not actor.is_super_admin and not {item.key for item in permissions}.issubset(
        user_permissions(actor)
    ):
        raise HTTPException(403, "You cannot grant permissions beyond your own authority")


def roles_by_ids(db: Session, ids: list[uuid.UUID], actor: User | None = None) -> list[Role]:
    if not ids:
        raise HTTPException(422, "Choose at least one existing role")
    roles = db.scalars(select(Role).where(Role.id.in_(ids))).all()
    if len(roles) != len(set(ids)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose existing roles")
    if actor is not None:
        validate_role_grant(
            actor, [permission for role in roles for permission in role.permissions]
        )
    return roles


@router.get("/permissions")
def list_permissions(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("roles:view")),
):
    return {
        "data": [
            {"key": item.key, "description": item.description}
            for item in db.scalars(select(Permission).order_by(Permission.key)).all()
        ]
    }


@router.get("/roles")
def list_roles(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("roles:view")),
):
    return {
        "data": [
            {
                "id": item.id,
                "name": item.name,
                "description": item.description,
                "permission_keys": sorted(permission.key for permission in item.permissions),
                "user_count": len(item.users),
                "password_policy": effective_password_policy(
                    privileged=roles_are_privileged([item])
                ),
            }
            for item in db.scalars(select(Role).order_by(Role.name)).unique().all()
        ]
    }


@router.post("/roles", status_code=status.HTTP_201_CREATED)
def create_role(
    payload: RoleWrite,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    if db.scalar(select(Role).where(func.lower(Role.name) == payload.name.strip().lower())):
        raise HTTPException(status.HTTP_409_CONFLICT, "Role name already exists")
    permissions = db.scalars(
        select(Permission).where(Permission.key.in_(payload.permission_keys))
    ).all()
    if len(permissions) != len(set(payload.permission_keys)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose existing permissions")
    validate_role_grant(actor, permissions)
    if payload.name.strip().casefold() in {name.casefold() for name in DEFAULT_ROLES}:
        raise HTTPException(409, "Built-in role names are reserved")
    role = Role(
        name=payload.name.strip(), description=payload.description.strip(), permissions=permissions
    )
    db.add(role)
    db.flush()
    record_audit(
        db,
        action="role.created",
        actor=actor,
        target_type="role",
        target_id=str(role.id),
        source_ip=request_ip(request),
    )
    db.commit()
    db.refresh(role)
    return {
        "data": {
            "id": role.id,
            "name": role.name,
            "description": role.description,
            "permission_keys": sorted(item.key for item in role.permissions),
            "user_count": 0,
        }
    }


@router.get("/users/directory")
def user_directory(
    q: str = Query(default="", max_length=120),
    status_filter: str = Query(
        default="all",
        alias="status",
        pattern="^(all|active|disabled|locked|password_change_required|2fa_enrollment_required)$",
    ),
    role_id: uuid.UUID | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("users:view")),
):
    from app.domains.devices.directory import literal_pattern

    now = datetime.now(UTC)
    filters = [User.deleted_at.is_(None), User.is_super_admin.is_(False)]
    locked = and_(User.is_active.is_(True), User.locked_until > now)
    unlocked = or_(User.locked_until.is_(None), User.locked_until <= now)
    statuses = {
        "disabled": User.is_active.is_(False),
        "locked": locked,
        "password_change_required": and_(
            User.is_active.is_(True), unlocked, User.password_change_required.is_(True)
        ),
        "2fa_enrollment_required": and_(
            User.is_active.is_(True),
            unlocked,
            User.password_change_required.is_(False),
            User.two_factor_required.is_(True),
            User.two_factor_method.is_(None),
        ),
        "active": and_(
            User.is_active.is_(True),
            unlocked,
            User.password_change_required.is_(False),
            or_(User.two_factor_required.is_(False), User.two_factor_method.is_not(None)),
        ),
    }
    if status_filter != "all":
        filters.append(statuses[status_filter])
    if role_id:
        filters.append(User.roles.any(Role.id == role_id))
    if q.strip():
        pattern = literal_pattern(q)
        filters.append(
            or_(
                *(
                    column.ilike(pattern, escape="\\")
                    for column in (User.username, User.display_name, User.email)
                ),
                User.roles.any(Role.name.ilike(pattern, escape="\\")),
            )
        )
    total = db.scalar(select(func.count()).select_from(User).where(*filters)) or 0
    rows = (
        db.scalars(
            select(User)
            .where(*filters)
            .order_by(func.lower(User.display_name), User.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return {
        "data": {
            "items": [user_summary(db, item) for item in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
    }


@router.get("/users")
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("users:view")),
):
    return {
        "data": [
            user_summary(db, item)
            for item in db.scalars(
                select(User)
                .where(User.deleted_at.is_(None), User.is_super_admin.is_(False))
                .order_by(User.created_at)
            )
            .unique()
            .all()
        ]
    }


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("users:create", "users:administer")),
):
    username = payload.username.lower()
    email = str(payload.email).lower() if payload.email else None
    duplicate = func.lower(User.username) == username
    if email:
        duplicate = duplicate | (func.lower(User.email) == email)
    if db.scalar(select(User).where(duplicate)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Username or email already exists")
    assigned_roles = roles_by_ids(db, payload.role_ids, actor)
    errors = password_policy_errors(
        payload.temporary_password,
        username=username,
        email=email or "",
        display_name=payload.display_name,
        policy=effective_password_policy(privileged=roles_are_privileged(assigned_roles)),
    )
    if errors:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"code": "weak_password", "message": ". ".join(errors)},
        )
    grants_super_admin = any(role.name == "Super Admin" for role in assigned_roles)
    if grants_super_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Create Super Admin accounts only through the protected bootstrap or recovery process",
        )
    user = User(
        username=username,
        display_name=payload.display_name.strip(),
        email=email,
        password_hash=hash_password(payload.temporary_password),
        password_change_required=True,
        two_factor_required=payload.two_factor_required,
        is_super_admin=False,
        roles=assigned_roles,
    )
    user.password_expires_at = password_expiry_for(db, user)
    db.add(user)
    db.flush()
    record_audit(
        db,
        action="user.created",
        actor=actor,
        target_type="user",
        target_id=str(user.id),
        source_ip=request_ip(request),
        metadata={"role_ids": [str(item) for item in payload.role_ids]},
    )
    db.commit()
    db.refresh(user)
    return {"data": user_payload(user)}


@router.get("/users/{user_id}/departments")
def user_departments(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("users:administer")),
):
    if not actor.is_super_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only Super Admin can manage department access"
        )
    require_managed_user(db, user_id)
    ids = db.scalars(
        select(UserDepartmentAssignment.department_id)
        .where(UserDepartmentAssignment.user_id == user_id)
        .order_by(UserDepartmentAssignment.department_id)
    ).all()
    return {"data": {"department_ids": ids}}


@router.put("/users/{user_id}/departments")
def set_user_departments(
    user_id: uuid.UUID,
    payload: UserDepartmentAccess,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_permissions("users:administer")),
):
    if not actor.is_super_admin:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only Super Admin can manage department access"
        )
    target = require_managed_user(db, user_id)
    if target.is_super_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Root account scope cannot be changed")
    requested = set(payload.department_ids)
    valid = set(
        db.scalars(
            select(Department.id).where(Department.id.in_(requested), Department.status == "active")
        ).all()
    )
    if valid != requested:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"code": "department_invalid", "message": "Choose existing active departments"},
        )
    existing = {
        row.department_id: row
        for row in db.scalars(
            select(UserDepartmentAssignment).where(UserDepartmentAssignment.user_id == target.id)
        ).all()
    }
    for department_id, row in existing.items():
        if department_id not in requested:
            db.delete(row)
    for department_id in requested - existing.keys():
        db.add(
            UserDepartmentAssignment(
                user_id=target.id,
                department_id=department_id,
                assigned_by_user_id=actor.id,
            )
        )
    if requested != set(existing):
        invalidate_security(db, target)
        record_audit(
            db,
            action="user.department_access_changed",
            actor=actor,
            target_type="user",
            target_id=str(target.id),
            source_ip=request_ip(request),
            metadata={"department_ids": sorted(str(item) for item in requested)},
        )
        db.commit()
    return {"data": {"department_ids": sorted(requested)}}


@router.patch("/users/{user_id}")
def update_user(
    user_id: uuid.UUID,
    payload: UserUpdate,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    target = require_managed_user(db, user_id)
    values = payload.model_dump(exclude_unset=True)
    if (
        set(values) & {"role_ids", "is_active", "two_factor_required", "password_never_expires"}
    ) and not (actor.is_super_admin or "users:administer" in user_permissions(actor)):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "User security changes require users:administer"
        )
    if values.get("is_active") is False:
        guard_final_super_admin(db, target, removing_access=True)
    if "display_name" in values:
        target.display_name = values["display_name"].strip()
    if "email" in values:
        next_email = str(values["email"]).lower() if values["email"] else None
        if next_email and db.scalar(
            select(User).where(func.lower(User.email) == next_email, User.id != target.id)
        ):
            raise HTTPException(status.HTTP_409_CONFLICT, "Email already exists")
        if next_email != target.email:
            target.email = next_email
            target.email_verified_at = None
            if target.two_factor_method == "email":
                target.two_factor_method = None
                target.two_factor_required = True
                revoke_user_sessions_and_challenges(db, target)
    if "role_ids" in values:
        previous_password_policy = user_password_policy(target)
        assigned_roles = roles_by_ids(db, values.pop("role_ids"), actor)
        grants_super_admin = any(role.name == "Super Admin" for role in assigned_roles)
        if grants_super_admin:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                "Super Admin role changes are not available through normal user management",
            )
        target.is_super_admin = False
        target.roles = assigned_roles
        next_password_policy = user_password_policy(target)
        if next_password_policy["min_length"] > previous_password_policy["min_length"] or (
            next_password_policy["require_categories"]
            and not previous_password_policy["require_categories"]
        ):
            # Hashes cannot reveal whether an earlier ordinary password qualifies.
            # The existing required-change flow runs before privileged access.
            target.password_change_required = True
    for key in ("is_active", "two_factor_required", "password_never_expires"):
        if key in values:
            setattr(target, key, values[key])
    if values.get("is_active") is False:
        db.execute(
            update(PendingAuthentication)
            .where(
                PendingAuthentication.user_id == target.id,
                PendingAuthentication.consumed_at.is_(None),
            )
            .values(consumed_at=datetime.now(UTC))
        )
        db.execute(
            update(AuthSession)
            .where(AuthSession.user_id == target.id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=datetime.now(UTC))
        )
    if (
        set(values)
        & {"is_active", "two_factor_required", "password_never_expires", "email", "role_ids"}
        or "role_ids" in payload.model_fields_set
    ):
        invalidate_security(db, target)
    record_audit(
        db,
        action="user.updated",
        actor=actor,
        target_type="user",
        target_id=str(target.id),
        source_ip=request_ip(request),
        metadata={"fields": sorted(payload.model_fields_set)},
    )
    db.commit()
    db.refresh(target)
    return {"data": user_payload(target)}


@router.post("/users/{user_id}/reset-password")
def reset_password(
    user_id: uuid.UUID,
    payload: PasswordReset,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    target = require_managed_user(db, user_id)
    errors = password_policy_errors(
        payload.temporary_password,
        username=target.username,
        email=target.email or "",
        display_name=target.display_name,
        policy=user_password_policy(target),
    )
    if errors:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"code": "weak_password", "message": ". ".join(errors)},
        )
    target.password_hash = hash_password(payload.temporary_password)
    target.password_changed_at = datetime.now(UTC)
    target.password_change_required = payload.force_change
    target.password_expires_at = password_expiry_for(db, target)
    db.execute(
        update(PendingAuthentication)
        .where(
            PendingAuthentication.user_id == target.id, PendingAuthentication.consumed_at.is_(None)
        )
        .values(consumed_at=datetime.now(UTC))
    )
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == target.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    invalidate_security(db, target)
    record_audit(
        db,
        action="user.password_reset",
        actor=actor,
        target_type="user",
        target_id=str(target.id),
        source_ip=request_ip(request),
        metadata={"force_change": payload.force_change},
    )
    db.commit()
    return {"data": {"password_reset": True, "password_change_required": payload.force_change}}


@router.post("/users/{user_id}/reset-2fa", status_code=status.HTTP_204_NO_CONTENT)
def reset_two_factor(
    user_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    target = require_managed_user(db, user_id)
    reset_user_two_factor(
        db,
        target,
        actor=actor,
        source_ip=request_ip(request),
        audit_action="user.two_factor_reset",
    )
    db.commit()


@router.post("/users/{user_id}/force-password-change", status_code=status.HTTP_204_NO_CONTENT)
def force_password_change(
    user_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    target = require_managed_user(db, user_id)
    target.password_change_required = True
    db.execute(
        update(PendingAuthentication)
        .where(
            PendingAuthentication.user_id == target.id, PendingAuthentication.consumed_at.is_(None)
        )
        .values(consumed_at=datetime.now(UTC))
    )
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == target.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    invalidate_security(db, target)
    record_audit(
        db,
        action="user.password_change_forced",
        actor=actor,
        target_type="user",
        target_id=str(target.id),
        source_ip=request_ip(request),
    )
    db.commit()


@router.post("/users/{user_id}/disable-2fa", status_code=status.HTTP_204_NO_CONTENT)
def disable_two_factor(
    user_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    target = require_managed_user(db, user_id)
    enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == target.id))
    if enrollment:
        enrollment.disabled_at = datetime.now(UTC)
        enrollment.secret_ciphertext = b""
        enrollment.pending_secret_ciphertext = None
    db.query(RecoveryCode).filter(RecoveryCode.user_id == target.id).delete()
    target.two_factor_method = None
    db.execute(
        update(PendingAuthentication)
        .where(
            PendingAuthentication.user_id == target.id, PendingAuthentication.consumed_at.is_(None)
        )
        .values(consumed_at=datetime.now(UTC))
    )
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == target.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    invalidate_security(db, target)
    record_audit(
        db,
        action="user.two_factor_disabled",
        actor=actor,
        target_type="user",
        target_id=str(target.id),
        source_ip=request_ip(request),
    )
    db.commit()


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(require_super_admin),
):
    target = require_managed_user(db, user_id)
    if target.id == actor.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "You cannot delete your own account")
    if target.is_super_admin:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Super Admin accounts must be managed through protected recovery procedures",
        )
    record_audit(
        db,
        action="user.deleted",
        actor=actor,
        target_type="user",
        target_id=str(target.id),
        source_ip=request_ip(request),
        metadata={"username": target.username},
    )
    # Keep the row for historical foreign keys and audit integrity, while removing
    # credentials and personal profile fields from the manageable directory.
    target.deleted_at = datetime.now(UTC)
    target.is_active = False
    target.is_super_admin = False
    target.username = f"deleted-{target.id}"
    target.display_name = "Deleted user"
    target.email = None
    target.email_verified_at = None
    target.password_hash = hash_password(uuid.uuid4().hex + uuid.uuid4().hex)
    target.roles = []
    target.two_factor_method = None
    target.two_factor_required = False
    db.execute(
        update(PendingAuthentication)
        .where(
            PendingAuthentication.user_id == target.id, PendingAuthentication.consumed_at.is_(None)
        )
        .values(consumed_at=datetime.now(UTC))
    )
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == target.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    db.query(RecoveryCode).filter(RecoveryCode.user_id == target.id).delete()
    enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == target.id))
    if enrollment:
        enrollment.disabled_at = datetime.now(UTC)
        enrollment.secret_ciphertext = b""
        enrollment.pending_secret_ciphertext = None
    db.commit()


@router.get("/users/{user_id}/activity")
def user_activity(
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    viewer: User = Depends(require_permissions("audit_logs:view")),
):
    require_root_audit_scope(viewer)
    target = require_managed_user(db, user_id)
    sessions = db.scalars(
        select(AuthSession)
        .where(AuthSession.user_id == target.id)
        .order_by(AuthSession.created_at.desc())
        .limit(20)
    ).all()
    events = db.scalars(
        select(AuditLog)
        .where(
            (AuditLog.actor_user_id == target.id)
            | ((AuditLog.target_type == "user") & (AuditLog.target_id == str(target.id)))
        )
        .order_by(AuditLog.occurred_at.desc())
        .limit(50)
    ).all()
    last_logout = db.scalar(
        select(func.max(AuditLog.occurred_at)).where(
            AuditLog.actor_user_id == target.id, AuditLog.action == "auth.logout"
        )
    )
    return {
        "data": {
            "user": user_summary(db, target),
            "summary": {
                "last_successful_login_at": db.scalar(
                    select(func.max(AuthSession.created_at)).where(AuthSession.user_id == target.id)
                ),
                "last_logout_at": last_logout,
                "active_session_count": db.scalar(
                    select(func.count(AuthSession.id)).where(
                        AuthSession.user_id == target.id,
                        AuthSession.revoked_at.is_(None),
                        AuthSession.expires_at > datetime.now(UTC),
                    )
                )
                or 0,
                "two_factor_method": target.two_factor_method,
                "two_factor_required": target.two_factor_required,
                "email_verified_at": target.email_verified_at,
                "account_status": user_summary(db, target)["account_status"],
            },
            "sessions": [
                {
                    "id": item.id,
                    "created_at": item.created_at,
                    "last_activity_at": item.last_activity_at,
                    "expires_at": item.expires_at,
                    "revoked_at": item.revoked_at,
                    "status": "revoked"
                    if item.revoked_at
                    else "expired"
                    if utc_aware(item.expires_at) <= datetime.now(UTC)
                    else "active",
                    "source_ip": item.source_ip,
                }
                for item in sessions
            ],
            "events": [
                {
                    "id": item.id,
                    "action": item.action,
                    "target_type": item.target_type,
                    "target_id": item.target_id,
                    "occurred_at": item.occurred_at,
                    "source_ip": item.source_ip,
                    "metadata": redact_metadata(item.metadata_json),
                }
                for item in events
            ],
        }
    }


@router.get("/audit")
def list_audit(
    action: str | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    viewer: User = Depends(require_permissions("audit_logs:view")),
):
    require_root_audit_scope(viewer)
    statement = (
        select(AuditLog).order_by(AuditLog.occurred_at.desc()).limit(min(max(limit, 1), 500))
    )
    if action:
        statement = statement.where(AuditLog.action == action)
    events = db.scalars(statement).all()
    actor_ids = {item.actor_user_id for item in events if item.actor_user_id}
    actor_names = (
        dict(db.execute(select(User.id, User.username).where(User.id.in_(actor_ids))).all())
        if actor_ids
        else {}
    )
    return {
        "data": [
            {
                "id": item.id,
                "actor_user_id": item.actor_user_id,
                "actor_username": actor_names.get(item.actor_user_id),
                "action": item.action,
                "target_type": item.target_type,
                "target_id": item.target_id,
                "occurred_at": item.occurred_at,
                "source_ip": item.source_ip,
                "metadata": redact_metadata(item.metadata_json),
            }
            for item in events
        ]
    }
