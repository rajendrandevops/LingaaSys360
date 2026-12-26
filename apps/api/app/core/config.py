from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="LINGAASYS_", extra="ignore")
    environment: str = "development"
    development_password_min_length: int = Field(default=6, ge=6, le=128)
    privileged_password_min_length: int = Field(default=14, ge=14, le=128)
    windows_local_test_password_policy: bool = False
    database_url: str = "postgresql+psycopg://127.0.0.1:5432/lingaasys360"
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:5173", "http://localhost:5173"]
    )
    windows_local_absolute_sessions: bool = False
    monitoring_foundation_enabled: bool = False
    monitoring_import_enabled: bool = False
    # Native/schema qualification is incomplete; device ingestion is test-only.
    monitoring_device_ingestion_enabled: bool = False
    webauthn_enabled: bool = False
    webauthn_rp_id: str = "localhost"
    webauthn_origin: str = "https://localhost:5173"
    monitoring_retention_days: int = Field(default=90, ge=1, le=365)
    screenshot_retention_days: int = Field(default=7, ge=1, le=30)
    absolute_session_hours: int = Field(default=8, ge=1, le=24)
    privileged_absolute_session_hours: int = Field(default=4, ge=1, le=8)
    session_ttl_minutes: int = Field(default=15, ge=5, le=1440)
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
    smtp_tls_mode: str = "system"
    smtp_ca_file: str | None = None
    smtp_cert_sha256: str | None = None
    agent_heartbeat_interval_seconds: int = Field(default=60, ge=15, le=3600)
    agent_offline_threshold_seconds: int = Field(default=300, ge=60, le=86400)
    agent_artifact_storage_root: str = "apps/agent/dist/windows"
    agent_artifact_manifest_path: str = "apps/agent/dist/windows/manifest.json"
    agent_release_approver_key_file: str = ""
    agent_release_approver_key_sha256: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
