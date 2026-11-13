from pydantic import BaseModel, EmailStr, Field, field_validator


class OrganizationUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    contact_email: EmailStr | None = None
    timezone: str = Field(default="Asia/Kolkata", min_length=3, max_length=80)

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Choose an IANA timezone") from None
        return value


class EmailTestRequest(BaseModel):
    test_recipient: EmailStr | None = None


class EmailConfigurationUpdate(BaseModel):
    host: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9][A-Za-z0-9.-]*$")
    port: int = Field(ge=1, le=65535)
    security_mode: str = Field(pattern=r"^(starttls|tls|none)$")
    sender_address: EmailStr
    sender_display_name: str = Field(default="", max_length=160)
    auth_username: str | None = Field(default=None, max_length=320)
    password: str | None = Field(default=None, max_length=500)
    test_recipient: EmailStr | None = None
    timeout_seconds: int = Field(default=10, ge=3, le=60)
    is_enabled: bool = False


class PrivacyUpdate(BaseModel):
    monitoring_enabled: bool = False
    screenshots_enabled: bool = False
    domains_enabled: bool = False
    usb_enabled: bool = False
    retention_days: int = Field(default=90, ge=1, le=3650)


class SecuritySettingsUpdate(BaseModel):
    session_timeout_minutes: int = Field(default=15, ge=5, le=1440)
    password_expiry_days: int = Field(default=90, ge=30, le=365)
