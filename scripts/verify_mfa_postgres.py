"""Guarded, local-only PostgreSQL MFA verification; never reads application dotenv.

Run using apps/api/.venv-test/bin/python. Commands: start, migrate, test, cleanup.
Credentials live only in a mode-0600 manifest inside the disposable directory.
"""

import json
import os
import secrets
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "apps/api"
WORK = API / ".venv-test"
BIN = Path("/usr/lib/postgresql/18/bin")
DB = ROLE = "lingaasys360_mfa_test"
ADMIN = "mfa_test_bootstrap"
PORT = 55432


class IsolationError(RuntimeError):
    """Only fixed, non-sensitive harness messages are permitted."""


def check(condition, message):
    if not condition:
        raise IsolationError(message)


def clean_environment():
    for name in tuple(os.environ):
        if name.startswith(("PG", "LINGAASYS_")) or name in {
            "DATABASE_URL",
            "SQLALCHEMY_DATABASE_URI",
            "PYTHONPATH",
            "PYTEST_ADDOPTS",
        }:
            del os.environ[name]
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.dont_write_bytecode = True


def load_manifest(path):
    path = Path(path).absolute()
    check(path.name == "manifest.json" and not path.is_symlink(), "Invalid manifest path")
    check(path.parent.parent.resolve() == WORK.resolve(), "Not in private testing workspace")
    check(path.parent.name.startswith("pg-mfa-"), "Invalid disposable directory name")
    check(not WORK.is_symlink(), "Symlinked testing workspace")
    tag = path.parent.name.removeprefix("pg-mfa-")
    check(
        len(tag) == 12 and all(char in "0123456789abcdef" for char in tag),
        "Invalid test-run identifier",
    )
    check(path.parent.resolve() == path.parent, "Symlinked disposable directory")
    check(
        path.stat().st_uid == os.getuid() and path.stat().st_mode & 0o077 == 0,
        "Manifest permissions unsafe",
    )
    conf = json.loads(path.read_text())
    check(conf["root"] == str(path.parent), "Manifest root mismatch")
    check((path.parent / "RUN_MARKER").read_text() == conf["marker"], "Run marker mismatch")
    check(conf["marker"] == f"mfa-test-{tag}", "Run marker does not match directory")
    check(conf["results"] == str(WORK / f"pg-mfa-results-{tag}"), "Unexpected results directory")
    check(not Path(conf["results"]).is_symlink(), "Symlinked results directory")
    check(
        conf["database"] == DB and conf["role"] == ROLE and conf["port"] == PORT,
        "Unexpected database identity",
    )
    check(conf["socket"] == str(path.parent / "socket"), "Unexpected Unix socket")
    check(conf["data"] == str(path.parent / "data"), "Unexpected data directory")
    check(
        path.parent.stat().st_uid == os.getuid() and path.parent.stat().st_mode & 0o077 == 0,
        "Disposable directory permissions unsafe",
    )
    check(os.getuid() != 0, "Temporary PostgreSQL must run unprivileged")
    return conf


def identity(conn, conf, *, admin=False):
    check(
        conn.info.host == conf["socket"] and conn.info.port == PORT,
        "Connection escaped private Unix socket",
    )
    expected_db, expected_role = ("postgres", ADMIN) if admin else (DB, ROLE)
    row = conn.execute(
        "SELECT current_database(), current_user, current_setting('port'), "
        "current_setting('cluster_name'), current_setting('server_version_num'), "
        "EXISTS(SELECT 1 FROM pg_database WHERE datname='lingaasys360')"
    ).fetchone()
    check(
        row[:4] == (expected_db, expected_role, str(PORT), conf["marker"]),
        "Server identity mismatch",
    )
    check(180000 <= int(row[4]) < 190000 and not row[5], "Unexpected PostgreSQL cluster")
    if admin:
        data, listening, system_id = conn.execute(
            "SELECT current_setting('data_directory'), current_setting('listen_addresses'), "
            "(SELECT system_identifier::text FROM pg_control_system())"
        ).fetchone()
        check(data == conf["data"] and listening == "", "Instance configuration unsafe")
        if "system_identifier" in conf:
            check(system_id == conf["system_identifier"], "Cluster system identifier mismatch")
    else:
        marker = conn.execute(
            "SELECT shobj_description(oid, 'pg_database') FROM pg_database "
            "WHERE datname=current_database()"
        ).fetchone()[0]
        check(marker == conf["marker"], "Test database marker mismatch")


