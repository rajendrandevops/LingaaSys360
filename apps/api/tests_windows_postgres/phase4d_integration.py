"""Synthetic full-stack verification; never imports dotenv or connects to live PG.

Called only after verify_phase4d_postgres installs its loopback target/identity
guards and migrates its private cluster. Logs contain names/statuses, not secrets.
"""

import base64
import contextvars
import hashlib
import io
import json
import os
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PIL import Image
from sqlalchemy import select

from app.core.config import get_settings
from app.domains.monitoring.models import PrivateScreenshot
from app.models.entities import Device, DeviceAssignment

ROOT = Path(__file__).resolve().parents[3]
READ_CONTEXT = contextvars.ContextVar("phase4d_http_read", default=None)
GET_WRITES = []


def install_read_probe(app, engine):
    from sqlalchemy import event

    @app.middleware("http")
    async def request_context(request, call_next):
        token = READ_CONTEXT.set(request.method)
        try:
            return await call_next(request)
        finally:
            READ_CONTEXT.reset(token)

    def capture(conn, cursor, statement, parameters, context, executemany):
        verb = statement.lstrip().split(None, 1)[0].upper()
        if READ_CONTEXT.get() == "GET" and verb in {
            "INSERT",
            "UPDATE",
            "DELETE",
            "CREATE",
            "ALTER",
            "DROP",
        }:
            GET_WRITES.append(verb)

    event.listen(engine, "before_cursor_execute", capture)
    return lambda: event.remove(engine, "before_cursor_execute", capture)


def fixture_location():
    assert os.environ.get("PHASE4D_RUN") == os.environ.get("PHASE4B_PG_RUN")
    assert get_settings().environment == "test" and get_settings().model_config["env_file"] is None
    data = Path(os.environ["PHASE4B_PG_DATA"]).resolve()
    assert data.parent.parent == (ROOT / "dist").resolve()
    assert data.parent.name == "phase4d-pg-" + os.environ["PHASE4D_RUN"]
    port = int(os.environ["PHASE4B_PG_PORT"])
    assert port not in {5432, 8000, 5173} and 1024 < port < 65536
    return data, port


def image_payload(device):
    output = io.BytesIO()
    Image.new("RGB", (8, 8), "#086a5f").save(output, format="PNG")
    return {
        "event_id": str(uuid.uuid4()),
        "device_id": str(device),
        "captured_at": (datetime.now(UTC) - timedelta(seconds=20)).isoformat(),
        "image_base64": base64.b64encode(output.getvalue()).decode(),
        "authorization_reason": "Authorized geometric fixture only",
    }


def assert_response(response, status=200):
    # Never include bodies: authentication responses can contain fixture secrets.
    assert response.status_code == status, (
        f"Fixture HTTP status {response.status_code}; expected {status}"
    )
    return response.json()["data"] if status != 204 else None


