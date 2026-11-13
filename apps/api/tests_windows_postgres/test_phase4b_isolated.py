"""Only verify_phase4b_postgres.py may run these migration/integration checks."""

import os
import socket
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def fixture_engine():
    assert os.environ.get("PHASE4B_PG_RUN") and get_settings().model_config["env_file"] is None
    engine = create_engine(get_settings().database_url, hide_parameters=True)
    with engine.connect() as conn:
        assert conn.execute(
            text("SELECT current_database(),current_user,inet_server_port()")
        ).one() == ("phase4b_fixture", "phase4b_fixture", int(os.environ["PHASE4B_PG_PORT"]))
    yield engine
    engine.dispose()


def migration_config():
    from alembic.config import Config

    config = Config()
    config.set_main_option("script_location", str(ROOT / "apps/api/migrations"))
    return config


def test_00_migration_upgrade_downgrade_preserves_legacy_identity(fixture_engine):
    from alembic import command

    cfg = migration_config()
    command.upgrade(cfg, "9a4e2c7d1b60")
    marker = uuid.uuid4()
    with fixture_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO departments (id,name,code,description,manager_name,status,created_at,updated_at) VALUES (:id,'Private Migration Fixture','PMF','','','active',now(),now())"
            ),
            {"id": marker},
        )
    command.upgrade(cfg, "head")
    with fixture_engine.connect() as conn:
        assert (
            conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            == "e6b4a92f7c31"
        )
        assert (
            conn.execute(
                text("SELECT id FROM departments WHERE id=:id"), {"id": marker}
            ).scalar_one()
            == marker
        )
        assert "approved_at" in {
            row["name"] for row in inspect(conn).get_columns("monitoring_live_view_sessions")
        }
        assert inspect(conn).has_table("agent_uninstall_authorizations")
        assert {
            "employee_id",
            "department_id",
            "max_uses",
            "used_count",
        }.issubset(
            {row["name"] for row in inspect(conn).get_columns("agent_enrollments")}
        )
    command.downgrade(cfg, "9a4e2c7d1b60")
    with fixture_engine.connect() as conn:
        assert not inspect(conn).has_table("monitoring_observations")
        assert (
            conn.execute(
                text("SELECT id FROM departments WHERE id=:id"), {"id": marker}
            ).scalar_one()
            == marker
        )
    command.upgrade(cfg, "head")


@pytest.fixture(scope="module")
def http_fixture(fixture_engine):
    import httpx
    import uvicorn

    from app.core.database import get_db
    from app.main import create_app

    sessions = sessionmaker(bind=fixture_engine, expire_on_commit=False, autoflush=False)
    app = create_app()

    def cleanup_probe():
        return None

    if os.environ.get("PHASE4D_RUN"):
        from phase4d_integration import install_read_probe

        cleanup_probe = install_read_probe(app, fixture_engine)

    def private_db():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = private_db
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
    thread = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    client = httpx.Client(base_url=f"http://127.0.0.1:{listener.getsockname()[1]}", timeout=15)
    try:
        response = client.post(
            "/api/v1/bootstrap",
            json={
                "username": "fixture-root",
                "display_name": "Fixture Operator",
                "password": "Isolated!CorrectHorse42",
                "confirm_password": "Isolated!CorrectHorse42",
            },
        )
        assert response.status_code == 201
        from app.domains.admin.router import ensure_default_roles
        from app.domains.productivity.service import ensure_categories

        with sessions() as db:
            ensure_default_roles(db)
            ensure_categories(db)
        import sys

        sys.path.insert(0, str(ROOT / "apps/api/tests"))
        from auth_helpers import finish_fixture_mfa

        login = finish_fixture_mfa(
            client,
            client.post(
                "/api/v1/auth/login",
                json={"username": "fixture-root", "password": "Isolated!CorrectHorse42"},
            ),
        )
        headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
        yield client, sessions, headers
    finally:
        client.close()
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        cleanup_probe()


