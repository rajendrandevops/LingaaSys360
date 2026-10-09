import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class EnrollmentAuthorizationRead(BaseModel):
    enrollment_token: str
    expires_at: datetime
    warning: str = "Shown once. Store it only in the endpoint installer."


class EnrollmentConsume(BaseModel):
    enrollment_token: str = Field(min_length=32, max_length=256)
    device_uid: str = Field(min_length=3, max_length=120)
    hostname: str = Field(min_length=1, max_length=255)
    ip_address: str | None = Field(default=None, max_length=64)
    operating_system: str | None = Field(default=None, max_length=160)
    agent_version: str | None = Field(default=None, max_length=80)

    @field_validator("device_uid", "hostname")
    @classmethod
    def strip_required(cls, value: str) -> str:
        return value.strip()


class EnrollmentConsumeRead(BaseModel):
    device_id: uuid.UUID
    agent_credential: str
    enrollment_status: str = "unassigned"
    warning: str = "Shown once. This credential belongs only to this device."


class AgentHeartbeatIn(BaseModel):
    device_uid: str = Field(min_length=3, max_length=120)
    hostname: str = Field(min_length=1, max_length=255)
    operating_system: str | None = Field(default=None, max_length=160)
    os_version: str | None = Field(default=None, max_length=120)
    architecture: str | None = Field(default=None, max_length=80)
    agent_version: str = Field(min_length=1, max_length=80)

    @field_validator("device_uid", "hostname", "agent_version")
    @classmethod
    def strip_agent_required(cls, value: str) -> str:
        return value.strip()

    @field_validator("operating_system", "os_version", "architecture")
    @classmethod
    def strip_agent_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class AgentHeartbeatRead(BaseModel):
    device_id: uuid.UUID
    connection_status: str = "online"
    last_seen_at: datetime
    next_heartbeat_seconds: int


class AssignmentCreate(BaseModel):
    employee_code: str = Field(min_length=1, max_length=80)
    display_name: str = Field(min_length=2, max_length=160)
    department_id: uuid.UUID

    @field_validator("employee_code", "display_name")
    @classmethod
    def strip_text(cls, value: str) -> str:
        return value.strip()


class EmployeeRead(BaseModel):
    id: uuid.UUID
    employee_code: str
    display_name: str
    department_id: uuid.UUID
    department_name: str
    status: str
    device_ids: list[uuid.UUID]
    device_hostnames: list[str]


class DeviceRead(BaseModel):
    id: uuid.UUID
    device_uid: str
    hostname: str
    ip_address: str | None
    operating_system: str | None
    agent_version: str | None
    enrollment_status: str
    connection_status: str
    first_seen_at: datetime
    last_seen_at: datetime | None
    employee_id: uuid.UUID | None = None
    employee_code: str | None = None
    employee_name: str | None = None
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    assigned_at: datetime | None = None
    assignment_history: list[dict] = []
