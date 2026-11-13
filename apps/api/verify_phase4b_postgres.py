"""Create a disposable loopback-only PG cluster; never connect to port 5432.

Only synthetic test data is permitted. No dotenv or existing PostgreSQL roles,
services or databases are used. The private test cluster is always stopped.
"""

import os
import socket
import subprocess
import sys
import uuid
from pathlib import Path


def main(*, phase4d=False):
    if os.name != "nt":
        raise RuntimeError("This guarded runner targets the Windows-local fixture environment")
    # Eliminate libpq redirection before even the initial private-cluster probe.
    for name in tuple(os.environ):
        if name.startswith(("LINGAASYS_", "PG")) or name in {"DATABASE_URL", "MFA_PG_MANIFEST"}:
            del os.environ[name]
    root = Path(__file__).resolve().parents[2]
    bindir = Path(r"C:\Program Files\PostgreSQL\18\bin")
    run_id = uuid.uuid4().hex
    fixture = root / "dist" / (("phase4d-pg-" if phase4d else "phase4b-pg-") + run_id)
    data = fixture / "data"
    fixture.mkdir(parents=True, exist_ok=False)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    assert port not in {5432, 8000, 5173}
    owner = "phase4b_fixture"

    def run(command):
        with (fixture / "tools.log").open("ab") as log:
            # pg_ctl/postmaster can inherit pipe handles on Windows. A private
            # file avoids communicate() waiting on the long-lived child pipe.
            result = subprocess.run(
                command,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
                timeout=90,
            )
        if result.returncode:
            raise RuntimeError("Isolated PostgreSQL tool failed; inspect only the private test log")

    started = False
    try:
        # Trust is confined to this new, disposable loopback cluster. Existing
        # PostgreSQL authentication configuration is never read or altered.
        run(
            [
                str(bindir / "initdb.exe"),
                "-D",
                str(data),
                "-U",
                owner,
                "--auth=trust",
                "--no-locale",
                "-E",
                "UTF8",
            ]
        )
        started = True
        run(
            [
                str(bindir / "pg_ctl.exe"),
                "start",
                "-D",
                str(data),
                "-l",
                str(fixture / "server.log"),
                "-o",
                f"-h 127.0.0.1 -p {port}",
                "-w",
            ]
        )
        started = True
        import psycopg

        with psycopg.connect(
            host="127.0.0.1", port=port, dbname="postgres", user=owner, autocommit=True
        ) as conn:
            actual = conn.execute(
                "SELECT current_setting('data_directory'),current_user,inet_server_port()"
            ).fetchone()
            assert Path(actual[0]).resolve() == data.resolve() and actual[1:] == (owner, port)
            conn.execute("CREATE DATABASE phase4b_fixture")
        for name in tuple(os.environ):
            if name.startswith(("LINGAASYS_", "PG")) or name in {"DATABASE_URL", "MFA_PG_MANIFEST"}:
                del os.environ[name]
        import base64

        os.environ.update(
            LINGAASYS_ENVIRONMENT="test",
            LINGAASYS_DATABASE_URL=f"postgresql+psycopg://{owner}@127.0.0.1:{port}/phase4b_fixture",
            LINGAASYS_SECRET_ENCRYPTION_KEY=base64.urlsafe_b64encode(os.urandom(32)).decode(),
            LINGAASYS_MONITORING_FOUNDATION_ENABLED="true",
            LINGAASYS_MONITORING_IMPORT_ENABLED="true",
            PHASE4B_PG_RUN=run_id,
            PHASE4B_PG_DATA=str(data),
            PHASE4B_PG_PORT=str(port),
        )
        if phase4d:
            os.environ["PHASE4D_RUN"] = run_id
        else:
            os.environ.pop("PHASE4D_RUN", None)
        sys.path.insert(0, str(root / "apps/api"))
        from app.core.config import Settings, get_settings

        Settings.model_config["env_file"] = None
        get_settings.cache_clear()
        from sqlalchemy import event
        from sqlalchemy.engine import Engine

        @event.listens_for(Engine, "do_connect")
        def target_guard(dialect, connection_record, args, params):
            if dialect.name != "postgresql" or (
                params.get("host"),
                int(params.get("port", 0)),
                params.get("dbname"),
                params.get("user"),
            ) != ("127.0.0.1", port, "phase4b_fixture", owner):
                raise RuntimeError("Test connection target refused")

        @event.listens_for(Engine, "checkout")
        def identity_guard(conn, record, proxy):
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT current_database(),current_user,inet_server_port(),current_setting('data_directory')"
                )
                db, user, actual_port, actual_data = cursor.fetchone()
                assert (db, user, actual_port) == ("phase4b_fixture", owner, port) and Path(
                    actual_data
                ).resolve() == data.resolve()
            conn.rollback()

        import pytest

        print(
            "Isolated PostgreSQL fixture initialized; target guarded; live database not used",
            flush=True,
        )
        return pytest.main(
            [
                str(root / "apps/api/tests_windows_postgres/test_phase4b_isolated.py"),
                "-q",
                "--tb=line",
                "-p",
                "no:cacheprovider",
                "-o",
                "addopts=",
            ]
        )
    finally:
        if started:
            run([str(bindir / "pg_ctl.exe"), "stop", "-D", str(data), "-m", "fast", "-w"])
            print(
                "Isolated PostgreSQL fixture stopped; artifacts retained only under ignored dist/",
                flush=True,
            )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        raise SystemExit(
            f"Isolated PostgreSQL verification failed ({type(error).__name__}); sensitive details withheld; no live database was used"
        ) from None