def test_01_pg_http_attendance_and_observation_persistence(http_fixture):
    client, sessions, root = http_fixture
    dept = client.post(
        "/api/v1/departments", headers=root, json={"name": "Private HTTP Department"}
    ).json()["data"]
    employee = client.post(
        "/api/v1/employees",
        headers=root,
        json={"employee_code": "PG-PRIVATE-01", "department_id": dept["id"]},
    ).json()["data"]
    token = client.post("/api/v1/agent-enrollments", headers=root).json()["data"][
        "enrollment_token"
    ]
    device = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": token,
            "device_uid": "private-pg-device",
            "hostname": "Private PG",
            "agent_version": "fixture",
        },
    ).json()["data"]
    assert (
        client.post(
            f"/api/v1/devices/{device['device_id']}/assignment",
            headers=root,
            json={"employee_id": employee["id"]},
        ).status_code
        == 201
    )
    from app.models.entities import DeviceAssignment

    with sessions() as db:
        db.scalar(select(DeviceAssignment)).assigned_at = datetime.now(UTC) - timedelta(days=1)
        db.commit()
    day = (datetime.now(UTC) - timedelta(days=1)).date()
    body = {
        "employee_id": employee["id"],
        "work_date": day.isoformat(),
        "time_zone": "UTC",
        "status": "absent",
        "correction_reason": "Explicit private fixture entry",
    }
    created = client.post("/api/v1/attendance/records", headers=root, json=body)
    assert created.status_code == 201, created.json().get("error", {})
    identity = created.json()["data"]["id"]
    assert (
        client.patch(
            f"/api/v1/attendance/records/{identity}",
            headers=root,
            json={**body, "status": "leave", "expected_revision": 1},
        ).status_code
        == 200
    )
    begin = datetime.now(UTC) - timedelta(minutes=1)
    obs = {
        "event_id": str(uuid.uuid4()),
        "device_id": device["device_id"],
        "kind": "application",
        "identity": "Private app",
        "occurred_at": begin.isoformat(),
        "ended_at": (begin + timedelta(seconds=30)).isoformat(),
    }
    imported = client.post(
        "/api/v1/monitoring/observations",
        headers=root,
        json={"observations": [obs], "reason": "Approved private observation"},
    )
    assert imported.status_code == 201
    from app.domains.monitoring.models import AttendanceEntry, AttendanceRevision, Observation

    with sessions() as db:
        assert db.get(AttendanceEntry, uuid.UUID(identity)).status == "leave"
        assert len(list(db.scalars(select(AttendanceRevision)))) == 2
        row = db.scalar(select(Observation))
        assert str(row.department_id) == dept["id"] and row.duration_seconds == 30
    access = client.post(
        "/api/v1/monitoring/access-grants",
        headers=root,
        json={"module": "usage", "reason": "Private scoped read"},
    ).json()["data"]["id"]
    result = client.get(
        "/api/v1/monitoring/usage/directory", headers={**root, "X-Monitoring-Access": access}
    )
    assert result.status_code == 200 and result.json()["data"]["total"] == 1


def test_02_pg_constraints_reject_invalid_observations(fixture_engine):
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError) as error:
        with fixture_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO monitoring_observations SELECT :eventid,'bad-kind',device_id,assignment_id,employee_id,department_id,occurred_at,ended_at,received_at,expires_at,duration_seconds,state,identity,category_id,classification,rule_source,classification_version,serial_present,source,:newid FROM monitoring_observations LIMIT 1"
                ),
                {"newid": uuid.uuid4(), "eventid": uuid.uuid4()},
            )
    assert error.value.orig.sqlstate == "23514"


def test_03_pg_concurrent_corrections_are_serialized(http_fixture):
    from concurrent.futures import ThreadPoolExecutor

    from app.domains.monitoring.models import AttendanceEntry, AttendanceRevision

    client, sessions, root = http_fixture
    with sessions() as db:
        row = db.scalar(select(AttendanceEntry))
        identity = row.id
        body = {
            "employee_id": str(row.employee_id),
            "work_date": row.work_date.isoformat(),
            "time_zone": row.time_zone,
            "status": "absent",
            "expected_revision": row.revision,
            "correction_reason": "Concurrent private correction",
        }

    def correct():
        return client.patch(
            f"/api/v1/attendance/records/{identity}", headers=root, json=body
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: correct(), range(2)))
    assert sorted(statuses) == [200, 409]
    with sessions() as db:
        assert db.get(AttendanceEntry, identity).revision == 3
        assert len(list(db.scalars(select(AttendanceRevision)))) == 3


