"""Separate PostgreSQL suite: never imports the SQLite suite's conftest.

Only scripts/verify_mfa_postgres.py may initialize this suite. No .env, primary
database, Base.create_all, Base.drop_all or externally supplied database URL.
"""

import importlib.util
import os
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "mfa_pg_guard", ROOT / "scripts/verify_mfa_postgres.py"
)
guard = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = guard
spec.loader.exec_module(guard)


@pytest.fixture(scope="session")
def pg_conf():
    # The runner already installed global pre-connect guards BEFORE app imports.
    path = os.environ.get("MFA_PG_MANIFEST")
    guard.check(path is not None, "Use the guarded PostgreSQL verification runner")
    return guard.load_manifest(path)


@pytest.fixture(scope="session")
def pg_engine(pg_conf):
    from app.core.config import get_settings

    guard.check(get_settings().model_config["env_file"] is None, "Dotenv not disabled")
    engine = create_engine(
        get_settings().database_url, hide_parameters=True, pool_size=12, max_overflow=4
    )
    with engine.connect():
        pass  # Global checkout guard asserts live database/role/socket/run identity.
    yield engine
    engine.dispose()


@pytest.fixture
def sessions(pg_engine):
    return sessionmaker(pg_engine, expire_on_commit=False)
