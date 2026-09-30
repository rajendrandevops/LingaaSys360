import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage as MimeEmailMessage
from typing import Protocol

from app.core.security import reveal_secret
from app.models.entities import NotificationConfiguration


@dataclass(frozen=True)
class EmailMessage:
    subject: str
    text_body: str
    to: tuple[str, ...]
    cc: tuple[str, ...] = ()


class EmailProvider(Protocol):
    def send(self, message: EmailMessage) -> None:
        """Deliver a message without exposing provider credentials to callers."""


class DisabledEmailProvider:
    def send(self, message: EmailMessage) -> None:
        raise RuntimeError(
            "Email delivery is disabled. Configure an approved server-side provider first."
        )


def send_smtp_message(
    configuration: NotificationConfiguration,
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
            if not configuration.password_ciphertext:
                raise RuntimeError("SMTP password is not configured")
            client.login(
                configuration.auth_username,
                reveal_secret(configuration.password_ciphertext),
            )
        client.send_message(message)
