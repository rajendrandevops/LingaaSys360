import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DepartmentBase(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str | None = Field(default=None, min_length=2, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
    description: str = Field(default="", max_length=500)
    manager_name: str = Field(default="", max_length=120)
    status: str = Field(default="active", pattern=r"^(active|inactive)$")

    @field_validator("name", "description", "manager_name", mode="before")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: str | None) -> str | None:
        return value.strip().upper() or None if isinstance(value, str) else value


class DepartmentCreate(DepartmentBase):
    pass


class DepartmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    code: str | None = Field(default=None, min_length=2, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
    description: str | None = Field(default=None, max_length=500)
    manager_name: str | None = Field(default=None, max_length=120)
    status: str | None = Field(default=None, pattern=r"^(active|inactive)$")

    @field_validator("name", "description", "manager_name", "status", mode="before")
    @classmethod
    def normalize_text(cls, value):
        if value is None:
            raise ValueError(
                "Use an empty string only for optional text; required values cannot be null"
            )
        return value.strip() if isinstance(value, str) else value

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value):
        return value.strip().upper() or None if isinstance(value, str) else value


class DepartmentRead(DepartmentBase):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    employee_count: int = 0
