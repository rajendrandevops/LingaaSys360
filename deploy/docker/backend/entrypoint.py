"""Container-only secret adapter. Never imports application code before validation."""

import ipaddress
import os
import re
import ssl
import sys
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).parent))
from origin_policy import validate_ip_certificate, validate_origin


class DeploymentError(RuntimeError):
    pass


def read_secret(path: str, *, empty: bool = False) -> str:
    source = Path(path)
    if os.name == "posix" and source.stat().st_mode & 0o077:
        raise DeploymentError("Secret files must not grant group/other access")
    raw = source.read_bytes()
    if len(raw) > 65536:
        raise DeploymentError("Secret file exceeds the permitted size")
    value = raw.decode("utf-8").removesuffix("\n").removesuffix("\r")
    if any(c in value for c in "\r\n\0") or (not value and not empty):
        raise DeploymentError("Secret file is empty or contains control delimiters")
    return value


def prepare_environment(source: dict[str, str], mode: str) -> dict[str, str]:
    env = source.copy()
    if env.get("LINGAASYS_DATABASE_URL"):
        raise DeploymentError("Direct database URL overrides are not accepted")
    try:
        staging_ip = validate_origin(env)
        if staging_ip:
            validate_ip_certificate("/run/secrets/tls_certificate", staging_ip)
    except ValueError as exc:
        raise DeploymentError(str(exc)) from exc
    if env.get("DEPLOY_APPROVED_REVISION") != "e6b4a92f7c31":
        raise DeploymentError("Only the reviewed e6 packaging target is accepted")
    role = "ls360_runtime" if mode == "serve" else "ls360_migrator"
    if env.get("DEPLOY_DB_USER") != role:
        raise DeploymentError("Database role does not match the container operation")
    database = env.get("DEPLOY_DB_NAME", "")
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", database):
        raise DeploymentError("Invalid deployment database name")
    password = read_secret(env["DEPLOY_DB_PASSWORD_FILE"])
    if len(password) < 32:
        raise DeploymentError(
            "Use a deployment database password of at least 32 characters"
        )
    env["LINGAASYS_DATABASE_URL"] = (
        f"postgresql+psycopg://{role}:{quote(password, safe='')}@db:5432/{database}"
    )
    key = read_secret("/run/secrets/app_encryption_key")
    if len(key) < 32:
        raise DeploymentError("Application encryption key is too short")
    env["LINGAASYS_SECRET_ENCRYPTION_KEY"] = key
    if mode == "serve":
        ipaddress.IPv4Address(env["DEPLOY_FORWARDED_PROXY_IP"])
        smtp_password = read_secret("/run/secrets/smtp_password", empty=True)
        if env.get("LINGAASYS_SMTP_HOST"):
            if env.get("LINGAASYS_SMTP_SECURITY_MODE") not in {"starttls", "tls"}:
                raise DeploymentError("Server-managed SMTP requires TLS or STARTTLS")
            if env.get("LINGAASYS_SMTP_TLS_MODE") != "system":
                raise DeploymentError(
                    "Use the reviewed CA bundle with certificate validation"
                )
            if not env.get("LINGAASYS_SMTP_USERNAME") or not smtp_password:
                raise DeploymentError(
                    "Zimbra submission requires its dedicated credentials"
                )
            from email_validator import validate_email

            validate_email(
                env.get("LINGAASYS_SMTP_FROM_EMAIL", ""), check_deliverability=False
            )
            port = int(env.get("LINGAASYS_SMTP_PORT", "587"))
            if not 1 <= port <= 65535:
                raise DeploymentError("Invalid SMTP port")
            ssl.create_default_context(cafile=env["SSL_CERT_FILE"])
        env["LINGAASYS_SMTP_PASSWORD"] = smtp_password
    return env


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "help"
    if mode == "help":
        print(
            "serve | inspect | migrate --approve-execution --expected-current REV|empty "
            "--expected-system-id ID --target e6b4a92f7c31"
        )
        return 0
    if mode not in {"serve", "inspect", "migrate"}:
        raise DeploymentError("Unsupported container operation")
    env = prepare_environment(dict(os.environ), mode)
    os.environ.clear()
    os.environ.update(env)
    sys.path.insert(0, str(Path(__file__).parent))
    import migrate

    if mode == "serve":
        migrate.verify_runtime(
            env["LINGAASYS_DATABASE_URL"], env["DEPLOY_APPROVED_REVISION"]
        )
        os.execv(
            sys.executable,
            [
                sys.executable,
                "-I",
                "-B",
                "-m",
                "uvicorn",
                "app.main:app",
                "--app-dir",
                "/opt/api",
                "--host",
                "0.0.0.0",
                "--port",
                "8000",
                "--workers",
                "1",
                "--proxy-headers",
                "--forwarded-allow-ips",
                env["DEPLOY_FORWARDED_PROXY_IP"],
                "--no-access-log",
                "--log-level",
                "warning",
            ],
        )
    return migrate.main(mode, sys.argv[2:])


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except DeploymentError as exc:
        print(f"Deployment refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    except Exception:  # noqa: BLE001 - deliberately sanitize all secret/driver exceptions
        # Never print exception SQL parameters, URLs, passwords or credential values.
        print(
            "Deployment refused: secret/configuration/database gate failed; details withheld",
            file=sys.stderr,
        )
        raise SystemExit(2) from None
