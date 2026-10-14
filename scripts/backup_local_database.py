"""Protected local backup and read-only restore verification. Never restores primary.

Commands: backup; restore BACKUP_DIRECTORY TEMPORARY_INSTANCE_MANIFEST.
The separately guarded verify_mfa_postgres.py owns disposable instance lifecycle.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import verify_mfa_postgres as guard

ROOT = guard.ROOT
API = guard.API
BASE = ROOT / ".local-backups" / "lingaasys360"
REVISION = "9a4e2c7d1b60"
# Permit a protected backup before the separately approved department-scope migration.
BACKUP_REVISIONS = {"e53a7f4b2c19", REVISION}
RESTORABLE_REVISIONS = {"c82b4e916fa0", *BACKUP_REVISIONS}


def protected_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2)
    path.chmod(0o600)


def fingerprint(conn):
    """Schema/ownership metadata and aggregate counts, never business values."""
    queries = {
        "columns": """SELECT c.relname,a.attname,a.attnum,format_type(a.atttypid,a.atttypmod),
            a.attnotnull,pg_get_expr(d.adbin,d.adrelid)
            FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            JOIN pg_attribute a ON a.attrelid=c.oid
            LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum
            WHERE n.nspname='public' AND c.relkind IN ('r','p') AND a.attnum>0 AND NOT a.attisdropped
            ORDER BY c.relname,a.attnum""",
        "constraints": """SELECT c.relname,k.conname,k.contype,k.convalidated,k.condeferrable,
            k.condeferred,pg_get_constraintdef(k.oid)
            FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid
            JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'
            ORDER BY c.relname,k.conname""",
        "indexes": """SELECT c.relname,i.relname,k.indisvalid,k.indisready,pg_get_indexdef(i.oid)
            FROM pg_index k JOIN pg_class c ON c.oid=k.indrelid
            JOIN pg_class i ON i.oid=k.indexrelid JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='public' ORDER BY c.relname,i.relname""",
        "ownership_acl": """SELECT c.relname,c.relkind,pg_get_userbyid(c.relowner),
            COALESCE(c.relacl::text,'') FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','S') ORDER BY c.relname""",
        "schema_acl": """SELECT nspname,pg_get_userbyid(nspowner),COALESCE(nspacl::text,'')
            FROM pg_namespace WHERE nspname='public'""",
    }
    result = {key: [list(row) for row in conn.execute(sql)] for key, sql in queries.items()}
    from psycopg import sql

    tables = conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
    ).fetchall()
    result["table_counts"] = {
        name: conn.execute(
            sql.SQL("SELECT count(*) FROM public.{}").format(sql.Identifier(name))
        ).fetchone()[0]
        for (name,) in tables
    }
    result["revision"] = [
        row[0] for row in conn.execute("SELECT version_num FROM public.alembic_version")
    ]
    result["policy_counts"] = list(
        conn.execute("""SELECT count(*),
        count(*) FILTER(WHERE is_active AND deleted_at IS NULL),
        count(*) FILTER(WHERE is_super_admin AND is_active AND deleted_at IS NULL),
        count(*) FILTER(WHERE two_factor_required),
        count(*) FILTER(WHERE two_factor_method='totp'),
        count(*) FILTER(WHERE password_change_required),
        count(*) FILTER(WHERE security_generation=0) FROM users""").fetchone()
    )
    result["factor_counts"] = list(
        conn.execute("""SELECT count(*),
        count(*) FILTER(WHERE disabled_at IS NOT NULL),
        count(*) FILTER(WHERE verified_at IS NOT NULL AND disabled_at IS NULL),
        count(*) FILTER(WHERE pending_secret_ciphertext IS NOT NULL) FROM totp_enrollments""").fetchone()
    )
    return result


def source_settings():
    guard.clean_environment()
    sys.path.insert(0, str(API))
    from app.core.config import Settings
    from check_db_revision import connection_arguments

    settings = Settings(_env_file=API / ".env")
    arguments = connection_arguments(settings.database_url)
    guard.check(arguments["user"] == "lingaasys360", "Unexpected primary database role")
    guard.check(arguments["host"] in {"localhost", "127.0.0.1"}, "Unexpected primary endpoint")
    arguments["host"] = "127.0.0.1"
    arguments["application_name"] = "lingaasys360-readonly-protected-backup"
    guard.check(
        bool(settings.secret_encryption_key), "Matching encryption configuration is missing"
    )
    return settings, arguments


