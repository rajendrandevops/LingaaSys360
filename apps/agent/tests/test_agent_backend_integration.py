from __future__ import annotations

from contextlib import asynccontextmanager
from urllib.parse import parse_qs, urlparse

import anyio
import fastapi.concurrency
import fastapi.dependencies.utils
import fastapi.routing
import httpx
import starlette.concurrency
from app.core.config import get_settings
from app.core.database import Base, get_db
from app.domains.auth.router import login_attempts
from app.domains.auth.service import _totp_code
from app.main import create_app
from cryptography.fernet import Fernet
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import FileCredentialStore
from lingaasys_agent.enrollment import enroll
from lingaasys_agent.heartbeat import send_heartbeat
from lingaasys_agent.state import StateStore
from lingaasys_agent.transport import HttpResponse
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


async def inline_run_in_threadpool(func, *args, **kwargs):
    return func(*args, **kwargs)


@asynccontextmanager
async def inline_contextmanager_in_threadpool(cm):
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
fastapi.dependencies.utils.contextmanager_in_threadpool = (
    inline_contextmanager_in_threadpool
)


class LocalAsgiClient:
    def __init__(self, app):
        self.app = app
        self.base_url = "http://testserver"

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        async def send() -> httpx.Response:
            transport = httpx.ASGITransport(app=self.app)
            async with httpx.AsyncClient(
                transport=transport, base_url=self.base_url
            ) as client:
                response = await client.request(method, url, **kwargs)
                await response.aread()
                return response

        return anyio.run(send)

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> httpx.Response:
        return self.request("POST", url, **kwargs)


class BackendTransport:
    def __init__(self, client: LocalAsgiClient):
        self.client = client

    def post_json(self, path, payload, *, credential=None):
        headers = {}
        if credential:
            headers["Authorization"] = f"LingaaSys360-Agent {credential}"
        response = self.client.post(
            f"/api/v1/{path.lstrip('/')}", json=payload, headers=headers
        )
        return HttpResponse(response.status_code, response.json())


def test_agent_local_backend_enrollment_and_heartbeat(tmp_path, monkeypatch):
    # This module also runs without the API suite/conftest. Never rely on its key.
    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr(settings, "database_url", "sqlite+pysqlite:///:memory:")
    monkeypatch.setattr(
        settings, "secret_encryption_key", Fernet.generate_key().decode()
    )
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

    app = create_app()
    app.dependency_overrides[get_db] = override_db
    login_attempts.clear()
    client = LocalAsgiClient(app)

    bootstrap = {
        "username": "admin",
        "display_name": "Initial Administrator",
        "email": "admin@example.com",
        "password": "CorrectHorse!23",
        "confirm_password": "CorrectHorse!23",
    }
    assert client.post("/api/v1/bootstrap", json=bootstrap).status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "CorrectHorse!23"},
    )
    assert login.status_code == 200
    pending = login.json()["data"]["pending_token"]
    setup = client.post(
        "/api/v1/auth/challenge/totp/start", json={"pending_token": pending}
    )
    assert setup.status_code == 200
    secret = parse_qs(urlparse(setup.json()["data"]["otpauth_uri"]).query)["secret"][0]
    login = client.post(
        "/api/v1/auth/challenge/totp/verify",
        json={
            "pending_token": pending,
            "code": _totp_code(secret, int(__import__("time").time()) // 30),
        },
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
    enrollment_response = client.post("/api/v1/agent-enrollments", headers=headers)
    assert enrollment_response.status_code == 201
    enrollment_token = enrollment_response.json()["data"]["enrollment_token"]

    config = AgentConfig(
        server_url="http://127.0.0.1:8000/api/v1",
        allow_loopback_http=True,
        state_dir=tmp_path,
        heartbeat_interval_seconds=5,
    )
    state_store = StateStore(tmp_path)
    credential_store = FileCredentialStore(tmp_path)
    transport = BackendTransport(client)

    result = enroll(
        config=config,
        token=enrollment_token,
        state_store=state_store,
        credential_store=credential_store,
        transport=transport,
    )
    device = client.get(f"/api/v1/devices/{result.device_id}", headers=headers).json()[
        "data"
    ]
    assert device["enrollment_status"] == "unassigned"
    assert device["employee_id"] is None

    heartbeat = send_heartbeat(
        config=config,
        state=state_store.load(),
        credential_store=credential_store,
        transport=transport,
    )
    assert heartbeat.accepted is True
    updated = client.get(f"/api/v1/devices/{result.device_id}", headers=headers).json()[
        "data"
    ]
    assert updated["connection_status"] == "online"
    assert updated["last_seen_at"] is not None

    assert enrollment_token not in " ".join(
        path.read_text(encoding="utf-8") for path in tmp_path.iterdir()
    )
    Base.metadata.drop_all(engine)