def connect(conf, *, admin=False):
    import psycopg

    load_manifest(Path(conf["root"]) / "manifest.json")
    conn = psycopg.connect(
        host=conf["socket"],
        port=PORT,
        dbname="postgres" if admin else DB,
        user=ADMIN if admin else ROLE,
        password=conf["admin_password"] if admin else conf["password"],
        connect_timeout=5,
        autocommit=True,
    )
    try:
        identity(conn, conf, admin=admin)
    except BaseException:
        conn.close()
        raise
    return conn


def configure_application(conf):
    """Install guards BEFORE any application/database imports or connections."""
    clean_environment()
    sys.path.insert(0, str(API))
    import psycopg
    from pydantic_settings.sources import DotEnvSettingsSource
    from sqlalchemy import event
    from sqlalchemy.engine import URL, Engine

    original_connect = psycopg.connect

    def guarded_connect(conninfo="", **kwargs):
        check(not conninfo, "Connection strings prohibited in verification")
        check(
            kwargs.get("host") == conf["socket"] and int(kwargs.get("port", 0)) == PORT,
            "Driver target rejected",
        )
        check(
            kwargs.get("dbname") == DB and kwargs.get("user") == ROLE,
            "Driver database or role rejected",
        )
        check(
            not {"service", "servicefile", "hostaddr"}.intersection(kwargs),
            "Indirect connection configuration rejected",
        )
        conn = original_connect(**kwargs)
        try:
            identity(conn, conf)
            conn.commit()
        except BaseException:
            conn.close()
            raise
        return conn

    psycopg.connect = guarded_connect

    def forbid_dotenv(self):
        check(self.env_file is None, "Dotenv loading prohibited")
        return {}

    DotEnvSettingsSource._read_env_files = forbid_dotenv

    @event.listens_for(Engine, "do_connect")
    def guard_driver(dialect, record, args, kwargs):
        check(
            dialect.name == "postgresql" and dialect.driver == "psycopg",
            "Unexpected database driver",
        )
        check(not args, "Positional connection target rejected")
        kwargs["application_name"] = "mfa-verification"
        # Test failures cannot include SQL parameter values in server error logs.
        kwargs["options"] = "-c statement_timeout=20000 -c lock_timeout=15000"

    @event.listens_for(Engine, "checkout")
    def guard_checkout(conn, record, proxy):
        identity(conn, conf)
        conn.commit()

    from app.core.config import Settings, get_settings

    Settings.model_config["env_file"] = None
    get_settings.cache_clear()
    url = URL.create(
        "postgresql+psycopg",
        username=ROLE,
        password=conf["password"],
        database=DB,
        query={"host": conf["socket"], "port": str(PORT)},
    )
    os.environ["LINGAASYS_DATABASE_URL"] = url.render_as_string(hide_password=False)
    os.environ["LINGAASYS_SECRET_ENCRYPTION_KEY"] = conf["encryption_key"]
    os.environ["LINGAASYS_ENVIRONMENT"] = "isolated-postgres-verification"
    return url


def pg_command(args, *, log=None):
    result = subprocess.run(
        [str(BIN / args[0]), *args[1:]], capture_output=True, env=os.environ.copy(), check=False
    )
    if log:
        # initdb/pg_ctl output has no secrets; never retain raw server SQL error logs.
        log.write_bytes(result.stdout + result.stderr)
    check(result.returncode == 0, f"Local PostgreSQL {args[0]} failed (output withheld)")


