import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class RuleUpsert(BaseModel):
    classification: str = Field(pattern=r"^(productive|neutral|unproductive)$")
    department_id: uuid.UUID | None = None


class CategoryRead(BaseModel):
    id: uuid.UUID
    key: str
    label: str
    description: str
    is_active: bool


class RuleRead(BaseModel):
    id: uuid.UUID
    category_id: uuid.UUID
    category_key: str
    category_label: str
    department_id: uuid.UUID | None
    department_name: str | None
    classification: str
    created_at: datetime
    updated_at: datetime


class ResolutionRead(BaseModel):
    category_id: uuid.UUID
    department_id: uuid.UUID | None
    classification: str
    source: str
    rule_id: uuid.UUID | None
