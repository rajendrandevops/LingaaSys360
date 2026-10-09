import os
from typing import Any

os.environ.setdefault("LINGAASYS_ENVIRONMENT", "test")
os.environ.setdefault(
    "LINGAASYS_SECRET_ENCRYPTION_KEY",
    "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
)

from contextlib import asynccontextmanager

import anyio
import fastapi.concurrency
import fastapi.dependencies.utils
import fastapi.routing
import httpx
import pytest
import starlette.concurrency
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.domains.auth.router import login_attempts
from app.main import create_app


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
            async with httpx.AsyncClient(
                transport=transport, base_url=self.base_url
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
        "password": "CorrectHorse!23",
        "confirm_password": "CorrectHorse!23",
    }
    assert client.post("/api/v1/bootstrap", json=bootstrap).status_code == 201
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "CorrectHorse!23"},
    )
    assert response.status_code == 200
    token = response.json()["data"]["access_token"]
    return client, session_factory, {"Authorization": f"Bearer {token}"}
