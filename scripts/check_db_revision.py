"""Read-only local-development schema gate. This module never runs migrations."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps/api"
SUPPORTED_REVISION = "9a4e2c7d1b60"
OPTIONAL_MONITORING_REVISION = "4b7e91a0c2d3"
OPTIONAL_WEBAUTHN_REVISION = "c7f31a9b2e60"
REQUIRED_AGENT_AUTHORIZATION_REVISION = "e6b4a92f7c31"
SUPPORTED_REPOSITORY_HEADS = {
    (SUPPORTED_REVISION,),
    (OPTIONAL_MONITORING_REVISION,),
    (OPTIONAL_WEBAUTHN_REVISION,),
    (REQUIRED_AGENT_AUTHORIZATION_REVISION,),
}


class RevisionCheckError(RuntimeError):
    """Fixed, safe diagnostics; connection exceptions must never be printed."""


def check_revisions(
    current, heads, ancestors, *, monitoring_enabled=False, webauthn_enabled=False
):
    heads = tuple(heads)
    current = tuple(current)
    if heads not in SUPPORTED_REPOSITORY_HEADS:
        raise RevisionCheckError(
            "Repository migrations differ from the supported schema. Review the application "
            "and migration together before starting development services."
        )
    if heads == (REQUIRED_AGENT_AUTHORIZATION_REVISION,):
        if current == heads:
            return
        if len(current) == 1 and current[0] in ancestors:
            state = "behind the supported revision"
        elif not current:
            state = "missing its migration revision"
        else:
            state = "ahead of, unknown to, or divergent from the supported revision"
        raise RevisionCheckError(
            f"Database schema is {state}. Supported revision: "
            f"{REQUIRED_AGENT_AUTHORIZATION_REVISION}. Startup has been refused. "
            "Obtain migration approval and follow docs/local-database-recovery.md; "
            "no migration was executed."
        )
    if tuple(current) == (OPTIONAL_WEBAUTHN_REVISION,) and tuple(heads) == (
        OPTIONAL_WEBAUTHN_REVISION,
    ):
        return
    if webauthn_enabled:
        raise RevisionCheckError(
            "WebAuthn requires separately approved optional schema; no migration was executed."
        )
    if tuple(current) == (OPTIONAL_MONITORING_REVISION,) and tuple(heads) in {
        (OPTIONAL_MONITORING_REVISION,),
        (OPTIONAL_WEBAUTHN_REVISION,),
    }:
        return
    if tuple(current) == (SUPPORTED_REVISION,) and not monitoring_enabled:
        return
    if tuple(current) == (SUPPORTED_REVISION,) and monitoring_enabled:
        raise RevisionCheckError(
            f"Monitoring foundation requires approved schema {OPTIONAL_MONITORING_REVISION}. "
            "Startup has been refused; no migration was executed."
        )
    if len(current) == 1 and current[0] in ancestors:
        state = "behind the supported revision"
    elif not current:
        state = "missing its migration revision"
    else:
        state = "ahead of, unknown to, or divergent from the supported revision"
    raise RevisionCheckError(
        f"Database schema is {state}. Supported revision: {SUPPORTED_REVISION}. "
        "Startup has been refused. Obtain migration approval and follow "
        "docs/local-database-recovery.md; no migration was executed."
    )


def connection_arguments(database_url):
    from sqlalchemy.engine import make_url

    url = make_url(database_url)
    allowed_hosts = {"127.0.0.1", "localhost", "::1", "/var/run/postgresql"}
    if (
        url.get_backend_name() != "postgresql"
        or url.database != "lingaasys360"
        or not url.username
        or url.host not in allowed_hosts | {None}
        or (url.port or 5432) != 5432
        or set(url.query) - {"host", "port", "sslmode"}
        or url.query.get("host", url.host or "127.0.0.1") not in allowed_hosts
        or int(url.query.get("port", url.port or 5432)) != 5432
    ):
        raise RevisionCheckError(
            "Database configuration must target the local lingaasys360 development database "
            "on port 5432. Connection details have been withheld."
        )
    arguments = {
        "host": url.query.get("host", url.host or "127.0.0.1"),
        "port": 5432,
        "dbname": "lingaasys360",
        "user": url.username,
        "password": url.password,
        "connect_timeout": 5,
        "application_name": "lingaasys360-readonly-schema-check",
        "options": "-c default_transaction_read_only=on -c statement_timeout=10000 -c lock_timeout=1000",
    }
    if "sslmode" in url.query:
        arguments["sslmode"] = url.query["sslmode"]
    return arguments


def inspect_revision(database_url, connect):
    arguments = connection_arguments(database_url)
    with connect(**arguments) as conn:
        conn.execute("BEGIN READ ONLY")
        identity = conn.execute(
            "SELECT current_database(), current_user, current_setting('port'), "
            "current_setting('transaction_read_only')"
        ).fetchone()
        if identity != ("lingaasys360", arguments["user"], "5432", "on"):
            raise RevisionCheckError(
                "Database connection identity check failed; startup refused."
            )
        exists = conn.execute(
            "SELECT to_regclass('public.alembic_version') IS NOT NULL"
        ).fetchone()[0]
        revisions = (
            tuple(
                row[0]
                for row in conn.execute(
                    "SELECT version_num FROM public.alembic_version"
                )
            )
            if exists
            else ()
        )
        conn.rollback()
        return revisions


def load_database_url():
    sys.path.insert(0, str(API))
    from app.core.config import Settings

    # Explicit file location; never source dotenv in a shell or print its contents.
    return Settings(_env_file=API / ".env").database_url


def repository_revisions():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config()
    config.set_main_option("script_location", str(API / "migrations"))
    scripts = ScriptDirectory.from_config(config)
    return scripts.get_heads(), {
        revision.revision for revision in scripts.walk_revisions()
    }


def main():
    # libpq defaults/services must not redirect this read-only check elsewhere.
    for name in tuple(os.environ):
        if name.startswith("PG") or name == "DATABASE_URL":
            del os.environ[name]
    try:
        import psycopg

        heads, ancestors = repository_revisions()
        # Fail repository mismatch before any database connection.
        if tuple(heads) not in SUPPORTED_REPOSITORY_HEADS:
            check_revisions((), heads, ancestors)
        current = inspect_revision(load_database_url(), psycopg.connect)
        from app.core.config import Settings

        settings = Settings(_env_file=API / ".env")
        check_revisions(
            current,
            heads,
            ancestors,
            monitoring_enabled=settings.monitoring_foundation_enabled,
            webauthn_enabled=settings.webauthn_enabled,
        )
    except RevisionCheckError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception:  # noqa: BLE001 -- database exception text may contain credentials.
        print(
            "Could not verify the local database revision. Check PostgreSQL, the private "
            "apps/api/.env and installed API dependencies. Startup refused; no migration executed. "
            "Connection and exception details have been withheld.",
            file=sys.stderr,
        )
        return 2
    print(f"Local database revision {current[0]}: compatible (read-only check).")
    if current == (SUPPORTED_REVISION,) and heads == [OPTIONAL_MONITORING_REVISION]:
        print(
            "Monitoring foundation remains disabled; optional migration requires separate approval."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