def source_identity(conn):
    row = conn.execute(
        "SELECT current_database(),current_user,current_setting('port'),"
        "current_setting('server_version_num'),current_setting('transaction_read_only'),"
        "(SELECT version_num FROM alembic_version),current_setting('cluster_name')"
    ).fetchone()
    guard.check(row[:3] == ("lingaasys360", "lingaasys360", "5432"), "Primary identity changed")
    guard.check(
        180000 <= int(row[3]) < 190000 and row[4] == "on" and row[5] in BACKUP_REVISIONS,
        "Primary revision or read-only identity changed",
    )
    guard.check(row[6] == "18/main", "Primary cluster identity changed")
    return row[5]


def reject_writers(conn):
    conn.execute("SELECT pg_stat_clear_snapshot()")
    counts = conn.execute("""SELECT count(*) FILTER(WHERE backend_xid IS NOT NULL),
        count(*) FILTER(WHERE state LIKE 'idle in transaction%'),
        count(*) FILTER(WHERE backend_type='client backend')
        FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid()""").fetchone()
    locks = conn.execute("""SELECT count(*) FROM pg_locks WHERE pid<>pg_backend_pid()
        AND database=(SELECT oid FROM pg_database WHERE datname=current_database()) AND granted
        AND mode IN ('RowExclusiveLock','ShareRowExclusiveLock','ExclusiveLock','AccessExclusiveLock')""").fetchone()[
        0
    ]
    guard.check(
        counts == (0, 0, 0) and locks == 0,
        "Other database clients or DDL require separate maintenance approval; nothing stopped",
    )


def pgpass(path, host, port, database, user, password):
    def escape(value):
        return str(value).replace("\\", "\\\\").replace(":", "\\:")

    with path.open("x", encoding="utf-8") as stream:
        stream.write(
            ":".join(escape(v) for v in (host, port, database, user, password or "")) + "\n"
        )
    path.chmod(0o600)


