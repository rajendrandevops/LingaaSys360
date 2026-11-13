import base64
import hashlib
import platform
import re
import secrets
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet, InvalidToken
from pwdlib import PasswordHash
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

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


def windows_local_test_password_policy_enabled() -> bool:
    """Explicit opt-in, confined to this Windows loopback development target."""
    settings = get_settings()
    if (
        not settings.windows_local_test_password_policy
        or settings.environment != "development"
        or platform.system() != "Windows"
        or not settings.allowed_origins
        or not set(settings.allowed_origins).issubset(
            {"http://127.0.0.1:5173", "http://localhost:5173"}
        )
    ):
        return False
    try:
        url = make_url(settings.database_url)
        return (
            url.drivername == "postgresql+psycopg"
            and (url.host, url.port, url.database, url.username)
            == ("127.0.0.1", 5432, "lingaasys360", "lingaasys360_app")
            and not url.query
        )
    except (ArgumentError, ValueError):
        return False


def effective_password_policy(*, privileged: bool = True) -> dict:
    settings = get_settings()
    relaxed = windows_local_test_password_policy_enabled() or (
        not privileged and settings.environment in {"development", "test"}
    )
    return {
        "min_length": settings.development_password_min_length
        if relaxed
        else settings.privileged_password_min_length,
        "max_length": 128,
        "require_categories": not relaxed,
    }


def roles_are_privileged(roles) -> bool:
    # Conservative for built-in management roles and custom roles with write access.
    return any(
        "admin" in role.name.casefold()
        or "manager" in role.name.casefold()
        or any(
            permission.key.rsplit(":", 1)[-1] not in {"view", "read"}
            for permission in role.permissions
        )
        for role in roles
    )


def user_password_policy(user) -> dict:
    return effective_password_policy(
        privileged=user.is_super_admin or roles_are_privileged(user.roles)
    )


def password_policy_errors(
    password: str,
    *,
    username: str = "",
    email: str = "",
    display_name: str = "",
    policy: dict | None = None,
) -> list[str]:
    """Validate newly set passwords without changing their Unicode text.

    Normalization is used only to compare common and account-specific terms.
    """
    policy = policy if policy is not None else effective_password_policy()
    errors: list[str] = []
    if len(password) < policy["min_length"]:
        errors.append(f"Use at least {policy['min_length']} characters.")
    if len(password) > policy["max_length"]:
        errors.append(f"Use at most {policy['max_length']} characters.")
    if password and password.isspace():
        errors.append("Password must not contain only whitespace.")
    if policy["require_categories"] and not any("A" <= char <= "Z" for char in password):
        errors.append("Include an uppercase ASCII letter (A–Z).")
    if policy["require_categories"] and not any("a" <= char <= "z" for char in password):
        errors.append("Include a lowercase ASCII letter (a–z).")
    if policy["require_categories"] and not any("0" <= char <= "9" for char in password):
        errors.append("Include an ASCII digit (0–9).")
    if policy["require_categories"] and not any(
        33 <= ord(char) <= 47
        or 58 <= ord(char) <= 64
        or 91 <= ord(char) <= 96
        or 123 <= ord(char) <= 126
        for char in password
    ):
        errors.append("Include an ASCII punctuation mark (for example !, @, or #).")
    if any(0xD800 <= ord(char) <= 0xDFFF for char in password):
        errors.append("Password contains invalid Unicode text.")
    comparable = "".join(char for char in password.lower() if char.isalnum())
    if comparable in {
        "123456",
        "1234567",
        "12345678",
        "123456789",
        "1234567890",
        "654321",
        "111111",
        "000000",
        "abc123",
        "abcdef",
    } or re.fullmatch(
        r"(?:password|passw0rd|qwerty|welcome|letmein|admin|administrator|changeme|iloveyou)[0-9]*",
        comparable,
    ):
        errors.append("Choose a password that is not commonly used.")
    identity_parts = [username, email.split("@", 1)[0], display_name]
    identity_parts.extend(re.split(r"[\W_]+", display_name, flags=re.UNICODE))
    identifiers = {
        "".join(char for char in part.lower() if char.isalnum()) for part in identity_parts
    }
    if any(len(identifier) >= 3 and identifier in comparable for identifier in identifiers):
        errors.append("Do not include your username, email name, or display name.")
    if "lingaasys360" in comparable or "lingaasys" in comparable:
        errors.append("Do not include the organization name.")
    return errors
