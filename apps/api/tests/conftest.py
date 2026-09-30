import os

os.environ.setdefault("LINGAASYS_ENVIRONMENT", "test")
os.environ.setdefault(
    "LINGAASYS_SECRET_ENCRYPTION_KEY",
    "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA=",
)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.domains.auth.router import login_attempts
from app.main import create_app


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
    with TestClient(application) as client:
        yield client, session_factory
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
