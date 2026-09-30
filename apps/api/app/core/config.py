from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="LINGAASYS_", extra="ignore")
    environment: str = "development"
    database_url: str = "postgresql+psycopg://127.0.0.1:5432/lingaasys360"
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:5173", "http://localhost:5173"]
    )
    session_ttl_minutes: int = Field(default=30, ge=5, le=1440)
    secret_encryption_key: str | None = None
    pending_auth_ttl_minutes: int = Field(default=5, ge=2, le=15)
    email_otp_ttl_minutes: int = Field(default=5, ge=2, le=15)
    email_otp_resend_seconds: int = Field(default=60, ge=30, le=600)
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_from_name: str = "LingaaSys360"
    smtp_security_mode: str = "starttls"
    smtp_timeout_seconds: int = Field(default=10, ge=3, le=60)


@lru_cache
def get_settings() -> Settings:
    return Settings()