def test_04_pg_private_media_live_controls_and_get_integrity(http_fixture):
    import base64
    import io

    from PIL import Image
    from sqlalchemy import func

    from app.domains.monitoring.models import PrivateScreenshot
    from app.models.entities import AuditLog, Device

    client, sessions, root = http_fixture
    with sessions() as db:
        device = db.scalar(select(Device.id))
    target = io.BytesIO()
    Image.new("RGB", (6, 6)).save(target, format="PNG")
    response = client.post(
        "/api/v1/monitoring/screenshots",
        headers=root,
        json={
            "event_id": str(uuid.uuid4()),
            "device_id": str(device),
            "captured_at": (datetime.now(UTC) - timedelta(seconds=30)).isoformat(),
            "image_base64": base64.b64encode(target.getvalue()).decode(),
            "authorization_reason": "Private synthetic PG fixture",
        },
    )
    assert response.status_code == 201, response.json().get("error", {})
    identity = response.json()["data"]["id"]
    access = client.post(
        "/api/v1/monitoring/access-grants",
        headers=root,
        json={
            "module": "screenshots",
            "action": "content",
            "object_id": identity,
            "reason": "Private audited read",
        },
    ).json()["data"]["id"]
    with sessions() as db:
        assert not db.get(PrivateScreenshot, uuid.UUID(identity)).content_ciphertext.startswith(
            b"\x89PNG"
        )
        before = db.scalar(select(func.count()).select_from(AuditLog))
    assert (
        client.get(
            f"/api/v1/monitoring/screenshots/{identity}/content",
            headers={**root, "X-Monitoring-Access": access},
        ).status_code
        == 200
    )
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog)) == before
    request = client.post(
        "/api/v1/live-view/sessions",
        headers=root,
        json={
            "request_id": str(uuid.uuid4()),
            "device_id": str(device),
            "purpose": "Private PG control request",
        },
    )
    assert request.status_code == 201
    request_id = request.json()["data"]["id"]
    assert (
        client.post(f"/api/v1/live-view/sessions/{request_id}/approval", headers=root).json()[
            "data"
        ]["state"]
        == "pending_consent"
    )
    assert (
        client.post(f"/api/v1/live-view/sessions/{request_id}/start", headers=root).status_code
        == 409
    )
    assert (
        client.delete(f"/api/v1/live-view/sessions/{request_id}", headers=root).status_code == 204
    )
    assert (
        client.delete(f"/api/v1/monitoring/screenshots/{identity}", headers=root).status_code == 204
    )


def test_05_runner_refuses_any_live_database_target(fixture_engine):
    from sqlalchemy import create_engine

    with pytest.raises(RuntimeError, match="target refused"):
        with create_engine(
            "postgresql+psycopg://phase4b_fixture@127.0.0.1:5432/lingaasys360"
        ).connect():
            raise AssertionError("Live target must never be connected")


def test_06_monitoring_migration_matches_model_metadata(fixture_engine):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from app.core.database import Base

    with fixture_engine.connect() as conn:
        context = MigrationContext.configure(
            conn,
            opts={
                "include_object": lambda obj, name, type_, reflected, compare_to: (
                    type_ != "table" or name.startswith(("monitoring_", "webauthn_"))
                ),
                "compare_type": True,
            },
        )
        assert compare_metadata(context, Base.metadata) == []