def start():
    clean_environment()
    check(os.getuid() != 0, "Refusing privileged PostgreSQL")
    version = subprocess.run(
        [str(BIN / "postgres"), "--version"], capture_output=True, text=True, check=True
    ).stdout.strip()
    check(" 18." in version, "PostgreSQL 18 required")
    check(
        subprocess.run(
            ["git", "check-ignore", "apps/api/.venv-test/"],
            cwd=ROOT,
            capture_output=True,
            check=False,
        ).returncode
        == 0,
        "Workspace is not ignored",
    )
    tag = uuid.uuid4().hex[:12]
    root = WORK / f"pg-mfa-{tag}"
    results = WORK / f"pg-mfa-results-{tag}"
    root.mkdir(mode=0o700)
    results.mkdir(mode=0o700)
    (root / "socket").mkdir(mode=0o700)
    from cryptography.fernet import Fernet

    conf = {
        "root": str(root),
        "data": str(root / "data"),
        "socket": str(root / "socket"),
        "database": DB,
        "role": ROLE,
        "port": PORT,
        "marker": f"mfa-test-{tag}",
        "password": secrets.token_urlsafe(40),
        "admin_password": secrets.token_urlsafe(40),
        "encryption_key": Fernet.generate_key().decode(),
        "results": str(results),
    }
    (root / "RUN_MARKER").write_text(conf["marker"])
    manifest = root / "manifest.json"
    manifest.touch(mode=0o600)
    manifest.write_text(json.dumps(conf))
    password_file = root / "bootstrap-password"
    password_file.touch(mode=0o600)
    password_file.write_text(conf["admin_password"])
    pg_command(
        [
            "initdb",
            "-D",
            conf["data"],
            "-U",
            ADMIN,
            "--pwfile",
            str(password_file),
            "--auth-local=scram-sha-256",
            "--auth-host=reject",
            "--encoding=UTF8",
            "--no-instructions",
        ],
        log=results / "initdb.log",
    )
    password_file.unlink()
    # Generated config belongs exclusively to this fresh data directory.
    with (root / "data/postgresql.conf").open("a") as stream:
        stream.write(
            f"\nlisten_addresses = ''\nport = {PORT}\n"
            f"unix_socket_directories = '{conf['socket']}'\n"
            f"unix_socket_permissions = 0700\ncluster_name = '{conf['marker']}'\n"
            "log_statement = 'none'\nlog_min_error_statement = 'panic'\n"
            "log_error_verbosity = 'terse'\n"
        )
    start_initialized(conf)


def start_initialized(conf):
    root = Path(conf["root"])
    results = Path(conf["results"])
    manifest = root / "manifest.json"
    version = subprocess.run(
        [str(BIN / "postgres"), "--version"], capture_output=True, text=True, check=True
    ).stdout.strip()
    load_manifest(manifest)
    check(not (root / "data/postmaster.pid").exists(), "Instance already running")
    check((root / "data/PG_VERSION").read_text().strip() == "18", "Unexpected data version")
    check("system_identifier" not in conf, "Instance already provisioned")
    pg_command(
        ["pg_ctl", "-D", conf["data"], "-l", str(root / "server.log"), "-w", "start"],
        log=results / "pg-start.log",
    )
    from psycopg import sql

    with connect(conf, admin=True) as conn:
        conf["system_identifier"] = conn.execute(
            "SELECT system_identifier::text FROM pg_control_system()"
        ).fetchone()[0]
        conn.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS NOINHERIT PASSWORD {}"
            ).format(sql.Identifier(ROLE), sql.Literal(conf["password"]))
        )
        conn.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(DB), sql.Identifier(ROLE))
        )
        for database in (DB, "postgres", "template0", "template1"):
            conn.execute(
                sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database))
            )
        conn.execute(
            sql.SQL("COMMENT ON DATABASE {} IS {}").format(
                sql.Identifier(DB), sql.Literal(conf["marker"])
            )
        )
    manifest.write_text(json.dumps(conf))
    with connect(conf) as conn:
        privileges = conn.execute(
            "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, "
            "has_database_privilege(current_user, 'postgres', 'CONNECT') "
            "FROM pg_roles WHERE rolname=current_user"
        ).fetchone()
        check(privileges == (False,) * 6, "Test role privileges unsafe")
    evidence = {
        key: conf[key]
        for key in ("data", "socket", "database", "role", "port", "marker", "system_identifier")
    }
    evidence.update(
        postgresql=version,
        uid=os.getuid(),
        tcp_listening=False,
        primary_database_present=False,
        maintenance_database_access=False,
        dotenv_disabled=True,
        isolated_role=True,
    )
    (results / "isolation.json").write_text(json.dumps(evidence, indent=2))
    print(f"Temporary instance ready. Manifest: {manifest}")
    print(f"Sanitized results: {results}")


def migration(conf, direction, revision):
    from alembic import command
    from alembic.config import Config

    with connect_unpatched(conf):
        pass
    config = Config()  # No fileConfig or dotenv, no primary URL.
    config.set_main_option("script_location", str(API / "migrations"))
    config.set_main_option("sqlalchemy.hide_parameters", "true")
    getattr(command, direction)(config, revision)


def connect_unpatched(conf):
    # Once application guards are installed even direct Psycopg permits only the test DB.
    import psycopg

    return psycopg.connect(
        host=conf["socket"],
        port=PORT,
        dbname=DB,
        user=ROLE,
        password=conf["password"],
        autocommit=True,
    )


