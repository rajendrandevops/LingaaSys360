"""Real PostgreSQL commits in connection-private temporary tables only.

The application schema/data is never written. Search path excludes public; all
ORM tables are verified in pg_my_temp_schema before invoking application code.
Closing the sole connection removes the fixtures without persistent DDL/cleanup.
"""

import sys
from pathlib import Path

from fastapi import Request
from sqlalchemy import MetaData, create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.core.config import Settings, get_settings  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.core.security import hash_password, verify_password  # noqa: E402
from app.domains.admin.router import create_user, ensure_default_roles, reset_password  # noqa: E402
from app.domains.admin.schemas import PasswordReset, UserCreate  # noqa: E402
from app.domains.auth.router import change_password  # noqa: E402
from app.domains.auth.schemas import PasswordChangeRequest  # noqa: E402
from app.domains.auth.service import authenticate, create_session  # noqa: E402
from app.models.entities import AuthSession, Role, User  # noqa: E402


def test_password_commit_reload_and_session_revocation_in_private_tables(monkeypatch):
    assert sys.platform == "win32", "Windows-local integration only"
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
    # Only this process opts into the guarded policy; actual ORM writes remain
    # confined to verified connection-private tables below.
    policy_settings = get_settings()
    monkeypatch.setattr(policy_settings, "environment", "development")
    monkeypatch.setattr(policy_settings, "database_url", settings.database_url)
    monkeypatch.setattr(policy_settings, "windows_local_test_password_policy", True)
    engine = create_engine(
        url, hide_parameters=True, connect_args={"options": "-c statement_timeout=5000"}
    )
    try:
        with engine.connect() as conn:
            assert conn.execute(
                text(
                    "SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port()"
                )
            ).one() == (
                "lingaasys360",
                "lingaasys360_app",
                "127.0.0.1",
                5432,
            )
            # Establish a temporary namespace, then remove public from resolution.
            conn.exec_driver_sql("CREATE TEMPORARY TABLE password_fixture_marker (id integer)")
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
                ensure_default_roles(db)
                actor = User(
                    username="fixture-root",
                    display_name="Fixture Operator",
                    is_super_admin=True,
                    password_hash=hash_password("fixture-not-used-for-login"),
                )
                db.add(actor)
                db.commit()
                viewer = db.scalar(select(Role).where(Role.name == "Auditor / Read Only"))
                created = create_user(
                    UserCreate(
                        username="fixture-ordinary",
                        display_name="Fixture Ordinary",
                        temporary_password="zephyr",
                        role_ids=[viewer.id],
                        two_factor_required=False,
                    ),
                    request,
                    db,
                    actor,
                )["data"]
                user_id = created["id"]
                reset_password(
                    user_id,
                    PasswordReset(
                        temporary_password="cobalt", confirm_password="cobalt", force_change=False
                    ),
                    request,
                    db,
                    actor,
                )
            # Independent ORM units reload actual committed PostgreSQL values.
            with sessions() as db:
                user = authenticate(db, "fixture-ordinary", "cobalt")
                assert user and user.id == user_id
                _, first = create_session(db, user, None, None)
                _, second = create_session(db, user, None, None)
                first_id, second_id = first.id, second.id
                password = "  meadow é😀  "
                result = change_password(
                    PasswordChangeRequest(
                        current_password="cobalt", new_password=password, confirm_password=password
                    ),
                    request,
                    user,
                    db,
                )
                assert result["data"]["sessions_revoked"]
            with sessions() as db:
                user = db.get(User, user_id)
                assert verify_password(password, user.password_hash)
                assert not verify_password(password.strip(), user.password_hash)
                assert not verify_password("cobalt", user.password_hash)
                assert db.get(AuthSession, first_id).revoked_at
                assert db.get(AuthSession, second_id).revoked_at
                assert authenticate(db, "fixture-ordinary", password).id == user_id
            # Exercise the root-specific policy on the existing PRIVATE fixture
            # operator. HTTP tests separately enforce fresh MFA; this direct route
            # check verifies PostgreSQL commit/reload and session invalidation.
            with sessions() as db:
                root = db.scalar(select(User).where(User.username == "fixture-root"))
                root_id = root.id
                result = change_password(
                    PasswordChangeRequest(
                        current_password="fixture-not-used-for-login",
                        new_password="zephyr",
                        confirm_password="zephyr",
                    ),
                    request,
                    root,
                    db,
                )
                assert result["data"]["sessions_revoked"]
            with sessions() as db:
                root = db.get(User, root_id)
                assert root.is_super_admin and verify_password("zephyr", root.password_hash)
                assert not verify_password("fixture-not-used-for-login", root.password_hash)
    finally:
        engine.dispose()