def test_06b_pdf_export_persisted_postgres_and_audit(http_fixture, fixture_engine):
    """Real PDF bytes from the disposable migrated database; never port 5432."""
    import io

    from pypdf import PdfReader

    from app.models.entities import AuditLog, Device

    client, sessions, root = http_fixture
    with sessions() as db:
        marker = db.scalar(select(Device).where(Device.device_uid == "private-pg-device"))
        assert marker is not None
        original = (marker.id, marker.device_uid, marker.hostname)
    for kind in ("inventory", "assignments", "alerts"):
        response = client.post("/api/v1/governance/reports/pdf", headers=root, json={"kind": kind})
        assert response.status_code == 200 and response.content.startswith(b"%PDF-")
        reader = PdfReader(io.BytesIO(response.content))
        assert len(reader.pages) >= 1
        if kind == "inventory":
            assert "Private PG" in "\n".join(page.extract_text() for page in reader.pages)
    with sessions() as db:
        audits = db.scalars(select(AuditLog).where(AuditLog.action == "report.pdf_exported")).all()
        assert len(audits) == 3 and all(a.actor_user_id for a in audits)
        marker = db.get(Device, original[0])
        assert (marker.id, marker.device_uid, marker.hostname) == original
    assert client.post("/api/v1/governance/reports/pdf", json={}).status_code == 401


@pytest.mark.skipif(not os.environ.get("PHASE4D_RUN"), reason="Phase 4D guarded runner only")
def test_07_pg_backup_restore_compatibility(http_fixture, fixture_engine):
    from phase4d_integration import verify_backup_restore

    verify_backup_restore(http_fixture, fixture_engine)


@pytest.mark.skipif(not os.environ.get("PHASE4D_RUN"), reason="Phase 4D guarded runner only")
def test_08_pg_chrome_fullstack_integration(http_fixture, fixture_engine):
    from phase4d_integration import verify_browser

    verify_browser(http_fixture, fixture_engine)


@pytest.mark.skipif(not os.environ.get("PHASE4D_RUN"), reason="Phase 4D guarded runner only")
def test_09_pg_authorization_retention_and_audits(http_fixture, fixture_engine):
    from phase4d_integration import verify_backend_matrix

    verify_backend_matrix(http_fixture, fixture_engine)


def test_09b_device_local_ip_lookup_on_postgres(http_fixture):
    """Exercise the JSON query against PostgreSQL, including scope and history."""
    from test_agent_context_workflow import (
        test_latest_local_ip_lookup_is_exact_scoped_and_read_only,
    )

    test_latest_local_ip_lookup_is_exact_scoped_and_read_only(http_fixture)


def test_10_pg_webauthn_credential_persistence_and_downgrade_guard(http_fixture, monkeypatch):
    """Last fixture test: real WebAuthn verification persists through PG connections."""
    from alembic import command
    from test_webauthn import Authenticator

    from app.domains.auth.recovery import reset_user_two_factor
    from app.domains.auth.webauthn_models import WebAuthnCredential
    from app.models.entities import User

    client, sessions, root = http_fixture
    cfg = get_settings()
    monkeypatch.setattr(cfg, "webauthn_enabled", True)
    monkeypatch.setattr(cfg, "allowed_origins", ["https://localhost:5173"])
    prefix = "/api/v1/auth/webauthn"
    proof = client.post(
        prefix + "/proof/code", headers=root, json={"code": client.fixture_recovery_codes.pop()}
    )
    assert proof.status_code == 200, proof.json().get("error", {})
    options = client.post(prefix + "/registration/options", headers=root, json=proof.json()["data"])
    assert options.status_code == 200
    options = options.json()["data"]
    authenticator = Authenticator()
    verified = client.post(
        prefix + "/registration/verify",
        headers=root,
        json={
            "challenge_id": options["challenge_id"],
            "credential": authenticator.response(options, register=True),
        },
    )
    assert verified.status_code == 200
    with sessions() as db:
        credential = db.scalar(select(WebAuthnCredential))
        assert credential.public_key and credential.sign_count == 1
        user = db.get(User, credential.user_id)
        assert user.two_factor_method == "webauthn"
        identity = user.id
    with pytest.raises(RuntimeError, match="Verified factor migration"):
        command.downgrade(migration_config(), "4b7e91a0c2d3")
    with sessions() as db:
        # Supported recovery, isolated fixture only; verifies revocation before downgrade.
        user = db.get(User, identity)
        reset_user_two_factor(db, user, actor=user)
        db.commit()
    with sessions() as db:
        assert db.scalar(select(WebAuthnCredential)).revoked_at
        assert db.get(User, identity).two_factor_required
    command.downgrade(migration_config(), "4b7e91a0c2d3")
    command.upgrade(migration_config(), "head")