def backup():
    settings, arguments = source_settings()
    import psycopg

    # Existing runtime overrides must not silently differ from the saved dotenv key.
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            if str((process / "cwd").resolve(strict=True)) != str(API):
                continue
            cmd = (process / "cmdline").read_bytes()
            if b"app.main:app" not in cmd and (process / "comm").read_text().strip() != "python":
                continue
            for item in (process / "environ").read_bytes().split(b"\0"):
                name, separator, value = item.partition(b"=")
                if separator and name == b"LINGAASYS_SECRET_ENCRYPTION_KEY":
                    guard.check(
                        value.decode() == settings.secret_encryption_key,
                        "Running application encryption override differs; operator review required",
                    )
        except (PermissionError, FileNotFoundError, ProcessLookupError):
            continue
    os.umask(0o077)
    with psycopg.connect(**arguments) as conn:
        conn.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        source_revision = source_identity(conn)
        reject_writers(conn)
        guard.check(
            shutil.disk_usage(ROOT).free
            > conn.execute("SELECT pg_database_size(current_database())*5").fetchone()[0]
            + 200_000_000,
            "Insufficient backup/restore disk space",
        )
        for path in (ROOT / ".local-backups", BASE):
            guard.check(not path.is_symlink(), "Symlinked backup destination")
            path.mkdir(mode=0o700, exist_ok=True)
            guard.check(path.stat().st_uid == os.getuid(), "Backup destination owner mismatch")
            path.chmod(0o700)
        tag = (
            datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y%m%dT%H%M%S")
            + "-"
            + uuid.uuid4().hex[:8]
        )
        directory = BASE / tag
        directory.mkdir(mode=0o700)
        check_ignore = subprocess.run(
            ["git", "check-ignore", str(directory)], cwd=ROOT, capture_output=True, check=False
        )
        guard.check(check_ignore.returncode == 0, "Backup directory is not ignored")
        configuration = directory / "configuration"
        configuration.mkdir(mode=0o700)
        original = (API / ".env").read_bytes()
        with (configuration / "backend.env").open("xb") as stream:
            stream.write(original)
        (configuration / "backend.env").chmod(0o600)
        source = fingerprint(conn)
        guard.check(source["revision"] == [source_revision], "Unexpected source revision")
        roles = [
            dict(
                zip(
                    (
                        "name",
                        "superuser",
                        "createdb",
                        "createrole",
                        "replication",
                        "bypassrls",
                        "login",
                        "inherit",
                    ),
                    row,
                    strict=True,
                )
            )
            for row in conn.execute("""SELECT DISTINCT r.rolname,r.rolsuper,r.rolcreatedb,
                    r.rolcreaterole,r.rolreplication,r.rolbypassrls,r.rolcanlogin,r.rolinherit
                    FROM pg_roles r JOIN pg_shdepend d ON d.refclassid='pg_authid'::regclass AND d.refobjid=r.oid
                    WHERE d.dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
                    OR (d.classid='pg_database'::regclass AND d.objid=(SELECT oid FROM pg_database WHERE datname=current_database()))
                    ORDER BY r.rolname""")
        ]
        protected_json(directory / "source-state.json", source)
        protected_json(configuration / "role-recovery.json", roles)
        database_metadata = conn.execute(
            "SELECT pg_get_userbyid(datdba),pg_encoding_to_char(encoding),datcollate,datctype,"
            "datlocprovider,datlocale,COALESCE(datacl::text,'') "
            "FROM pg_database WHERE datname=current_database()"
        ).fetchone()
        protected_json(
            configuration / "database-recovery.json",
            dict(
                zip(
                    (
                        "owner",
                        "encoding",
                        "collation",
                        "ctype",
                        "locale_provider",
                        "locale",
                        "database_acl",
                    ),
                    database_metadata,
                    strict=True,
                )
            ),
        )
        inventory = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        ).stdout.split(b"\0")
        hashes = {}
        for item in inventory:
            if not item:
                continue
            path = ROOT / os.fsdecode(item)
            if path.is_symlink():
                content = os.readlink(path).encode()
            elif path.is_file():
                content = path.read_bytes()
            else:
                continue
            hashes[str(path.relative_to(ROOT))] = hashlib.sha256(content).hexdigest()
        protected_json(directory / "working-tree-sha256.json", hashes)
        snapshot = conn.execute("SELECT pg_export_snapshot()").fetchone()[0]
        passfile = configuration / "source-access.pgpass"
        pgpass(
            passfile, "127.0.0.1", 5432, "lingaasys360", arguments["user"], arguments["password"]
        )
        env = os.environ.copy()
        env.update(
            PGPASSFILE=str(passfile),
            PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=30000 -c lock_timeout=3000",
        )
        partial = directory / "database.dump.partial"
        started = time.monotonic()
        try:
            process = subprocess.run(
                [
                    str(guard.BIN / "pg_dump"),
                    "--format=custom",
                    "--no-password",
                    "--host=127.0.0.1",
                    "--port=5432",
                    "--username=lingaasys360",
                    "--dbname=lingaasys360",
                    f"--snapshot={snapshot}",
                    f"--file={partial}",
                ],
                capture_output=True,
                env=env,
                check=False,
                timeout=90,
            )
            guard.check(process.returncode == 0, "Protected pg_dump failed; output withheld")
        finally:
            passfile.unlink(missing_ok=True)
        duration = time.monotonic() - started
        reject_writers(conn)
        guard.check(
            (API / ".env").read_bytes() == original,
            "Application configuration changed during backup",
        )
        conn.rollback()
    with psycopg.connect(**arguments) as conn:
        guard.check(
            source_identity(conn) == source_revision,
            "Primary revision changed during backup",
        )
        conn.rollback()
    archive = directory / "database.dump"
    partial.rename(archive)
    archive.chmod(0o600)
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    summary = {
        "database": "lingaasys360",
        "source_revision": source_revision,
        "postgresql_major": 18,
        "archive": "database.dump",
        "sha256": checksum,
        "archive_bytes": archive.stat().st_size,
        "backup_seconds": round(duration, 3),
        "snapshot_shared_with_verification": True,
        "ownership_and_acl_retained": True,
        "configuration_saved_separately": True,
        "primary_writes_performed": False,
        "services_changed": False,
        "verified_restore": False,
    }
    protected_json(directory / "backup.json", summary)
    (directory / "RECOVERY.md").write_text(
        "# Protected local database recovery\n\n"
        "This archive retains object owners and ACLs. It does not contain cluster role passwords.\n"
        "Keep this entire private directory: configuration/backend.env contains the matching\n"
        "application encryption configuration and database credentials. Never display, commit,\n"
        "or upload that file. Restore its encryption key unchanged; a new key will not recover\n"
        "stored encrypted values. Role attributes needed for recovery are in role-recovery.json.\n\n"
        "Obtain separate approval before any primary restore or account/role change. Stop writers\n"
        "only under maintenance approval. Validate the archive SHA-256 against backup.json.\n"
        "Use PostgreSQL 18 pg_restore --single-transaction --exit-on-error without --create,\n"
        "targeting a separately verified empty recovery database. Recreate the required local\n"
        "owner roles through an approved operator process, using protected credentials.\n"
        "Restore original ownership/ACLs and compare source-state.json before opening access.\n"
        "Restore the matching protected application configuration; confirm revision and schema,\n"
        "then start API and frontend under an approved recovery window. Old sessions may have\n"
        "expired and must sign in again. Never downgrade authentication code for recovery.\n\n"
        "Do not delete this backup when deleting a temporary PostgreSQL instance or test venv.\n"
    )
    (directory / "RECOVERY.md").chmod(0o600)
    print(f"Protected backup: {directory}")
    print(json.dumps(summary))


