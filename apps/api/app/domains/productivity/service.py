import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.models.entities import (
    Department,
    ProductivityCategory,
    ProductivityRule,
    User,
)

CATEGORY_DEFINITIONS = (
    ("analytics", "Analytics"),
    ("ai-machine-learning", "AI & Machine Learning"),
    ("banking-finance", "Banking & Finance"),
    ("business-intelligence", "Business Intelligence"),
    ("calling-phone", "Calling & Phone"),
    ("chat-messaging", "Chat & Messaging"),
    ("cloud-platforms", "Cloud Platforms"),
    ("cloud-storage", "Cloud Storage"),
    ("code-repositories", "Code Repositories"),
    ("collaboration", "Collaboration"),
    ("crm", "CRM"),
    ("customer-support", "Customer Support"),
    ("cybersecurity", "Cybersecurity"),
    ("databases", "Databases"),
    ("database-tools", "Database Tools"),
    ("design", "Design"),
    ("developer-tools", "Developer Tools"),
    ("devops", "DevOps"),
    ("documentation", "Documentation"),
    ("e-commerce", "E-commerce"),
    ("education-learning", "Education & Learning"),
    ("email", "Email"),
    ("file-sharing", "File Sharing"),
    ("hr-recruitment", "HR & Recruitment"),
    ("internal-business-tools", "Internal Business Tools"),
    ("it-administration", "IT Administration"),
    ("media", "Media"),
    ("meetings", "Meetings"),
    ("gaming", "Gaming"),
    ("music-audio", "Music & Audio"),
    ("news-entertainment", "News & Entertainment"),
    ("office-productivity", "Office & Productivity"),
    ("project-management", "Project Management"),
    ("remote-access", "Remote Access"),
    ("search", "Search"),
    ("social-networking", "Social Networking"),
    ("source-control", "Source Control"),
    ("streaming-video", "Streaming Video"),
    ("video", "Video"),
    ("system", "System"),
    ("ticketing-itsm", "Ticketing / ITSM"),
    ("video-conferencing", "Video Conferencing"),
    ("web-hosting-infrastructure", "Web Hosting / Infrastructure"),
    ("other", "Other"),
)


def ensure_categories(db: Session) -> list[ProductivityCategory]:
    dialect = db.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert
    for key, label in CATEGORY_DEFINITIONS:
        statement = insert(ProductivityCategory).values(
            key=key,
            label=label,
            description=f"Configuration category for {label.lower()} activity.",
        ).on_conflict_do_nothing(index_elements=["key"])
        db.execute(statement)
    db.commit()
    return list(db.scalars(select(ProductivityCategory).order_by(ProductivityCategory.label)))


def require_category(db: Session, category_id: uuid.UUID) -> ProductivityCategory:
    category = db.get(ProductivityCategory, category_id)
    if not category or not category.is_active:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "category_not_found", "message": "Productivity category was not found"},
        )
    return category


def validate_department(db: Session, department_id: uuid.UUID | None) -> Department | None:
    if department_id is None:
        return None
    department = db.get(Department, department_id)
    if not department or department.status != "active":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "department_unavailable", "message": "Choose an active department"},
        )
    return department


def find_rule(
    db: Session,
    category_id: uuid.UUID,
    department_id: uuid.UUID | None,
) -> ProductivityRule | None:
    statement = select(ProductivityRule).where(
        ProductivityRule.category_id == category_id,
        ProductivityRule.department_id == department_id,
    )
    return db.scalar(statement)


def upsert_rule(
    db: Session,
    *,
    category_id: uuid.UUID,
    department_id: uuid.UUID | None,
    classification: str,
    user: User,
) -> ProductivityRule:
    require_category(db, category_id)
    validate_department(db, department_id)
    rule = find_rule(db, category_id, department_id)
    if rule:
        rule.classification = classification
    else:
        rule = ProductivityRule(
            category_id=category_id,
            department_id=department_id,
            classification=classification,
            created_by_user_id=user.id,
        )
        db.add(rule)
    db.flush()
    return rule


def resolve_rule(
    db: Session,
    *,
    category_id: uuid.UUID,
    department_id: uuid.UUID | None,
) -> tuple[str, str, ProductivityRule | None]:
    require_category(db, category_id)
    validate_department(db, department_id)
    if department_id:
        override = find_rule(db, category_id, department_id)
        if override:
            return override.classification, "department_override", override
    organization = find_rule(db, category_id, None)
    if organization:
        return organization.classification, "organization_default", organization
    return "neutral", "system_default", None