def verify_backup_restore(http_fixture, engine):
    import importlib.util

    import psycopg
    from psycopg import sql

    from app.domains.monitoring.foundation import decrypt_image

    # Load the pure contract without importing the application/migrations through
    # it or changing sys.path. Native execution remains in this guarded caller.
    spec = importlib.util.spec_from_file_location(
        "phase4d_recovery_contract", ROOT / "scripts/recovery_revision_contract.py"
    )
    contract = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(contract)

    client, sessions, root = http_fixture
    data, port = fixture_location()
    run_id = os.environ.get("PHASE4D_RUN")
    if (
        not run_id
        or run_id != os.environ.get("PHASE4B_PG_RUN")
        or get_settings().environment != "test"
        or get_settings().model_config["env_file"] is not None
        or data.parent.parent != (ROOT / "dist").resolve()
        or data.parent.name != "phase4d-pg-" + run_id
        or port in {5432, 8000, 5173}
        or not 1024 < port < 65536
    ):
        raise contract.RecoveryContractError("Synthetic recovery fixture isolation is unverified")
    result_path = data.parent / "backup-results.json"
    # A failed rerun must not leave an earlier success artifact looking current.
    result_path.write_text(
        json.dumps(
            {
                "verification_scope": contract.SCOPE,
                "status": "incomplete",
                "production_recovery_qualified": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    graph = contract.parse_migration_graph(
        tuple(
            path.read_text(encoding="utf-8-sig")
            for path in sorted((ROOT / "apps/api/migrations/versions").glob("*.py"))
        )
    )
    owner = "phase4b_fixture"
    restore_db = "phase4d_restore_" + uuid.uuid4().hex[:12]
    with sessions() as db:
        device = db.scalar(select(Device.id))
    image = assert_response(
        client.post("/api/v1/monitoring/screenshots", headers=root, json=image_payload(device)), 201
    )
    with sessions() as db:
        row = db.get(PrivateScreenshot, uuid.UUID(image["id"]))
        cipher_hash = hashlib.sha256(row.content_ciphertext).hexdigest()
        clear_hash = hashlib.sha256(decrypt_image(row.content_ciphertext)).hexdigest()

    def connect(database):
        if database not in {"phase4b_fixture", restore_db}:
            raise contract.RecoveryContractError("Synthetic recovery database is unsupported")
        conn = psycopg.connect(
            host="127.0.0.1", port=port, dbname=database, user=owner, autocommit=True
        )
        identity = conn.execute(
            "SELECT current_database(),current_user,inet_server_port(),current_setting('data_directory')"
        ).fetchone()
        if identity[:3] != (database, owner, port) or Path(identity[3]).resolve() != data:
            conn.close()
            raise contract.RecoveryContractError("Synthetic recovery connection identity differs")
        return conn

    def observed_revisions(conn):
        return tuple(
            row[0]
            for row in conn.execute(
                "SELECT version_num FROM public.alembic_version ORDER BY version_num"
            ).fetchall()
        )

    def fingerprint(conn):
        result = {}
        tables = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
        ).fetchall()
        for (table,) in tables:
            rows = sorted(
                row[0]
                for row in conn.execute(
                    sql.SQL("SELECT to_jsonb(t)::text FROM public.{} t").format(
                        sql.Identifier(table)
                    )
                )
            )
            result[table] = (len(rows), hashlib.sha256("\n".join(rows).encode()).hexdigest())
        for key, query in {
            "constraints": "SELECT c.relname,k.conname,pg_get_constraintdef(k.oid) FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' ORDER BY 1,2",
            "columns": "SELECT table_name,column_name,data_type,is_nullable,column_default FROM information_schema.columns WHERE table_schema='public' ORDER BY table_name,ordinal_position",
            "ownership": "SELECT c.relname,pg_get_userbyid(c.relowner),COALESCE(c.relacl::text,'') FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' ORDER BY 1",
            "constraint_flags": "SELECT c.relname,k.conname,k.contype,k.convalidated,k.condeferrable,k.condeferred FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' ORDER BY 1,2",
            "indexes": "SELECT c.relname,i.relname,k.indisvalid,k.indisready,pg_get_indexdef(i.oid) FROM pg_index k JOIN pg_class c ON c.oid=k.indrelid JOIN pg_class i ON i.oid=k.indexrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' ORDER BY 1,2",
            **dict(contract.RECOVERY_CATALOG_QUERIES),
        }.items():
            result[key] = conn.execute(query).fetchall()
        return result

    with connect("phase4b_fixture") as conn:
        original = fingerprint(conn)
        source_revisions = observed_revisions(conn)
        contract.validate_observed_revision(graph, source_revisions)
        conn.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(
                sql.Identifier(restore_db), sql.Identifier(owner)
            )
        )
    archive = data.parent / "phase4d-synthetic.dump"
    bindir = Path(r"C:\Program Files\PostgreSQL\18\bin")
    tool_results = []
    for executable, args in [
        ("pg_dump.exe", ["--format=custom", "--file", str(archive), "--dbname", "phase4b_fixture"]),
        ("pg_restore.exe", ["--exit-on-error", "--dbname", restore_db, str(archive)]),
    ]:
        command = [
            str(bindir / executable),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--username",
            owner,
            "--no-password",
            *args,
        ]
        with (data.parent / "backup-tools.log").open("ab") as log:
            response = subprocess.run(
                command,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=90,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        tool_results.append(response.returncode)
        if response.returncode != 0:
            raise contract.RecoveryContractError("Private native backup/restore tool failed")
    with connect(restore_db) as conn:
        restored_revisions = observed_revisions(conn)
        contract.validate_observed_revision(graph, restored_revisions)
        restored = fingerprint(conn)
        # PostgreSQL 18 reparses IN/ANY array casts during pg_restore. Verify
        # those CHECK expressions through the server's own parser, rather than
        # stripping casts/parentheses or ignoring constraint differences.
        if original["constraints"] != restored["constraints"]:
            expected_constraints = {(r[0], r[1]): r[2] for r in original["constraints"]}
            actual_constraints = {(r[0], r[1]): r[2] for r in restored["constraints"]}
            if expected_constraints.keys() != actual_constraints.keys():
                raise contract.RecoveryContractError("Restored constraint identities differ")
            reparsed = []

            def canonical_check(table, definition):
                if not definition.startswith("CHECK ("):
                    raise contract.RecoveryContractError("Restored non-CHECK constraint differs")
                probe = "phase4d_check_" + uuid.uuid4().hex[:12]
                conn.execute(
                    sql.SQL("CREATE TEMP TABLE {} (LIKE public.{})").format(
                        sql.Identifier(probe), sql.Identifier(table)
                    )
                )
                try:
                    conn.execute(
                        sql.SQL("ALTER TABLE {} ADD CONSTRAINT check_probe ").format(
                            sql.Identifier(probe)
                        )
                        + sql.SQL(definition)
                    )
                    return conn.execute(
                        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid=%s::regclass AND conname='check_probe'",
                        (probe,),
                    ).fetchone()[0]
                finally:
                    conn.execute(sql.SQL("DROP TABLE {} ").format(sql.Identifier(probe)))

            for key, definition in expected_constraints.items():
                actual = actual_constraints[key]
                if definition != actual:
                    if canonical_check(key[0], definition) != canonical_check(key[0], actual):
                        raise contract.RecoveryContractError(
                            "CHECK semantics changed during restore"
                        )
                    reparsed.append(key[1])
            # Preserve the raw drift evidence; normalize only proven equivalent
            # CHECK text for the subsequent full fingerprint equality assertion.
            (data.parent / "check-reparse-results.json").write_text(
                json.dumps(
                    {
                        "equivalent_check_names": reparsed,
                        "comparison": "server-parser round trip on temporary table clones",
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            restored["constraints"] = original["constraints"]
        differences = [
            key
            for key in sorted(original.keys() | restored.keys())
            if original.get(key) != restored.get(key)
        ]
        if "constraints" in differences:
            left, right = set(original["constraints"]), set(restored["constraints"])
            (data.parent / "constraint-differences.json").write_text(
                json.dumps(
                    {"source_only": sorted(left - right), "restore_only": sorted(right - left)},
                    indent=2,
                ),
                encoding="utf-8",
            )
        (data.parent / "restore-comparison.json").write_text(
            json.dumps(
                {
                    "different_categories": differences,
                    "source_counts": {
                        key: value[0] if isinstance(value, tuple) else len(value)
                        for key, value in original.items()
                    },
                    "restored_counts": {
                        key: value[0] if isinstance(value, tuple) else len(value)
                        for key, value in restored.items()
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        if differences:
            raise contract.RecoveryContractError("Restored fixture fingerprint differs")
        encrypted = bytes(
            conn.execute(
                "SELECT content_ciphertext FROM monitoring_private_screenshots WHERE id=%s",
                (image["id"],),
            ).fetchone()[0]
        )
        encrypted_matches = hashlib.sha256(encrypted).hexdigest() == cipher_hash
        decrypted_matches = hashlib.sha256(decrypt_image(encrypted)).hexdigest() == clear_hash
        if not encrypted_matches or not decrypted_matches:
            raise contract.RecoveryContractError("Restored encrypted media differs")
        constraint_rejected = False
        try:
            with conn.transaction():
                conn.execute(
                    "UPDATE monitoring_observations SET kind='unsupported' WHERE id=(SELECT id FROM monitoring_observations LIMIT 1)"
                )
        except psycopg.errors.CheckViolation:
            constraint_rejected = True
        else:
            raise AssertionError(
                "Restored CHECK constraints did not reject invalid monitoring data"
            )
    with connect("phase4b_fixture") as conn:
        source_unchanged = fingerprint(conn) == original
        source_after_revisions = observed_revisions(conn)
    validated = contract.validate_recovery_evidence(
        graph,
        {
            "scope": contract.SCOPE,
            "source_revisions": source_revisions,
            "restored_revisions": restored_revisions,
            "source_after_revisions": source_after_revisions,
            "dump_exit_code": tool_results[0],
            "restore_exit_code": tool_results[1],
            "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            "archive_size": archive.stat().st_size,
            "fixture_identity_verified": True,
            "fingerprints_match": not differences,
            "encrypted_media_matches": encrypted_matches,
            "decrypted_media_matches": decrypted_matches,
            "restored_constraint_rejected": constraint_rejected,
            "source_unchanged": source_unchanged,
        },
    )
    result_path.write_text(
        json.dumps(
            {
                "native_round_trip": "passed",
                "status": "passed",
                **validated,
                "rows_schema_ownership_acl": "matched",
                "encrypted_media": "decrypts with same fixture key",
                "live_database": "never connected",
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def seed_browser(http_fixture):
    client, sessions, root = http_fixture
    department = assert_response(
        client.post("/api/v1/departments", headers=root, json={"name": "Phase 4D North"}), 201
    )
    south = assert_response(
        client.post("/api/v1/departments", headers=root, json={"name": "Phase 4D South"}), 201
    )
    employee = assert_response(
        client.post(
            "/api/v1/employees",
            headers=root,
            json={
                "employee_code": "PHASE4D-NORTH",
                "display_name": "Isolated Monitoring Fixture",
                "department_id": department["id"],
            },
        ),
        201,
    )
    token = assert_response(client.post("/api/v1/agent-enrollments", headers=root), 201)[
        "enrollment_token"
    ]
    device = assert_response(
        client.post(
            "/api/v1/agent-enrollments/consume",
            json={
                "enrollment_token": token,
                "device_uid": "phase4d-fixture-device",
                "hostname": "Phase4D-Private-PC",
                "agent_version": "fixture-only",
            },
        ),
        201,
    )["device_id"]
    assert_response(
        client.post(
            f"/api/v1/devices/{device}/assignment",
            headers=root,
            json={"employee_id": employee["id"]},
        ),
        201,
    )
    with sessions() as db:
        db.scalar(
            select(DeviceAssignment).where(DeviceAssignment.device_id == uuid.UUID(device))
        ).assigned_at = datetime.now(UTC) - timedelta(days=2)
        db.commit()
    start = datetime.now(UTC) - timedelta(hours=2)
    observations = [
        {
            "event_id": str(uuid.uuid4()),
            "device_id": device,
            "kind": "activity",
            "state": "ACTIVE",
            "occurred_at": (start + timedelta(minutes=i)).isoformat(),
            "ended_at": (start + timedelta(minutes=i, seconds=30)).isoformat(),
        }
        for i in range(25)
    ]
    observations += [
        {
            "event_id": str(uuid.uuid4()),
            "device_id": device,
            "kind": kind,
            "identity": identity,
            "occurred_at": start.isoformat(),
            "ended_at": (start + timedelta(seconds=seconds)).isoformat(),
        }
        for kind, identity, seconds in [
            ("application", "Fixture Application", 600),
            ("domain", "fixture.phase4d.invalid", 300),
        ]
    ]
    observations += [
        {
            "event_id": str(uuid.uuid4()),
            "device_id": device,
            "kind": "usb",
            "state": "attached",
            "occurred_at": start.isoformat(),
            "serial_number": "PRIVATE-SYNTHETIC-IDENTIFIER",
        }
    ]
    assert_response(
        client.post(
            "/api/v1/monitoring/observations",
            headers=root,
            json={
                "observations": observations,
                "reason": "Authorized isolated full-stack fixtures",
            },
        ),
        201,
    )
    image = assert_response(
        client.post("/api/v1/monitoring/screenshots", headers=root, json=image_payload(device)), 201
    )
    return {
        "department": department["id"],
        "south": south["id"],
        "employee": employee["id"],
        "device": device,
        "image": image["id"],
    }


def verify_browser(http_fixture, engine):
    from phase4d_browser import run_browser

    fixture_location()
    seed = seed_browser(http_fixture)
    # Serve the verified build on a private port; never depend on live Vite.
    import threading
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    import phase4d_browser

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    build = ROOT / "apps/web/dist/four-groups-build"
    assert (build / "index.html").is_file()
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(build)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    original_origins = get_settings().allowed_origins
    try:
        phase4d_browser.BASE = f"http://127.0.0.1:{server.server_port}"
        get_settings().allowed_origins = [*original_origins, phase4d_browser.BASE]
        return run_browser(http_fixture, engine, seed)
    finally:
        get_settings().allowed_origins = original_origins
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def verify_backend_matrix(http_fixture, engine):
    import sys

    from app.domains.monitoring.models import AttendanceEntry, Observation
    from app.models.entities import AuditLog, Department, Employee

    sys.path.insert(0, str(ROOT / "apps/api/tests"))
    from test_phase4b_monitoring import grant, scoped_user

    client, sessions, root = http_fixture
    data, _ = fixture_location()
    with sessions() as db:
        north = db.scalar(select(Department).where(Department.name == "Phase 4D North"))
        south = db.scalar(select(Department).where(Department.name == "Phase 4D South"))
        person = db.scalar(select(Employee).where(Employee.employee_code == "PHASE4D-NORTH"))
        attendance = db.scalar(
            select(AttendanceEntry).where(AttendanceEntry.employee_id == person.id)
        )
        device = db.scalar(select(Device).where(Device.device_uid == "phase4d-fixture-device"))
    north_headers = scoped_user(
        client, sessions, root, {"id": str(north.id)}, username="phase4d-north-reader"
    )
    south_headers = scoped_user(
        client, sessions, root, {"id": str(south.id)}, username="phase4d-south-reader"
    )
    for module, path in [
        ("attendance", "/attendance/records"),
        ("activity", "/monitoring/activity"),
        ("usage", "/monitoring/usage/directory"),
        ("productivity", "/productivity/analytics"),
    ]:
        permitted = grant(client, north_headers, module)
        denied = grant(client, south_headers, module)
        actual = assert_response(
            client.get("/api/v1" + path, headers=permitted, params={"employee_id": str(person.id)})
        )
        assert actual["total"] > 0
        empty = assert_response(
            client.get(
                "/api/v1" + path,
                headers=denied,
                params={"employee_id": str(person.id), "department_id": str(north.id)},
            )
        )
        assert empty["total"] == 0 and empty["items"] == []
        assert (
            client.get(
                "/api/v1" + path,
                headers={**denied, "X-Monitoring-Access": permitted["X-Monitoring-Access"]},
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/api/v1" + path, headers=permitted, params={"tenant_id": str(uuid.uuid4())}
            ).status_code
            == 403
        )
    assert (
        client.get(
            f"/api/v1/attendance/records/{attendance.id}/history",
            headers=grant(client, south_headers, "attendance"),
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/monitoring/access-grants",
            headers=north_headers,
            json={"module": "usb", "reason": "Denied ordinary USB access"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/live-view/sessions/" + str(uuid.uuid4()), headers=north_headers
        ).status_code
        == 403
    )
    image = assert_response(
        client.post("/api/v1/monitoring/screenshots", headers=root, json=image_payload(device.id)),
        201,
    )
    with sessions() as db:
        row = db.scalar(
            select(Observation).where(
                Observation.employee_id == person.id, Observation.kind == "application"
            )
        )
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        media = db.get(PrivateScreenshot, uuid.UUID(image["id"]))
        media.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    usage = assert_response(
        client.get(
            "/api/v1/monitoring/usage/directory",
            headers=grant(client, root, "usage"),
            params={"employee_id": str(person.id), "kind": "application"},
        )
    )
    assert usage["total"] == 0
    assert (
        client.post(
            "/api/v1/monitoring/access-grants",
            headers=root,
            json={
                "module": "screenshots",
                "action": "content",
                "object_id": image["id"],
                "reason": "Expired private media must be denied",
            },
        ).status_code
        == 404
    )
    purged = assert_response(
        client.post("/api/v1/monitoring/retention/run?limit=100", headers=root)
    )
    assert purged["observations_purged"] >= 1 and purged["media_purged"] >= 1
    with sessions() as db:
        media = db.get(PrivateScreenshot, uuid.UUID(image["id"]))
        assert media.deleted_at and media.content_ciphertext is None
        actions = set(db.scalars(select(AuditLog.action)))
    for action in {"monitoring.access_authorized", "monitoring.observation_expired"}:
        assert action in actions
    pending = assert_response(
        client.post(
            "/api/v1/live-view/sessions",
            headers=root,
            json={
                "request_id": str(uuid.uuid4()),
                "device_id": str(device.id),
                "purpose": "Consent transport remains unavailable",
            },
        ),
        201,
    )
    assert (
        client.post(
            f"/api/v1/live-view/sessions/{pending['id']}/consent",
            headers=root,
            json={"consent": "approve"},
        ).status_code
        == 409
    )
    assert (
        client.post(f"/api/v1/live-view/sessions/{pending['id']}/start", headers=root).status_code
        == 409
    )
    assert (
        client.delete(f"/api/v1/live-view/sessions/{pending['id']}", headers=root).status_code
        == 204
    )
    assert GET_WRITES == []
    (data.parent / "security-results.json").write_text(
        json.dumps(
            {
                "department_scope": "passed",
                "cross_session_grants": "denied",
                "tenant_spoofing": "denied; single organization per database",
                "usb_and_live_view": "ordinary users denied",
                "expired_observations_and_media": "hidden and purged",
                "audit_trails": "verified",
                "positive_consent_streaming": "explicitly refused",
                "get_write_statements": 0,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
