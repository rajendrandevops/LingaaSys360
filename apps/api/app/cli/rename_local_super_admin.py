"""Explicit, interactive Windows-local Super Admin identity update; never resets secrets."""

import argparse
import getpass
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import Settings, get_settings
from app.core.security import hash_token
from app.domains.auth.freshness import check_recent_authentication
from app.domains.auth.service import session_satisfies_policy, session_timeout_minutes, utc_aware
from app.domains.auth.state import invalidate_security
from app.models.entities import AuthSession, User

EXPECTED_USERNAME = "local-recovery-5e74f3e5f640"
TARGET_USERNAME = "admin"
TARGET_DISPLAY_NAME = "Super Admin"
API_URL = "http://127.0.0.1:8000/api/v1"


class LocalRenameError(RuntimeError):
    """Contains only fixed, non-secret operator diagnostics."""


def validate_local_settings(settings: Settings) -> None:
    url = make_url(settings.database_url)
    if (
        settings.environment != "development"
        or (url.drivername, url.host, url.port, url.database, url.username)
        != ("postgresql+psycopg", "127.0.0.1", 5432, "lingaasys360", "lingaasys360_app")
        or url.query
    ):
        raise LocalRenameError(
            "Refused: expected Windows-local development configuration was not selected."
        )


def validate_database_identity(db: Session) -> None:
    if db.bind.dialect.name != "postgresql":
        raise LocalRenameError("Refused: PostgreSQL is required.")
    row = db.execute(
        text(
            "SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port(), "
            "pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database()"
        )
    ).one()
    if tuple(row) != ("lingaasys360", "lingaasys360_app", "127.0.0.1", 5432, "lingaasys360_app"):
        raise LocalRenameError(
            "Refused: actual server/database/role/ownership identity did not match."
        )


def expected_administrator(db: Session, *, lock: bool = False) -> User:
    query = select(User).where(User.username == EXPECTED_USERNAME)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    user = db.scalar(query)
    if not user or not user.is_super_admin or not user.is_active or user.deleted_at:
        raise LocalRenameError("Refused: expected active Super Admin was not found.")
    if user.locked_until and utc_aware(user.locked_until) > datetime.now(UTC):
        raise LocalRenameError(
            "Refused: the account is locked; use the supported recovery workflow."
        )
    collision = db.scalar(
        select(User.id).where(
            (func.lower(User.username) == TARGET_USERNAME)
            | (func.lower(User.email) == TARGET_USERNAME)
        )
    )
    if collision:
        raise LocalRenameError(
            "Refused: admin is already an account identifier. No records were changed."
        )
    return user


