import uuid
from datetime import datetime
from ipaddress import IPv4Address, IPv6Address
from typing import Literal

from pydantic import BaseModel, Field, IPvAnyAddress, field_validator


class EnrollmentAuthorizationRead(BaseModel):
    enrollment_token: str
    expires_at: datetime
    warning: str = "Shown once. Store it only in the endpoint installer."


class EmployeeEnrollmentRead(EnrollmentAuthorizationRead):
    id: uuid.UUID
    max_uses: int
    used_count: int
    remaining_uses: int


class EmployeeEnrollmentMetadata(BaseModel):
    id: uuid.UUID
    created_at: datetime
    expires_at: datetime
    max_uses: int
    used_count: int
    remaining_uses: int
    status: Literal["active", "used", "expired", "revoked"]


class AgentUninstallAuthorizationRead(BaseModel):
    id: uuid.UUID
    authorization_code: str
    expires_at: datetime
    warning: str = "Shown once. Enter it only in the selected endpoint's authorized uninstall workflow."


class AgentUninstallAuthorizationMetadata(BaseModel):
    id: uuid.UUID
    created_at: datetime
    expires_at: datetime
    status: Literal["active", "expired", "used", "revoked"]


class AgentUninstallAuthorizationConsume(BaseModel):
    authorization_code: str = Field(min_length=32, max_length=256)


class AgentUninstallAuthorizationConsumeRead(BaseModel):
    authorized: Literal[True]


class EnrollmentAuthorizationCreate(BaseModel):
    replacement_device_id: uuid.UUID | None = None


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
    device_uid: str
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
    local_ip_addresses: list[IPvAnyAddress] = Field(default_factory=list, max_length=32)
    inventory_status: Literal["current", "partial", "error", "unknown"] = "unknown"
    service_status: Literal["running", "degraded", "error", "unknown"] = "unknown"
    policy_sync_status: Literal["not_supported", "current", "stale", "error"] = "not_supported"
    queue_depth: int = Field(default=0, ge=0, le=10000)
    diagnostic_codes: list[
        Literal["inventory_unavailable", "policy_sync_failed", "queue_backlog", "service_error"]
    ] = Field(default_factory=list, max_length=8)

    @field_validator("local_ip_addresses")
    @classmethod
    def unique_local_addresses(
        cls, addresses: list[IPv4Address | IPv6Address]
    ) -> list[IPv4Address | IPv6Address]:
        if len(set(addresses)) != len(addresses):
            raise ValueError("Local IP addresses must be unique")
        return addresses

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
    employee_id: uuid.UUID


class EmployeeCreate(BaseModel):
    employee_code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str | None = Field(default=None, max_length=160)
    ec_number: str | None = Field(default=None, max_length=80)
    category: str = Field(default="Employee", min_length=2, max_length=80)
    department_id: uuid.UUID

    @field_validator("employee_code")
    @classmethod
    def strip_employee_code(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("At least two characters are required")
        return value

    @field_validator("display_name", "ec_number")
    @classmethod
    def optional_text(cls, value: str | None, info) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if info.field_name == "display_name" and len(value) < 2:
            raise ValueError("Name must have at least two characters when supplied")
        if info.field_name == "ec_number" and not all(
            ch.isascii() and (ch.isalnum() or ch in "._-") for ch in value
        ):
            raise ValueError(
                "EC number may contain ASCII letters, digits, dots, underscores and hyphens"
            )
        return value

    @field_validator("category")
    @classmethod
    def strip_category(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Choose an employee category")
        return value


class EmployeeUpdate(BaseModel):
    employee_code: str | None = Field(
        None, min_length=2, max_length=40, pattern=r"^[A-Za-z0-9._-]+$"
    )
    display_name: str | None = Field(None, max_length=160)
    ec_number: str | None = Field(None, max_length=80)
    category: str | None = Field(None, min_length=2, max_length=80)
    department_id: uuid.UUID | None = None
    status: str | None = Field(None, min_length=2, max_length=20)

    @field_validator("employee_code", "category", "department_id", "status", mode="before")
    @classmethod
    def reject_null_required(cls, value):
        if value is None:
            raise ValueError("This field cannot be null")
        return value.strip() if isinstance(value, str) else value

    @field_validator("employee_code")
    @classmethod
    def strip_employee_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if len(value) < 2:
            raise ValueError("At least two characters are required")
        return value

    @field_validator("display_name", "ec_number")
    @classmethod
    def optional_text(cls, value: str | None, info) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if info.field_name == "display_name" and len(value) < 2:
            raise ValueError("Name must have at least two characters when supplied")
        if info.field_name == "ec_number" and not all(
            ch.isascii() and (ch.isalnum() or ch in "._-") for ch in value
        ):
            raise ValueError(
                "EC number may contain ASCII letters, digits, dots, underscores and hyphens"
            )
        return value

    @field_validator("category")
    @classmethod
    def strip_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Choose an employee category")
        return value

    @field_validator("status")
    @classmethod
    def strip_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if value not in {"active", "inactive"}:
            raise ValueError("Choose active or inactive status")
        return value


class EmployeeCategoriesUpdate(BaseModel):
    values: list[str] = Field(min_length=1, max_length=24)

    @field_validator("values")
    @classmethod
    def validate_values(cls, values: list[str]) -> list[str]:
        cleaned = [item.strip() for item in values]
        if (
            any(not 2 <= len(item) <= 80 for item in cleaned)
            or len({item.casefold() for item in cleaned}) != len(cleaned)
            or "Employee" not in cleaned
        ):
            raise ValueError("Categories must be unique labels of 2 to 80 characters")
        return cleaned


class EmployeeRead(BaseModel):
    id: uuid.UUID
    employee_code: str
    display_name: str | None
    ec_number: str | None
    category: str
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
