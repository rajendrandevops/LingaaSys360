"""Real PostgreSQL DDL and synthetic legacy-state verification."""

import secrets
import subprocess
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import MetaData, Table, inspect, select
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_token, protect_secret
from app.domains.auth.dependencies import get_current_session
from app.domains.auth.service import _new_totp_secret, require_pending_authentication
from app.models.entities import AuthSession, PendingAuthentication, TotpEnrollment, User

ROOT = Path(__file__).resolve().parents[3]
HEAD = "c82b4e916fa0"
PARENT = "3e71c9d2a6b4"


def migrate(conf, direction, revision):
    result = subprocess.run(
        [
            str(ROOT / "apps/api/.venv/bin/python"),
            "-B",
            str(ROOT / "scripts/verify_mfa_postgres.py"),
            "migrate",
            str(Path(conf["root"]) / "manifest.json"),
            direction,
            revision,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    # No subprocess exception/SQL parameter output is included in pytest failures.
    assert result.returncode == 0, "Guarded disposable migration failed"
    return {"operation": direction, "revision": revision, "passed": True}


def test_complete_chain_schema(pg_engine):
    with pg_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == HEAD
    inspector = inspect(pg_engine)
    expected = {
        "users": {"security_generation": "0"},
        "auth_sessions": {
            "security_generation": "0",
            "authentication_strength": "legacy",
            "verification_attempt_count": "0",
        },
        "pending_authentications": {"security_generation": "-1"},
        "totp_enrollments": {"pending_attempt_count": "0"},
    }
    for table, columns in expected.items():
        actual = {column["name"]: column for column in inspector.get_columns(table)}
        for name, default in columns.items():
            assert actual[name]["nullable"] is False
            assert default in actual[name]["default"]
    totp = {column["name"]: column for column in inspector.get_columns("totp_enrollments")}
    for name in (
        "pending_authentication_id",
        "pending_session_id",
        "pending_expires_at",
        "last_accepted_step",
    ):
        assert totp[name]["nullable"] is True
    assert totp["pending_expires_at"]["type"].timezone is True
    fks = {fk["name"]: fk for fk in inspector.get_foreign_keys("totp_enrollments")}
    assert fks["fk_totp_pending_session"]["referred_table"] == "auth_sessions"
    assert fks["fk_totp_pending_authentication"]["referred_table"] == "pending_authentications"


def test_previous_revision_legacy_defaults_downgrade_reupgrade(pg_conf, pg_engine, sessions):
    import json

    results = [migrate(pg_conf, "downgrade", PARENT)]
    pg_engine.dispose()
    metadata = MetaData()
    users = Table("users", metadata, autoload_with=pg_engine)
    auth = Table("auth_sessions", metadata, autoload_with=pg_engine)
    pending = Table("pending_authentications", metadata, autoload_with=pg_engine)
    totp = Table("totp_enrollments", metadata, autoload_with=pg_engine)
    now = datetime.now(UTC)
    user_id, factor_user, session_id, challenge_id = (uuid.uuid4() for _ in range(4))
    session_token, pending_token = secrets.token_urlsafe(40), secrets.token_urlsafe(40)
    factor = protect_secret(_new_totp_secret())
    with pg_engine.begin() as conn:
        for uid, method in ((user_id, None), (factor_user, "totp")):
            conn.execute(
                users.insert().values(
                    id=uid,
                    username=f"legacy-{uid.hex}",
                    display_name="Synthetic legacy user",
                    password_hash="synthetic-unusable-password",
                    is_active=True,
                    is_super_admin=False,
                    password_changed_at=now,
                    password_change_required=False,
                    password_never_expires=False,
                    two_factor_required=True,
                    two_factor_method=method,
                    created_at=now,
                    updated_at=now,
                )
            )
        conn.execute(
            auth.insert().values(
                id=session_id,
                user_id=user_id,
                token_hash=hash_token(session_token),
                created_at=now,
                last_activity_at=now,
                expires_at=now + timedelta(hours=1),
            )
        )
        conn.execute(
            pending.insert().values(
                id=challenge_id,
                user_id=user_id,
                token_hash=hash_token(pending_token),
                required_action="two_factor_enrollment",
                method="totp",
                created_at=now,
                expires_at=now + timedelta(hours=1),
                attempt_count=0,
            )
        )
        conn.execute(
            totp.insert().values(
                id=uuid.uuid4(),
                user_id=factor_user,
                secret_ciphertext=factor,
                verified_at=now,
                created_at=now,
                updated_at=now,
            )
        )
    results.append(migrate(pg_conf, "upgrade", HEAD))
    pg_engine.dispose()
    with sessions() as db:
        user = db.get(User, user_id)
        assert user.two_factor_required is True and user.security_generation == 0
        session = db.get(AuthSession, session_id)
        assert session.authentication_strength == "legacy" and session.security_generation == 0
        assert db.get(PendingAuthentication, challenge_id).security_generation == -1
        enrollment = db.scalar(select(TotpEnrollment).where(TotpEnrollment.user_id == factor_user))
        assert enrollment.secret_ciphertext == factor and enrollment.verified_at == now
        assert db.get(User, factor_user).two_factor_required is True
    with sessions() as db, pytest.raises(HTTPException) as failure:
        get_current_session(
            Request({"type": "http", "method": "GET", "headers": []}),
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=session_token),
            db,
        )
    assert failure.value.status_code == 401
    with sessions() as db, pytest.raises(HTTPException) as failure:
        require_pending_authentication(db, pending_token, required_action="two_factor_enrollment")
    assert failure.value.status_code == 401
    results.append(migrate(pg_conf, "downgrade", PARENT))
    pg_engine.dispose()
    with pg_engine.connect() as conn:
        assert (
            conn.execute(select(auth.c.revoked_at).where(auth.c.id == session_id)).scalar()
            is not None
        )
        assert (
            conn.execute(select(pending.c.consumed_at).where(pending.c.id == challenge_id)).scalar()
            is not None
        )
        assert (
            conn.execute(select(users.c.two_factor_required).where(users.c.id == user_id)).scalar()
            is True
        )
        assert (
            conn.execute(
                select(totp.c.secret_ciphertext).where(totp.c.user_id == factor_user)
            ).scalar()
            == factor
        )
    assert "security_generation" not in {
        col["name"] for col in inspect(pg_engine).get_columns("users")
    }
    results.append(migrate(pg_conf, "upgrade", HEAD))
    pg_engine.dispose()
    with sessions() as db:
        assert db.get(AuthSession, session_id).revoked_at is not None
        assert db.get(PendingAuthentication, challenge_id).consumed_at is not None
        assert db.get(User, user_id).two_factor_required is True
    results.append(
        {
            "legacy_sessions_fail_closed": True,
            "legacy_challenges_fail_closed": True,
            "mandatory_policy_preserved": True,
            "verified_factor_preserved": True,
        }
    )
    (Path(pg_conf["results"]) / "migrations.json").write_text(json.dumps(results, indent=2))


@pytest.mark.parametrize("column", ["pending_authentication_id", "pending_session_id"])
def test_new_foreign_keys_enforced(sessions, column):
    with sessions() as db:
        enrollment = db.scalar(select(TotpEnrollment).limit(1))
        assert enrollment is not None
        with pytest.raises(IntegrityError), db.begin_nested():
            setattr(enrollment, column, uuid.uuid4())
            db.flush()
