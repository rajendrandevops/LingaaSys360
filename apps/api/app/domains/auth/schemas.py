import uuid
from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)


class BootstrapRequest(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=2, max_length=120)
    email: EmailStr | None = None
    password: str
    confirm_password: str

    @model_validator(mode="after")
    def passwords_match(self):
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=320)
    password: str


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    display_name: str = Field(min_length=2, max_length=120)
    current_password: SecretStr | None = None

    @field_validator("display_name", mode="before")
    @classmethod
    def trim_display_name(cls, value):
        return value.strip() if isinstance(value, str) else value


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str
    confirm_password: str

    @model_validator(mode="after")
    def passwords_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class PendingPasswordChangeRequest(BaseModel):
    pending_token: str = Field(min_length=20, max_length=200)
    new_password: str
    confirm_password: str

    @model_validator(mode="after")
    def passwords_match(self):
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class ChallengeVerifyRequest(BaseModel):
    pending_token: str = Field(min_length=20, max_length=200)
    code: str = Field(min_length=6, max_length=32)


class ChallengeTokenRequest(BaseModel):
    pending_token: str = Field(min_length=20, max_length=200)


class ChallengeTotpStartRequest(ChallengeTokenRequest):
    restart: bool = False


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    username: str
    display_name: str
    email: str | None
    email_verified_at: datetime | None
    is_super_admin: bool
    roles: list[str]
    permissions: list[str]


class TotpVerifyRequest(BaseModel):
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


class TotpStartResponse(BaseModel):
    status: str
    issuer: str
    account_name: str
    otpauth_uri: str


class TwoFactorMethodRequest(BaseModel):
    method: str = Field(pattern=r"^(totp|email)$")
