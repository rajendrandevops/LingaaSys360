"""Interactive, explicitly approved setup for a fresh local Windows database."""

import argparse
import getpass
import json
import os
import secrets
import subprocess
from pathlib import Path

import psycopg
from cryptography.fernet import Fernet
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / "apps/api/.env"
DATABASE = "lingaasys360"
ROLE = "lingaasys360_app"
STAGE = "argument validation"


class IdentityCheckError(RuntimeError):
    """Contains only fixed condition labels, never connection exception text."""


def verify_server_identity(conn):
    row = conn.execute(
        "SELECT current_database(), current_user, host(inet_server_addr()), "
        "inet_server_port(), inet_server_addr()::text, "
        "current_setting('server_version'), current_setting('server_version_num')::int, "
        "current_setting('port')::int, session_user, "
        "current_setting('server_encoding'), current_setting('client_encoding'), "
        "current_setting('transaction_read_only')"
    ).fetchone()
    if row is None or len(row) != 12:
        raise IdentityCheckError("server identity result shape")
    labels = (
        "database", "effective role", "server host", "server port", "raw server address",
        "server version", "server version number", "configured port", "authenticated role",
        "server encoding", "client encoding", "transaction read-only",
    )
    # Explicit allowlist of server metadata; never print conninfo or an exception.
    for label, value in zip(labels, row, strict=True):
        print(f"Identity {label}: {json.dumps(value, ensure_ascii=True)}")
    checks = (
        ("database must be postgres", row[0] == "postgres"),
        ("effective role must be postgres", row[1] == "postgres"),
        ("server host must be exactly 127.0.0.1", row[2] == "127.0.0.1"),
        ("server port must be 5432", row[3] == 5432),
        ("configured port must be 5432", row[7] == 5432),
        ("authenticated role must be postgres", row[8] == "postgres"),
        ("server must be PostgreSQL 15 or newer", isinstance(row[6], int) and row[6] >= 150000),
    )
    failed = []
    for label, passed in checks:
        print(f"Identity check: {label}: {'PASS' if passed else 'FAIL'}")
        if not passed:
            failed.append(label)
    if failed:
        raise IdentityCheckError("; ".join(failed))


def set_stage(value):
    global STAGE
    STAGE = value
    print(f"Stage: {value}", flush=True)


def safe_failure(exc):
    # Never print exception text: connection errors can contain credentials.
    code = getattr(exc, "sqlstate", None)
    suffix = f" (SQLSTATE {code})" if (
        isinstance(code, str) and len(code) == 5
        and code.isascii() and code.isalnum()
    ) else ""
    if isinstance(exc, IdentityCheckError):
        # The class is raised only with fixed condition labels above.
        hint = f"Failed identity condition: {exc}. No setup performed."
    elif isinstance(exc, psycopg.Error):
        # Classify locally but return fixed text only, including for libpq errors
        # that do not expose SQLSTATE on connection failure.
        if "password authentication failed" in str(exc).lower():
            hint = "PostgreSQL rejected the supplied password. No password was changed."
        elif "no password supplied" in str(exc).lower():
            hint = "PostgreSQL requires a password. No password was changed."
        else:
            hint = "Database operation failed; check local connectivity and privileges."
    elif isinstance(exc, PermissionError):
        hint = "Windows denied file access; no ACL or authentication bypass was attempted."
    elif isinstance(exc, subprocess.SubprocessError):
        hint = "Windows account lookup or file ACL operation failed."
    elif isinstance(exc, RuntimeError):
        hint = "A safety precondition failed. Preserve existing resources."
    else:
        hint = "Local file operation failed. Preserve any partial configuration."
    return f"Failed at {STAGE}{suffix}. {hint} Sensitive details withheld."


def diagnose(conn):
    set_stage("read-only resource inspection")
    database = conn.execute(
        "SELECT d.datname, r.rolname FROM pg_database d "
        "JOIN pg_roles r ON r.oid = d.datdba WHERE d.datname = %s", (DATABASE,)
    ).fetchone()
    role = conn.execute(
        "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication "
        "FROM pg_roles WHERE rolname = %s", (ROLE,)
    ).fetchone()
    print(f"Development database exists: {database is not None}")
    if database:
        print(f"Development database owned by expected role: {database[1] == ROLE}")
    print(f"Development role exists: {role is not None}")
    if role:
        print(f"Development role login enabled: {role[0]}")
        print(f"Development role has elevated privileges: {any(role[1:])}")
    print(f"Backend environment exists: {ENV.exists()}")
    if ENV.exists():
        print(f"Backend environment is empty: {ENV.stat().st_size == 0}")
    print("Read-only diagnosis complete. No resources, passwords, or configuration changed.")


