import base64
import os
from contextlib import asynccontextmanager
from typing import Any

import anyio
import fastapi.concurrency
import fastapi.dependencies.utils
import fastapi.routing
import httpx
import pytest
import starlette.concurrency
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings

# This affects only the test process. Never inherit deployment configuration.
for variable in tuple(os.environ):
    if variable.startswith("LINGAASYS_"):
        del os.environ[variable]
os.environ["LINGAASYS_ENVIRONMENT"] = "test"
os.environ["LINGAASYS_DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["LINGAASYS_SECRET_ENCRYPTION_KEY"] = base64.urlsafe_b64encode(os.urandom(32)).decode()

# Disable dotenv for every settings-cache refresh, before importing database/app.
Settings.model_config["env_file"] = None
get_settings.cache_clear()


@event.listens_for(Engine, "do_connect")
def require_isolated_test_database(dialect, connection_record, connection_args, connection_params):
    if dialect.name != "sqlite" or not connection_args or connection_args[0] != ":memory:":
        raise RuntimeError("Backend tests may connect only to in-memory SQLite")


from app.core.database import Base, get_db  # noqa: E402 (isolation must precede app imports)
from app.domains.auth.router import login_attempts  # noqa: E402
from app.main import create_app  # noqa: E402


async def inline_run_in_threadpool(func: Any, *args: Any, **kwargs: Any) -> Any:
    """Run sync route functions inline in tests to avoid local AnyIO threadpool hangs."""

    return func(*args, **kwargs)


@asynccontextmanager
async def inline_contextmanager_in_threadpool(cm: Any):
    try:
        yield cm.__enter__()
    except Exception as exc:
        ok = bool(cm.__exit__(type(exc), exc, exc.__traceback__))
        if not ok:
            raise
    else:
        cm.__exit__(None, None, None)


starlette.concurrency.run_in_threadpool = inline_run_in_threadpool
fastapi.routing.run_in_threadpool = inline_run_in_threadpool
fastapi.dependencies.utils.run_in_threadpool = inline_run_in_threadpool
fastapi.concurrency.contextmanager_in_threadpool = inline_contextmanager_in_threadpool
fastapi.dependencies.utils.contextmanager_in_threadpool = inline_contextmanager_in_threadpool


class LocalAsgiClient:
    """Synchronous test helper for exercising the FastAPI app in process."""

    def __init__(self, app: Any):
        self.app = app
        self.base_url = "http://testserver"

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        async def send() -> httpx.Response:
            transport = httpx.ASGITransport(app=self.app)
            cookies = kwargs.pop("cookies", None)
            async with httpx.AsyncClient(
                transport=transport, base_url=self.base_url, cookies=cookies
            ) as client:
                response = await client.request(method, url, **kwargs)
                await response.aread()
                return response

        return anyio.run(send)

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def put(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("PUT", url, **kwargs)

    def patch(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("PATCH", url, **kwargs)

    def delete(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("DELETE", url, **kwargs)

    def close(self) -> None:
        return None


@pytest.fixture
def api():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    def override_db():
        with session_factory() as session:
            yield session

    application = create_app()
    application.dependency_overrides[get_db] = override_db
    login_attempts.clear()
    client = LocalAsgiClient(application)
    try:
        yield client, session_factory
    finally:
        client.close()
        Base.metadata.drop_all(engine)


@pytest.fixture
def authenticated(api):
    client, session_factory = api
    bootstrap = {
        "username": "admin",
        "display_name": "Initial Administrator",
        "email": "admin@example.com",
        "password": "CorrectHorse!2345",
        "confirm_password": "CorrectHorse!2345",
    }
    assert client.post("/api/v1/bootstrap", json=bootstrap).status_code == 201
    # Explicit initialization for this isolated administrative fixture only.
    from app.domains.admin.router import ensure_default_roles

    with session_factory() as seed:
        ensure_default_roles(seed)
        from app.domains.productivity.service import ensure_categories

        ensure_categories(seed)  # Explicit isolated-fixture setup; never a GET side effect.
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "CorrectHorse!2345"},
    )
    assert response.status_code == 200
    from auth_helpers import finish_fixture_mfa

    response = finish_fixture_mfa(client, response)
    token = response.json()["data"]["access_token"]
    return client, session_factory, {"Authorization": f"Bearer {token}"}


@pytest.fixture
def optional_authenticated(api):
    """Ordinary account for tests of voluntary MFA enrollment and disabling."""
    from app.core.security import hash_password
    from app.models.entities import User

    client, sessions = api
    with sessions() as db:
        db.add(
            User(
                username="admin",
                display_name="Optional MFA test user",
                password_hash=hash_password("CorrectHorse!2345"),
            )
        )
        db.commit()
    response = client.post(
        "/api/v1/auth/login",
        json={
            "username": "admin",
            "password": "CorrectHorse!2345",
        },
    )
    assert response.status_code == 200
    return client, sessions, {"Authorization": "Bearer " + response.json()["data"]["access_token"]}