def rename_authenticated_administrator(db: Session, token: str, authenticated_user_id: str) -> str:
    """Caller owns the transaction; any failure rolls back rename, audit and revocation."""
    validate_database_identity(db)
    # Serialize identifier changes against concurrent user creation/rename.
    # The configured lock timeout fails closed instead of waiting indefinitely.
    if db.bind.dialect.name == "postgresql":
        db.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
    user = expected_administrator(db, lock=True)
    if str(user.id) != authenticated_user_id:
        raise LocalRenameError(
            "Refused: authenticated identity did not match the expected account."
        )
    session = db.scalar(
        select(AuthSession)
        .where(AuthSession.user_id == user.id, AuthSession.token_hash == hash_token(token))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = datetime.now(UTC)
    if (
        not session
        or session.revoked_at
        or session.verification_attempt_count >= 5
        or min(
            utc_aware(session.expires_at),
            utc_aware(session.last_activity_at) + timedelta(minutes=session_timeout_minutes(db)),
        )
        <= now
        or not session_satisfies_policy(db, user, session)
    ):
        raise LocalRenameError("Refused: authenticated local session is invalid or expired.")
    check_recent_authentication(user, session, require_mfa=True)
    previous_display_name = user.display_name
    user.username = TARGET_USERNAME
    user.display_name = TARGET_DISPLAY_NAME
    user.two_factor_required = True
    invalidate_security(db, user)
    record_audit(
        db,
        action="operator.local_super_admin_renamed",
        actor=user,
        target_type="user",
        target_id=str(user.id),
        source_ip="127.0.0.1",
        metadata={
            "previous_username": EXPECTED_USERNAME,
            "username": TARGET_USERNAME,
            "previous_display_name": previous_display_name,
            "display_name": TARGET_DISPLAY_NAME,
            "reason": "approved_windows_local_recovery",
        },
    )
    db.flush()
    return str(user.id)


def authenticate_interactively() -> tuple[str, str]:
    password = getpass.getpass("Current administrator password (hidden): ")
    with httpx.Client(timeout=10, follow_redirects=False, trust_env=False) as client:
        response = client.post(
            API_URL + "/auth/login", json={"username": EXPECTED_USERNAME, "password": password}
        )
        password = None
        if response.status_code != 200:
            raise LocalRenameError(
                "Authentication failed. No rename performed; use normal sign-in/recovery."
            )
        data = response.json()["data"]
        if data.get("authentication_state") != "second_factor_required":
            raise LocalRenameError(
                "MFA confirmation required. Complete required password/enrollment steps in the application first."
            )
        code = getpass.getpass("Current TOTP or an unused recovery code (hidden): ")
        response = client.post(
            API_URL + "/auth/challenge/verify",
            json={
                "pending_token": data["pending_token"],
                "code": code.strip(),
            },
        )
        code = None
        if response.status_code != 200:
            raise LocalRenameError(
                "MFA confirmation failed. No rename performed; use a fresh code or supported recovery."
            )
        result = response.json()["data"]
        if (
            result.get("authentication_state") != "authenticated"
            or not result["user"]["is_super_admin"]
        ):
            raise LocalRenameError("Refused: a verified Super Admin session was not issued.")
        return result["access_token"], str(result["user"]["id"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Authenticate privately and confirm the approved username/display-name update",
    )
    args = parser.parse_args()
    if os.name != "nt":
        raise LocalRenameError("Refused: this operator command is Windows-local only.")
    for name in tuple(os.environ):
        if name.startswith("PG"):
            del os.environ[name]
    # Align the application policy/encryption settings used by proof validation
    # with the explicit local API environment, even when invoked from repo root.
    os.chdir(Path(__file__).resolve().parents[2])
    get_settings.cache_clear()
    settings = get_settings()
    validate_local_settings(settings)
    engine = create_engine(
        settings.database_url,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "options": "-c lock_timeout=3000 -c statement_timeout=10000",
        },
    )
    token = None
    committed = False
    try:
        with Session(engine) as db:
            with db.begin():
                db.execute(text("SET TRANSACTION READ ONLY"))
                validate_database_identity(db)
                expected_administrator(db)
        print("Local target and account checks passed. No rename performed.")
        if not args.apply:
            print("Run with --apply only when ready for private password/MFA confirmation.")
            return 0
        if not sys.stdin.isatty():
            raise LocalRenameError(
                "Refused: --apply requires your own interactive terminal for hidden authentication."
            )
        print("Approved target: username admin; display name Super Admin; role unchanged.")
        if (
            input("Type RENAME admin to confirm this authorized local operation: ")
            != "RENAME admin"
        ):
            raise LocalRenameError("Cancelled. No rename performed.")
        token, user_id = authenticate_interactively()
        with Session(engine) as db, db.begin():
            rename_authenticated_administrator(db, token, user_id)
        committed = True
        print(
            "Identity update committed: username admin; display name Super Admin. Original user ID/records preserved; all old sessions revoked."
        )
        print("Sign in as admin with your existing password and MFA.")
        print(
            "Existing recovery credential snapshots were not rewritten; they are not the account source of truth."
        )
        return 0
    finally:
        if token and not committed:
            # A failed rename must not leave the operator's temporary login active.
            try:
                with httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client:
                    client.post(
                        API_URL + "/auth/logout", headers={"Authorization": "Bearer " + token}
                    )
            except httpx.HTTPError:
                print(
                    "Temporary session logout could not be confirmed; use normal session revocation."
                )
        engine.dispose()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except LocalRenameError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:  # noqa: BLE001 -- never print SQL parameters, tokens or secrets
        raise SystemExit(
            "Local rename failed; transaction rolled back where possible. Inspect account state before retrying; secrets withheld."
        ) from None
