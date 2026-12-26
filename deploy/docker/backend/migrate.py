"""Explicit, fixed e6 deployment migration; no automatic head/stamp/downgrade."""

import argparse
import os
from pathlib import Path

from sqlalchemy import create_engine, text

TARGET = "e6b4a92f7c31"


def engine(url):
    return create_engine(url, connect_args={"connect_timeout": 8}, pool_pre_ping=True)


def current_revision(connection):
    if not connection.scalar(text("SELECT to_regclass('public.alembic_version')")):
        return None
    revisions = (
        connection.execute(text("SELECT version_num FROM alembic_version"))
        .scalars()
        .all()
    )
    if len(revisions) != 1:
        raise RuntimeError("A single database revision is required")
    return revisions[0]


def validate_transition(actual, expected, target, approved):
    if (
        not approved
        or target != TARGET
        or actual != (None if expected == "empty" else expected)
    ):
        raise RuntimeError("Migration approval, exact source or target mismatch")
    if expected != "empty":
        raise RuntimeError(
            "This initial package supports only empty -> e6; review upgrades separately"
        )


def verify_runtime(url, expected):
    with engine(url).connect() as connection:
        if current_revision(connection) != expected or expected != TARGET:
            raise RuntimeError(
                "Schema is not the approved e6 target; no migration was executed"
            )
        row = (
            connection.execute(
                text(
                    "SELECT current_user AS role, rolsuper, rolinherit, rolcreatedb, rolcreaterole, "
                    "rolreplication, rolbypassrls, "
                    "has_schema_privilege(current_user, 'public', 'CREATE') AS schema_create, "
                    "has_table_privilege(current_user, 'public.alembic_version', 'INSERT,UPDATE,DELETE') AS version_write, "
                    "pg_has_role(current_user, 'ls360_migrator', 'MEMBER') AS migrator_member, "
                    "EXISTS(SELECT 1 FROM pg_catalog.pg_auth_members "
                    "WHERE member=(SELECT oid FROM pg_catalog.pg_roles WHERE rolname=current_user)) AS has_memberships "
                    "FROM pg_catalog.pg_roles WHERE rolname=current_user"
                )
            )
            .mappings()
            .one()
        )
        validate_runtime_permissions(dict(row))


def validate_runtime_permissions(snapshot):
    if snapshot.get("role") != "ls360_runtime" or any(
        snapshot.get(key) is not False
        for key in (
            "rolsuper",
            "rolinherit",
            "rolcreatedb",
            "rolcreaterole",
            "rolreplication",
            "rolbypassrls",
            "schema_create",
            "version_write",
            "migrator_member",
            "has_memberships",
        )
    ):
        raise RuntimeError("Runtime database role has unreviewed privileges")


def main(mode, arguments):
    parser = argparse.ArgumentParser(description=__doc__)
    if mode == "migrate":
        parser.add_argument("--approve-execution", action="store_true")
        parser.add_argument("--expected-current", required=True)
        parser.add_argument("--expected-system-id", required=True)
        parser.add_argument("--target", required=True)
    options = parser.parse_args(arguments)
    with engine(os.environ["LINGAASYS_DATABASE_URL"]).connect() as connection:
        identity = connection.execute(
            text(
                "SELECT current_database(), current_user, "
                "(pg_control_system()).system_identifier::text, current_setting('server_version_num')"
            )
        ).one()
        if identity[1] != "ls360_migrator" or not str(identity[3]).startswith("18"):
            raise RuntimeError("Unexpected database role or PostgreSQL major")
        revision = current_revision(connection)
        if mode == "inspect":
            print(
                f"database={identity[0]} role={identity[1]} system_id={identity[2]} "
                f"server_version_num={identity[3]} revision={revision or 'empty'}"
            )
            return 0
        validate_transition(
            revision,
            options.expected_current,
            options.target,
            options.approve_execution,
        )
        if identity[2] != options.expected_system_id:
            raise RuntimeError("Database system ID mismatch")
        if connection.scalar(
            text("SELECT count(*) FROM pg_tables WHERE schemaname='public'")
        ):
            raise RuntimeError("Expected a genuinely empty public schema")
        connection.commit()
        with connection.begin():
            connection.execute(text("SET LOCAL lock_timeout='5s'"))
            connection.execute(text("SET LOCAL statement_timeout='120s'"))
            if not connection.scalar(
                text("SELECT pg_try_advisory_xact_lock(36018001)")
            ):
                raise RuntimeError("Another deployment migration is active")
            # Recheck after reservation: another invocation may have committed
            # between the initial inspection and this transaction.
            validate_transition(
                current_revision(connection),
                options.expected_current,
                options.target,
                options.approve_execution,
            )
            if connection.scalar(
                text("SELECT count(*) FROM pg_tables WHERE schemaname='public'")
            ):
                raise RuntimeError("Source schema changed before migration reservation")
            from alembic import command
            from alembic.config import Config

            config = Config(str(Path("/opt/api/alembic.ini")))
            config.attributes["connection"] = connection
            command.upgrade(config, TARGET)
            if current_revision(connection) != TARGET:
                raise RuntimeError("Post-migration revision mismatch")
    print("Migration committed at exact e6; qualify grants/schema before starting API")
    return 0
