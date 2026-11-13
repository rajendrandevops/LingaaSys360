"""Organization commits against connection-private PostgreSQL TEMP tables only."""

import sys
from pathlib import Path

from fastapi import Request
from sqlalchemy import MetaData, create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.core.config import Settings  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.domains.admin.router import create_user, ensure_default_roles, update_user, user_directory  # noqa: E402
from app.domains.admin.schemas import UserCreate, UserUpdate  # noqa: E402
from app.domains.auth.router import change_password  # noqa: E402
from app.domains.auth.schemas import PasswordChangeRequest  # noqa: E402
from app.domains.auth.service import create_session  # noqa: E402
from app.domains.departments.router import create, department_dependencies, directory, update  # noqa: E402
from app.domains.departments.schemas import DepartmentCreate, DepartmentUpdate  # noqa: E402
from app.domains.devices.router import (  # noqa: E402
    assign,
    create_employee,
    device_directory,
    employee_directory,
    update_employee,
)
from app.domains.devices.schemas import AssignmentCreate, EmployeeCreate, EmployeeUpdate  # noqa: E402
from app.domains.monitoring.router import summary  # noqa: E402
from app.models.entities import (  # noqa: E402
    AuditLog,
    AuthSession,
    Department,
    Device,
    DeviceAssignment,
    Employee,
    Role,
    User,
)


def test_organization_commit_and_independent_reload_in_private_tables():
    assert sys.platform == "win32"
    settings = Settings(_env_file=ROOT / "apps/api/.env")
    url = make_url(settings.database_url)
    assert settings.environment == "development"
    assert (url.get_backend_name(), url.host, url.port, url.database, url.username) == (
        "postgresql",
        "127.0.0.1",
        5432,
        "lingaasys360",
        "lingaasys360_app",
    ) and not url.query
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": "-c statement_timeout=5000"}
    )
    try:
        with engine.connect() as conn:
            assert conn.execute(
                text(
                    "SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port()"
                )
            ).one() == ("lingaasys360", "lingaasys360_app", "127.0.0.1", 5432)
            conn.exec_driver_sql("CREATE TEMPORARY TABLE organization_fixture_marker (id integer)")
            conn.exec_driver_sql("SET search_path TO pg_temp")
            private = MetaData()
            for table in Base.metadata.sorted_tables:
                assert table.schema is None
                table.to_metadata(private)._prefixes.append("TEMPORARY")
            private.create_all(conn, checkfirst=False)
            for name in private.tables:
                assert conn.execute(
                    text(
                        "SELECT relnamespace = pg_my_temp_schema() FROM pg_class WHERE oid = to_regclass(:name)"
                    ),
                    {"name": name},
                ).scalar_one()
            conn.commit()
            sessions = sessionmaker(bind=conn, autoflush=False, expire_on_commit=False)
            request = Request(
                {"type": "http", "method": "POST", "headers": [], "client": ("127.0.0.1", 0)}
            )
            with sessions() as db:
                actor = User(
                    username="fixture-root",
                    display_name="Fixture Operator",
                    is_super_admin=True,
                    password_hash=hash_password("Isolated!FixturePassword42"),
                )
                db.add(actor)
                db.commit()
                actor_id = actor.id
                department = create(
                    DepartmentCreate(name="Fixture Department"), request, db, actor
                )["data"]
                department_id = department["id"]
                employee = create_employee(
                    EmployeeCreate(
                        employee_code="FIXTURE-01",
                        display_name="Fixture Employee",
                        department_id=department_id,
                    ),
                    request,
                    db,
                    actor,
                )["data"]
                employee_id = employee["id"]
            with sessions() as db:
                actor = db.get(User, actor_id)
                assert db.get(Employee, employee_id).department_id == department_id
                updated = update_employee(
                    employee_id, EmployeeUpdate(display_name="Fixture Updated"), request, db, actor
                )["data"]
                assert updated["id"] == employee_id
                update(department_id, DepartmentUpdate(name="Fixture Renamed"), request, db, actor)
                device = Device(
                    device_uid="fixture-device",
                    hostname="FIXTURE-PC",
                    agent_credential_hash="private-fixture-marker",
                )
                db.add(device)
                db.commit()
                device_id = device.id
                assign(device_id, AssignmentCreate(employee_id=employee_id), request, db, actor)
            with sessions() as db:
                assert db.get(Department, department_id).name == "Fixture Renamed"
                employee = db.get(Employee, employee_id)
                assert employee.display_name == "Fixture Updated" and employee.status == "active"
                assignment = db.scalar(
                    select(DeviceAssignment).where(DeviceAssignment.device_id == device_id)
                )
                assert (
                    assignment.employee_id == employee_id
                    and assignment.department_id == department_id
                )
                assert db.get(Device, device_id).agent_credential_hash == "private-fixture-marker"
                actor = db.get(User, actor_id)
                listed = directory(
                    q="Renamed", status_filter="active", page=1, page_size=20, db=db, user=actor
                )["data"]
                assert listed["total"] == 1 and listed["items"][0]["employee_count"] == 1
                listed = employee_directory(
                    q="FIXTURE-PC",
                    department_id=department_id,
                    status_filter="active",
                    category="Employee",
                    page=1,
                    page_size=20,
                    db=db,
                    user=actor,
                )["data"]
                assert listed["total"] == 1 and listed["counts"]["assigned_devices"] == 1
                assert listed["items"][0]["id"] == employee_id
                devices = device_directory(
                    q="FIXTURE-PC",
                    department_id=department_id,
                    employee_id=None,
                    view="Assigned",
                    page=1,
                    page_size=20,
                    db=db,
                    user=actor,
                )["data"]
                assert devices["total"] == devices["counts"]["Offline"] == 1
                assert summary(db=db, user=actor)["data"]["offline_devices"] == 1
                ensure_default_roles(db)
                role = db.scalar(select(Role).where(Role.name == "Auditor / Read Only"))
                created_user = create_user(
                    UserCreate(
                        username="fixture-managed",
                        display_name="Fixture Managed",
                        temporary_password="Violet!MountainWind42",
                        two_factor_required=False,
                        role_ids=[role.id],
                    ),
                    request,
                    db,
                    actor,
                )["data"]
                managed_id = created_user["id"]
                managed = db.get(User, managed_id)
                # Complete the supported required password change before issuing a session.
                change_password(
                    PasswordChangeRequest(
                        current_password="Violet!MountainWind42",
                        new_password="Cobalt!ForestBreeze73",
                        confirm_password="Cobalt!ForestBreeze73",
                    ),
                    request,
                    managed,
                    db,
                )
                _, session = create_session(db, managed, None, None)
                session_id = session.id
                db.commit()
                update_user(
                    managed_id,
                    UserUpdate(display_name="Fixture Edited", is_active=False),
                    request,
                    db,
                    actor,
                )
            with sessions() as db:
                managed = db.get(User, managed_id)
                assert not managed.is_active and managed.display_name == "Fixture Edited"
                assert db.get(AuthSession, session_id).revoked_at
                actor = db.get(User, actor_id)
                users = user_directory(
                    q="Edited",
                    status_filter="disabled",
                    role_id=None,
                    page=1,
                    page_size=20,
                    db=db,
                    actor=actor,
                )["data"]
                assert users["total"] == 1 and users["items"][0]["id"] == managed_id
                assert {"name": "employees", "count": 1} in department_dependencies(
                    db, department_id
                )
                for action in (
                    "department.created",
                    "department.updated",
                    "employee.created",
                    "employee.updated",
                    "device.assigned",
                ):
                    assert db.scalar(select(AuditLog).where(AuditLog.action == action))
            verify_governance_persistence(sessions, actor_id, department_id, request)
    finally:
        engine.dispose()


