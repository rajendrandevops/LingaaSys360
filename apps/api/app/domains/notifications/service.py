import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage as MimeEmailMessage
from typing import Literal, Protocol

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import reveal_secret
from app.models.entities import NotificationConfiguration


@dataclass(frozen=True)
class EmailMessage:
    subject: str
    text_body: str
    to: tuple[str, ...]
    cc: tuple[str, ...] = ()


@dataclass(frozen=True)
class EffectiveSmtpConfiguration:
    source: Literal["server", "database"]
    host: str
    port: int
    security_mode: str
    sender_address: str
    sender_display_name: str
    auth_username: str | None
    password: str | None
    timeout_seconds: int
    test_recipient: str | None = None
    test_status: str = "not_tested"
    is_enabled: bool = False
    last_tested_at: object | None = None

    @property
    def password_configured(self) -> bool:
        return bool(self.password)


class EmailProvider(Protocol):
    def send(self, message: EmailMessage) -> None:
        """Deliver a message without exposing provider credentials to callers."""


class DisabledEmailProvider:
    def send(self, message: EmailMessage) -> None:
        raise RuntimeError(
            "Email delivery is disabled. Configure an approved server-side provider first."
        )


_email_adapter = TypeAdapter(EmailStr)
SUPPORTED_SMTP_SECURITY_MODES = {"starttls", "tls", "none"}


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _valid_email(value: str) -> str | None:
    try:
        return str(_email_adapter.validate_python(value)).lower()
    except ValidationError:
        return None


def server_smtp_configuration() -> EffectiveSmtpConfiguration | None:
    settings = get_settings()
    host = _clean(settings.smtp_host)
    sender_address = _valid_email(_clean(settings.smtp_from_email))
    security_mode = _clean(settings.smtp_security_mode).lower()
    username = _clean(settings.smtp_username) or None
    password = settings.smtp_password or None
    if not host or not sender_address or security_mode not in SUPPORTED_SMTP_SECURITY_MODES:
        return None
    if bool(username) != bool(password):
        return None
    if security_mode == "none" and username:
        return None
    return EffectiveSmtpConfiguration(
        source="server",
        host=host,
        port=settings.smtp_port,
        security_mode=security_mode,
        sender_address=sender_address,
        sender_display_name=_clean(settings.smtp_from_name) or "LingaaSys360",
        auth_username=username,
        password=password,
        timeout_seconds=settings.smtp_timeout_seconds,
        is_enabled=True,
    )


def database_smtp_configuration(
    db: Session, *, require_ready: bool = False
) -> EffectiveSmtpConfiguration | None:
    statement = (
        select(NotificationConfiguration)
        .where(NotificationConfiguration.provider == "smtp")
        .order_by(NotificationConfiguration.created_at)
    )
    config = db.scalar(statement)
    if not config:
        return None
    if require_ready and (not config.is_enabled or config.test_status != "passed"):
        return None
    password = reveal_secret(config.password_ciphertext) if config.password_ciphertext else None
    return EffectiveSmtpConfiguration(
        source="database",
        host=config.host,
        port=config.port,
        security_mode=config.security_mode,
        sender_address=config.sender_address,
        sender_display_name=config.sender_display_name,
        auth_username=config.auth_username,
        password=password,
        timeout_seconds=config.timeout_seconds,
        test_recipient=config.test_recipient,
        test_status=config.test_status,
        is_enabled=config.is_enabled,
        last_tested_at=config.last_tested_at,
    )


def get_effective_smtp_configuration(
    db: Session, *, require_ready: bool = False
) -> EffectiveSmtpConfiguration | None:
    # Server-managed SMTP is authoritative when all required LINGAASYS_SMTP_*
    # values are valid. Database SMTP remains the backward-compatible fallback.
    server_config = server_smtp_configuration()
    if server_config:
        return server_config
    return database_smtp_configuration(db, require_ready=require_ready)


def send_smtp_message(
    configuration: EffectiveSmtpConfiguration,
    *,
    recipient: str,
    subject: str,
    body: str,
) -> None:
    if not configuration.host:
        raise RuntimeError("SMTP is not configured")
    if configuration.security_mode == "none" and configuration.auth_username:
        raise RuntimeError("SMTP authentication requires TLS or STARTTLS")
    message = MimeEmailMessage()
    message["Subject"] = subject
    message["From"] = (
        f"{configuration.sender_display_name} <{configuration.sender_address}>"
        if configuration.sender_display_name
        else configuration.sender_address
    )
    message["To"] = recipient
    message.set_content(body)
    context = ssl.create_default_context()
    if configuration.security_mode == "tls":
        client_context = smtplib.SMTP_SSL(
            configuration.host,
            configuration.port,
            timeout=configuration.timeout_seconds,
            context=context,
        )
    else:
        client_context = smtplib.SMTP(
            configuration.host,
            configuration.port,
            timeout=configuration.timeout_seconds,
        )
    with client_context as client:
        if configuration.security_mode == "starttls":
            client.starttls(context=context)
        if configuration.auth_username:
            if not configuration.password:
                raise RuntimeError("SMTP password is not configured")
            client.login(configuration.auth_username, configuration.password)
        client.send_message(message)