def target_connection(conf):
    """Bootstrap connection restricted to the marker-verified disposable database."""
    import psycopg

    guard.load_manifest(Path(conf["root"]) / "manifest.json")
    conn = psycopg.connect(
        host=conf["socket"],
        port=guard.PORT,
        dbname=guard.DB,
        user=guard.ADMIN,
        password=conf["admin_password"],
        autocommit=True,
        options="-c statement_timeout=30000 -c lock_timeout=5000",
    )
    try:
        guard.check(
            conn.info.host == conf["socket"] and conn.info.port == guard.PORT,
            "Disposable restore connection escaped private socket",
        )
        row = conn.execute("""SELECT current_database(),current_user,current_setting('port'),
            current_setting('cluster_name'),current_setting('data_directory'),current_setting('listen_addresses'),
            (SELECT system_identifier::text FROM pg_control_system()),
            EXISTS(SELECT 1 FROM pg_database WHERE datname='lingaasys360')""").fetchone()
        guard.check(
            row
            == (
                guard.DB,
                guard.ADMIN,
                str(guard.PORT),
                conf["marker"],
                conf["data"],
                "",
                conf["system_identifier"],
                False,
            ),
            "Disposable restore target identity mismatch",
        )
        marker = conn.execute(
            "SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()"
        ).fetchone()[0]
        guard.check(marker == conf["marker"], "Disposable database run marker mismatch")
    except BaseException:
        conn.close()
        raise
    return conn