def protect_file(path):
    sid = subprocess.check_output(
        [
            "powershell.exe", "-NoProfile", "-Command",
            "[Security.Principal.WindowsIdentity]::GetCurrent().User.Value",
        ],
        text=True,
    ).strip()
    if not sid.startswith("S-1-"):
        raise RuntimeError("Could not identify the current Windows account")
    subprocess.run(
        [
            "icacls.exe", str(path), "/inheritance:r", "/grant:r",
            f"*{sid}:(F)", "*S-1-5-18:(F)", "*S-1-5-32-544:(F)",
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approve-new-local-database", action="store_true")
    parser.add_argument("--diagnose", action="store_true", help="Read-only authentication/resource checks")
    args = parser.parse_args()
    if args.diagnose and args.approve_new_local_database:
        parser.error("Choose either diagnosis or approved setup, never both")
    if os.name != "nt" or not (args.approve_new_local_database or args.diagnose):
        parser.error("Windows and explicit approval of a fresh local database are required")
    if ENV.exists() and not args.diagnose:
        parser.error("Existing apps/api/.env: refusing to overwrite or modify credentials")
    set_stage("hidden administrator password prompt")
    password = getpass.getpass("Local PostgreSQL postgres administrator password: ")
    # No service file, inherited URL, or remote host is used.
    set_stage("local administrator authentication")
    with psycopg.connect(
        host="127.0.0.1", port=5432, dbname="postgres", user="postgres",
        password=password, connect_timeout=5, autocommit=True,
        options="-c default_transaction_read_only=on -c statement_timeout=5000"
        if args.diagnose else "-c statement_timeout=10000",
    ) as conn:
        password = None
        set_stage("local server identity verification")
        verify_server_identity(conn)
        print("Local postgres administrator authentication and server identity verified.")
        diagnose(conn)
        if args.diagnose:
            return
        set_stage("existing resource preflight")
        if conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DATABASE,)).fetchone():
            raise RuntimeError("Database already exists; no changes performed")
        if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,)).fetchone():
            raise RuntimeError("Role already exists; no changes performed")

        # Reserve and restrict the environment file before placing secrets in it.
        # Exclusive creation prevents accidentally replacing another assistant's file.
        set_stage("exclusive environment file creation")
        with ENV.open("x", encoding="utf-8"):
            pass
        set_stage("Windows environment file ACL protection")
        protect_file(ENV)
        set_stage("development configuration preparation")
        role_password = secrets.token_hex(32)
        template = (ROOT / "apps/api/.env.example").read_text(encoding="utf-8")
        values = {
            "LINGAASYS_DATABASE_URL":
                f"postgresql+psycopg://{ROLE}:{role_password}@127.0.0.1:5432/{DATABASE}",
            "LINGAASYS_SECRET_ENCRYPTION_KEY": Fernet.generate_key().decode("ascii"),
        }
        lines = [
            f"{line.split('=', 1)[0]}={values[line.split('=', 1)[0]]}"
            if line.split("=", 1)[0] in values else line
            for line in template.splitlines()
        ]
        # Save recovery configuration before DB operations; never delete partial resources.
        set_stage("restricted development configuration write")
        ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
        set_stage("fresh development role creation")
        conn.execute(sql.SQL(
            "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
            "NOREPLICATION PASSWORD {}"
        ).format(sql.Identifier(ROLE), sql.Literal(role_password)))
        set_stage("fresh development database creation")
        conn.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(
            sql.Identifier(DATABASE), sql.Identifier(ROLE)
        ))
    print("Fresh local database and restricted ignored environment file created.")
    print("No migration executed. Run the approved Alembic commands in the Windows guide.")


if __name__ == "__main__":
    try:
        main()
    except (psycopg.Error, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit(safe_failure(exc)) from None
