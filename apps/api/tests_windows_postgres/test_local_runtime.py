"""Read-only integration checks for the approved Windows development database.

No bootstrap, credential changes, DDL, fixture writes, or teardown deletion.
Run separately from SQLite and the Linux disposable-cluster suites.
"""

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api"))

from app.core.config import Settings  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.models import entities  # noqa: E402, F401


@pytest.fixture(scope="module")
def database():
    settings = Settings(_env_file=ROOT / "apps/api/.env")
    url = make_url(settings.database_url)
    assert (url.host, url.port, url.database, url.username) == (
        "127.0.0.1", 5432, "lingaasys360", "lingaasys360_app",
    ), "Unexpected integration target; connection refused"
    assert url.get_backend_name() == "postgresql" and not url.query
    engine = create_engine(
        url, hide_parameters=True,
        connect_args={"options": "-c default_transaction_read_only=on -c statement_timeout=5000"},
    )
    try:
        with engine.connect() as conn:
            assert conn.execute(text(
                "SELECT current_database(), current_user, host(inet_server_addr()), "
                "inet_server_port(), current_setting('transaction_read_only')"
            )).one() == ("lingaasys360", "lingaasys360_app", "127.0.0.1", 5432, "on")
            yield conn
    finally:
        engine.dispose()


def test_supported_revision(database):
    assert database.execute(text("SELECT version_num FROM alembic_version")).scalars().all() == [
        "e6b4a92f7c31"
    ]


def test_server_and_dedicated_role_privileges(database):
    assert int(database.execute(text("SHOW server_version_num")).scalar_one()) >= 150000
    assert database.execute(text(
        "SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication "
        "FROM pg_roles WHERE rolname=current_user"
    )).one() == (False, False, False, False)


@pytest.mark.parametrize("table", list(Base.metadata.sorted_tables), ids=lambda table: table.name)
def test_migrated_models_are_queryable_read_only(database, table):
    columns = {column["name"] for column in inspect(database).get_columns(table.name)}
    assert set(table.columns.keys()) <= columns
    assert database.execute(select(func.count()).select_from(table)).scalar_one() >= 0
