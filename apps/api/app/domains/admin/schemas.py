import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=2, max_length=120)
    email: EmailStr | None = None
    temporary_password: str
    role_ids: list[uuid.UUID] = Field(min_length=1)
    two_factor_required: bool = True


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=2, max_length=120)
    email: EmailStr | None = None
    role_ids: list[uuid.UUID] | None = None
    is_active: bool | None = None
    two_factor_required: bool | None = None
    password_never_expires: bool | None = None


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
    name: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=500)
    permission_keys: list[str] = Field(default_factory=list)


class AuditQuery(BaseModel):
    action: str | None = None
    occurred_after: datetime | None = None
