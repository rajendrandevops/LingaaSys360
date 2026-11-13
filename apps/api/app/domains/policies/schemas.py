import uuid

from pydantic import BaseModel, Field, field_validator, model_validator


class PolicyWrite(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    description: str = Field(default="", max_length=1000)
    policy_type: str = Field(pattern=r"^(domain|application|usb|attendance|device_status)$")
    target: str | None = Field(default=None, max_length=500)
    action: str = Field(pattern=r"^(monitor|alert|block)$")
    scope_type: str = Field(pattern=r"^(organization|department)$")
    department_id: uuid.UUID | None = None
    alert_enabled: bool = False
    notification_enabled: bool = False
    is_active: bool = True

    @field_validator("name", "description", "target", mode="before")
    @classmethod
    def normalize(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_scope(self):
        if self.scope_type == "department" and not self.department_id:
            raise ValueError("Department is required for department scope")
        if self.scope_type == "organization" and self.department_id:
            raise ValueError("Department must be empty for organization scope")
        if self.policy_type in {"domain", "application"} and not self.target:
            raise ValueError("Target is required for this policy type")
        if self.policy_type == "device_status" and self.target not in (None, "", "offline"):
            raise ValueError("Device status evaluation supports only offline heartbeat checks")
        return self
