import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.database import get_db
from app.domains.auth.department_scope import require_department_scope
from app.domains.auth.dependencies import request_ip, require_permissions
from app.domains.auth.freshness import require_recent_mfa_for_mutation
from app.domains.productivity import service
from app.domains.productivity.schemas import RuleUpsert
from app.models.entities import Department, ProductivityCategory, ProductivityRule, User

router = APIRouter(
    prefix="/productivity",
    tags=["productivity"],
    dependencies=[Depends(require_recent_mfa_for_mutation)],
)


def serialize_category(category: ProductivityCategory) -> dict:
    return {
        "id": category.id,
        "key": category.key,
        "label": category.label,
        "description": category.description,
        "is_active": category.is_active,
    }


def serialize_rule(
    db: Session,
    rule: ProductivityRule,
    category: ProductivityCategory | None = None,
) -> dict:
    category = category or db.get(ProductivityCategory, rule.category_id)
    department = db.get(Department, rule.department_id) if rule.department_id else None
    return {
        "id": rule.id,
        "category_id": rule.category_id,
        "category_key": category.key,
        "category_label": category.label,
        "department_id": rule.department_id,
        "department_name": department.name if department else None,
        "classification": rule.classification,
        "created_at": rule.created_at,
        "updated_at": rule.updated_at,
    }


@router.get("/categories")
def categories(
    db: Session = Depends(get_db),
    _: User = Depends(require_permissions("productivity:view")),
):
    records = db.scalars(select(ProductivityCategory).order_by(ProductivityCategory.label)).all()
    return {"data": [serialize_category(item) for item in records]}


@router.get("/rules")
def rules(
    department_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("productivity:view")),
):
    statement = select(ProductivityRule).order_by(ProductivityRule.created_at)
    if department_id is None:
        statement = statement.where(ProductivityRule.department_id.is_(None))
    else:
        require_department_scope(db, user, department_id)
        service.validate_department(db, department_id)
        statement = statement.where(ProductivityRule.department_id == department_id)
    return {"data": [serialize_rule(db, item) for item in db.scalars(statement).all()]}


@router.put("/rules/{category_id}")
def upsert(
    category_id: uuid.UUID,
    payload: RuleUpsert,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("productivity:configure")),
):
    if payload.department_id is None:
        if not user.is_super_admin:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Organization rules require Super Admin")
    else:
        require_department_scope(db, user, payload.department_id)
    service.ensure_categories(db)
    rule = service.upsert_rule(
        db,
        category_id=category_id,
        department_id=payload.department_id,
        classification=payload.classification,
        user=user,
    )
    record_audit(
        db,
        action="productivity.rule_upserted",
        actor=user,
        target_type="productivity_rule",
        target_id=str(rule.id),
        source_ip=request_ip(request),
        metadata={
            "category_id": str(category_id),
            "department_id": str(payload.department_id) if payload.department_id else None,
            "classification": payload.classification,
        },
    )
    db.commit()
    db.refresh(rule)
    return {"data": serialize_rule(db, rule)}


@router.delete("/rules/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(
    category_id: uuid.UUID,
    request: Request,
    department_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("productivity:configure")),
):
    if department_id is None:
        if not user.is_super_admin:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Organization rules require Super Admin")
    else:
        require_department_scope(db, user, department_id)
    rule = service.find_rule(db, category_id, department_id)
    if not rule:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "rule_not_found", "message": "Productivity rule was not found"},
        )
    record_audit(
        db,
        action="productivity.rule_deleted",
        actor=user,
        target_type="productivity_rule",
        target_id=str(rule.id),
        source_ip=request_ip(request),
    )
    db.delete(rule)
    db.commit()


@router.get("/resolve/{category_id}")
def resolve(
    category_id: uuid.UUID,
    department_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions("productivity:view")),
):
    if department_id is not None:
        require_department_scope(db, user, department_id)
    classification, source, rule = service.resolve_rule(
        db,
        category_id=category_id,
        department_id=department_id,
    )
    return {
        "data": {
            "category_id": category_id,
            "department_id": department_id,
            "classification": classification,
            "source": source,
            "rule_id": rule.id if rule else None,
        }
    }