def verify_governance_persistence(sessions, actor_id, department_id, request):
    """Independent commits on the already verified connection-private TEMP schema."""
    from datetime import UTC, datetime

    from app.domains.admin.schemas import RoleWrite
    from app.domains.auth.service import utc_aware
    from app.domains.governance.router import (
        AlertTransition,
        add_role,
        audit,
        delete_role,
        edit_role,
        reports,
        transition_alert,
    )
    from app.domains.settings.router import public_organization, update_organization
    from app.domains.settings.schemas import OrganizationUpdate
    from app.models.entities import Alert, AlertEvent, OrganizationProfile, UserDepartmentAssignment

    with sessions() as db:
        actor = db.get(User, actor_id)
        role = add_role(
            RoleWrite(name="Private Governance", permission_keys=["dashboard:view"]),
            request,
            db,
            actor,
        )["data"]
        role_id = role["id"]
        edit_role(
            role_id,
            RoleWrite(name="Private Governance Edited", permission_keys=["reports:view"]),
            request,
            db,
            actor,
        )
        assert public_organization(db)["data"]["name"]
        assert db.scalar(select(OrganizationProfile)) is None
        update_organization(
            OrganizationUpdate(name="Private Governance Organization", timezone="UTC"),
            request,
            db,
            actor,
        )
        item = Alert(
            department_id=department_id,
            rule_name="Private Alert",
            event_summary="Fixture only",
            severity="warning",
            occurred_at=datetime.now(UTC),
        )
        db.add(item)
        db.commit()
        alert_id = item.id
        transition_alert(alert_id, AlertTransition(status="acknowledged"), request, db, actor)
        transition_alert(alert_id, AlertTransition(status="resolved"), request, db, actor)
        scoped = User(
            username="private-governance-reader",
            display_name="Private Reader",
            password_hash=actor.password_hash,
        )
        db.add(scoped)
        db.flush()
        db.add(UserDepartmentAssignment(user_id=scoped.id, department_id=department_id))
        db.commit()
        scoped_id = scoped.id
    with sessions() as db:
        actor = db.get(User, actor_id)
        assert db.get(Role, role_id).name == "Private Governance Edited"
        assert {p.key for p in db.get(Role, role_id).permissions} == {"reports:view"}
        assert db.get(Alert, alert_id).status == "resolved"
        assert len(list(db.scalars(select(AlertEvent).where(AlertEvent.alert_id == alert_id)))) == 2
        assert db.scalar(select(OrganizationProfile)).name == "Private Governance Organization"
        scoped_audit = audit(
            q="",
            actor_name="",
            action="",
            date_from=None,
            date_to=None,
            page=1,
            page_size=20,
            db=db,
            actor=db.get(User, scoped_id),
        )["data"]
        assert scoped_audit["total"] >= 3
        assert all(
            row["metadata"]["_department_scope_id"] == str(department_id)
            for row in scoped_audit["items"]
        )
        output = reports(
            kind="alerts",
            q="Private Alert",
            date_from=None,
            date_to=None,
            page=1,
            page_size=20,
            format="csv_data",
            db=db,
            actor=actor,
        )["data"]
        assert "Private Alert" in output["csv"] and "resolved" in output["csv"]
        delete_role(role_id, request, db, actor)
    with sessions() as db:
        assert db.get(Role, role_id) is None
        assert utc_aware(db.get(Alert, alert_id).occurred_at).tzinfo is not None
