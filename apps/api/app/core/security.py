import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet, InvalidToken
from pwdlib import PasswordHash

from app.core.config import get_settings

password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    return password_hash.verify(password, encoded)


def new_session_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(48)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def session_expiry() -> datetime:
    return datetime.now(UTC) + timedelta(minutes=get_settings().session_ttl_minutes)


def _secret_box() -> Fernet:
    configured = get_settings().secret_encryption_key
    if not configured:
        raise RuntimeError("LINGAASYS_SECRET_ENCRYPTION_KEY must be configured")
    try:
        key = configured.encode("ascii")
        Fernet(key)
    except (ValueError, UnicodeEncodeError):
        key = base64.urlsafe_b64encode(hashlib.sha256(configured.encode()).digest())
    return Fernet(key)


def protect_secret(value: str) -> bytes:
    return _secret_box().encrypt(value.encode("utf-8"))


def reveal_secret(value: bytes) -> str:
    try:
        return _secret_box().decrypt(value).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Stored secret cannot be decrypted with the configured key") from exc


def password_policy_errors(password: str, *, username: str = "", email: str = "") -> list[str]:
    errors: list[str] = []
    lowered = password.casefold()
    common = {
        "password",
        "password123",
        "qwerty123",
        "administrator",
        "admin123456",
        "welcome123",
        "letmein123",
    }
    if len(password) < 14:
        errors.append("Use at least 14 characters")
    if len(password) > 128:
        errors.append("Use no more than 128 characters")
    if lowered in common:
        errors.append("Choose a password that is not commonly used")
    for personal in (username, email.split("@", 1)[0] if email else ""):
        if len(personal) >= 3 and personal.casefold() in lowered:
            errors.append("Do not include the username or email name")
            break
    character_groups = sum(
        (
            any(char.islower() for char in password),
            any(char.isupper() for char in password),
            any(char.isdigit() for char in password),
            any(not char.isalnum() for char in password),
        )
    )
    if len(password) < 20 and character_groups < 3:
        errors.append("Use at least three of lowercase, uppercase, number, and symbol")
    return errors