def restore(directory, manifest):
    guard.clean_environment()
    directory = Path(directory).absolute()
    guard.check(
        directory.parent == BASE
        and directory.resolve() == directory
        and not directory.is_symlink(),
        "Unexpected protected backup directory",
    )
    guard.check(
        directory.stat().st_uid == os.getuid() and directory.stat().st_mode & 0o077 == 0,
        "Backup permissions unsafe",
    )
    backup_info = json.loads((directory / "backup.json").read_text())
    archive = directory / "database.dump"
    guard.check(
        hashlib.sha256(archive.read_bytes()).hexdigest() == backup_info["sha256"],
        "Archive checksum mismatch",
    )
    source = json.loads((directory / "source-state.json").read_text())
    guard.check(
        backup_info["source_revision"] in RESTORABLE_REVISIONS
        and source["revision"] == [backup_info["source_revision"]],
        "Backup revision mismatch",
    )
    conf = guard.load_manifest(manifest)
    from psycopg import sql

    with target_connection(conf) as conn:
        guard.check(
            conn.execute("SELECT count(*) FROM pg_tables WHERE schemaname='public'").fetchone()[0]
            == 0,
            "Restore target is not empty; refusing overwrite",
        )
        for role in json.loads((directory / "configuration/role-recovery.json").read_text()):
            exists = conn.execute(
                "SELECT 1 FROM pg_roles WHERE rolname=%s", (role["name"],)
            ).fetchone()
            if not exists:
                conn.execute(
                    sql.SQL(
                        "CREATE ROLE {} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                    ).format(sql.Identifier(role["name"]))
                )
    passfile = Path(conf["root"]) / "restore-access.pgpass"
    pgpass(passfile, conf["socket"], guard.PORT, guard.DB, guard.ADMIN, conf["admin_password"])
    env = os.environ.copy()
    env.update(
        PGPASSFILE=str(passfile), PGOPTIONS="-c statement_timeout=30000 -c lock_timeout=5000"
    )
    started = time.monotonic()
    try:
        process = subprocess.run(
            [
                str(guard.BIN / "pg_restore"),
                "--single-transaction",
                "--exit-on-error",
                "--no-password",
                f"--host={conf['socket']}",
                f"--port={guard.PORT}",
                f"--username={guard.ADMIN}",
                f"--dbname={guard.DB}",
                str(archive),
            ],
            capture_output=True,
            env=env,
            check=False,
            timeout=90,
        )
        guard.check(
            process.returncode == 0, "Isolated restore failed; SQL output withheld for privacy"
        )
    finally:
        passfile.unlink(missing_ok=True)
    restore_seconds = time.monotonic() - started
    with target_connection(conf) as conn:
        conn.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        restored = fingerprint(conn)
        conn.rollback()
        comparison = {key: restored[key] == value for key, value in source.items()}
        guard.check(
            all(comparison.values()),
            "Restored schema, ownership, privileges or aggregate data differ",
        )
        # Grant only disposable read access after faithful owner/ACL comparison.
        conn.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(guard.ROLE))
        )
        conn.execute(
            sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(
                sql.Identifier(guard.ROLE)
            )
        )
    readonly_counts = {}
    strengths = []
    if restored["revision"] == [REVISION]:
        # Current application models get isolated connection guards before import.
        # No credential or factor is exercised against the restored copy.
        sys.path.insert(0, str(API))
        from app.core.config import Settings

        matching = Settings(_env_file=directory / "configuration/backend.env")
        conf["encryption_key"] = matching.secret_encryption_key
        Path(manifest).write_text(json.dumps(conf))
        guard.configure_application(conf)
        from app.models.entities import AuthSession, Department, Device, Employee, User
        from sqlalchemy import create_engine, func, select

        engine = create_engine(os.environ["LINGAASYS_DATABASE_URL"], hide_parameters=True)
        with engine.connect() as conn:
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            for model in (User, Department, Employee, Device, AuthSession):
                readonly_counts[model.__tablename__] = conn.scalar(
                    select(func.count()).select_from(model)
                )
            strengths = conn.execute(
                select(AuthSession.authentication_strength, func.count()).group_by(
                    AuthSession.authentication_strength
                )
            ).all()
            conn.rollback()
        engine.dispose()
        guard.check(
            all(readonly_counts[key] == source["table_counts"][key] for key in readonly_counts),
            "Read-only application-model counts differ",
        )
    summary = {
        "restored_revision": restored["revision"],
        "schema_and_counts_match": comparison,
        "public_tables_verified": len(source["table_counts"]),
        "restore_seconds": round(restore_seconds, 3),
        "read_only_model_counts": readonly_counts,
        "current_model_validation": restored["revision"] == [REVISION],
        "session_strength_counts": dict(strengths),
        "original_object_owners_and_acl_preserved": True,
        "source_owner_roles_created_nologin_in_temporary_instance": True,
        "test_read_grants_added_after_acl_verification": True,
        "restore_errors": 0,
        "temporary_marker": conf["marker"],
        "temporary_system_identifier": conf["system_identifier"],
        "tcp_disabled": True,
        "primary_restore_performed": False,
    }
    protected_json(directory / "restore-report.json", summary)
    backup_info["verified_restore"] = True
    (directory / "backup.json").write_text(json.dumps(backup_info, indent=2))
    print("Isolated restore verification: PASS")
    print(json.dumps(summary))


def main():
    os.umask(0o077)
    if len(sys.argv) == 2 and sys.argv[1] == "backup":
        backup()
    elif len(sys.argv) == 4 and sys.argv[1] == "restore":
        restore(sys.argv[2], sys.argv[3])
    else:
        raise guard.IsolationError(
            "Expected backup or restore with protected directory and temporary manifest"
        )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 -- database exceptions can expose sensitive values.
        reason = str(exc) if isinstance(exc, guard.IsolationError) else "exception details withheld"
        print(f"Local backup/restore stopped: {type(exc).__name__}; {reason}.")
        raise SystemExit(1) from None