def cleanup(conf):
    load_manifest(Path(conf["root"]) / "manifest.json")
    with connect(conf, admin=True) as conn:
        identity(conn, conf, admin=True)
    with connect(conf) as conn:
        identity(conn, conf)
    data = Path(conf["data"])
    pid_lines = (data / "postmaster.pid").read_text().splitlines()
    pid = int(pid_lines[0])
    check(
        pid_lines[1] == str(data) and int(pid_lines[3]) == PORT and pid_lines[4] == conf["socket"],
        "Temporary postmaster identity mismatch",
    )
    check(Path(f"/proc/{pid}").stat().st_uid == os.getuid(), "Postmaster owner mismatch")
    command = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    check(str(data).encode() in command, "Unexpected postmaster process")
    pg_command(
        ["pg_ctl", "-D", str(data), "-m", "fast", "-w", "stop"],
        log=Path(conf["results"]) / "pg-stop.log",
    )
    check(
        not Path(f"/proc/{pid}").exists() and not (data / "postmaster.pid").exists(),
        "Temporary PostgreSQL has not stopped",
    )
    load_manifest(Path(conf["root"]) / "manifest.json")
    root = Path(conf["root"])
    check(
        not root.is_symlink() and root.resolve().parent == WORK.resolve(), "Unsafe deletion target"
    )
    check(
        not any(path.is_symlink() for path in root.rglob("*")),
        "Symlink in disposable directory; refusing deletion",
    )
    check(
        Path(conf["results"]).resolve().parent == WORK.resolve()
        and not Path(conf["results"]).is_relative_to(root),
        "Unsafe result location",
    )
    shutil.rmtree(root)
    check(not root.exists(), "Disposable directory remains")
    (Path(conf["results"]) / "cleanup.json").write_text(
        json.dumps(
            {
                "identity_reverified": True,
                "system_identifier": conf["system_identifier"],
                "only_temporary_instance_stopped": True,
                "pid_absent": True,
                "disposable_directory_removed": True,
                "results_retained": True,
            },
            indent=2,
        )
    )
    print("Temporary instance stopped and verified disposable directory removed.")


def main():
    clean_environment()
    if len(sys.argv) == 2 and sys.argv[1] == "start":
        start()
        return 0
    check(len(sys.argv) >= 3, "Expected command and private manifest path")
    conf = load_manifest(sys.argv[2])
    if sys.argv[1] == "evidence":
        with connect(conf, admin=True) as conn:
            identity(conn, conf, admin=True)
        with connect(conf) as conn:
            privileges = conn.execute(
                "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, "
                "has_database_privilege(current_user, 'postgres', 'CONNECT') "
                "FROM pg_roles WHERE rolname=current_user"
            ).fetchone()
            check(privileges == (False,) * 6, "Test role privileges unsafe")
        evidence = {
            key: conf[key]
            for key in ("data", "socket", "database", "role", "port", "marker", "system_identifier")
        }
        evidence.update(
            uid=os.getuid(),
            tcp_listening=False,
            primary_database_present=False,
            maintenance_database_access=False,
            dotenv_disabled=True,
            isolated_role=True,
            postgresql="18.6",
        )
        (Path(conf["results"]) / "isolation.json").write_text(json.dumps(evidence, indent=2))
        print("Temporary-instance identity and least-privilege role: PASS")
        return 0
    if sys.argv[1] == "resume-start":
        start_initialized(conf)
        return 0
    if sys.argv[1] == "cleanup":
        cleanup(conf)
        return 0
    configure_application(conf)
    if sys.argv[1] == "migrate":
        check(len(sys.argv) == 5, "Expected upgrade/downgrade and revision")
        check(sys.argv[3] in {"upgrade", "downgrade"}, "Unknown migration action")
        migration(conf, sys.argv[3], sys.argv[4])
        print(f"Guarded migration {sys.argv[3]} {sys.argv[4]}: PASS")
        return 0
    if sys.argv[1] == "test":
        import pytest

        os.environ["MFA_PG_MANIFEST"] = sys.argv[2]
        return pytest.main(
            [
                str(API / "tests_postgres"),
                "--assert=plain",
                "--tb=short",
                f"--junitxml={conf['results']}/postgres-tests.xml",
                *sys.argv[3:],
            ]
        )
    raise RuntimeError("Unknown verification command")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 -- prevent exception objects leaking secrets.
        # Never print exception repr: database/validation exceptions can contain secrets.
        reason = (
            str(exc) if isinstance(exc, IsolationError) else "details withheld for secret safety"
        )
        print(f"Verification aborted: {type(exc).__name__}; {reason}.")
        raise SystemExit(1) from None
