import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=2, max_length=120)
    email: EmailStr | None = None
    temporary_password: str
    role_ids: list[uuid.UUID] = Field(min_length=1)
    two_factor_required: bool = True

    @field_validator("username", "display_name", mode="before")
    @classmethod
    def trim_text(cls, value):
        return value.strip() if isinstance(value, str) else value


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: EmailStr | None = None
    role_ids: list[uuid.UUID] | None = None
    is_active: bool | None = None
    two_factor_required: bool | None = None
    password_never_expires: bool | None = None

    @field_validator(
        "display_name",
        "role_ids",
        "is_active",
        "two_factor_required",
        "password_never_expires",
        mode="before",
    )
    @classmethod
    def required_update(cls, value):
        if value is None:
            raise ValueError("Supply a nonempty value")
        return value.strip() if isinstance(value, str) else value


class UserDepartmentAccess(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_ids: list[uuid.UUID]

    @model_validator(mode="after")
    def unique_departments(self):
        if len(self.department_ids) != len(set(self.department_ids)):
            raise ValueError("Choose each department once")
        return self


class PasswordReset(BaseModel):
    temporary_password: str
    confirm_password: str
    force_change: bool = True

    @model_validator(mode="after")
    def passwords_match(self):
        if self.temporary_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class RoleWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=500)
    permission_keys: list[str] = Field(default_factory=list, max_length=150)

    @field_validator("name", "description", mode="before")
    @classmethod
    def trim_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def unique_permissions(self):
        if len(self.permission_keys) != len(set(self.permission_keys)):
            raise ValueError("Select each permission once")
        return self


class AuditQuery(BaseModel):
    action: str | None = None
    occurred_after: datetime | None = None
