"""Opt-in Windows-only policy boundaries; HTTP writes use in-memory fixtures."""

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import effective_password_policy, verify_password
from app.models.entities import AuthSession, User


@pytest.fixture
def local_policy(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "windows_local_test_password_policy", True)
    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql+psycopg://lingaasys360_app@127.0.0.1:5432/lingaasys360",
    )
    monkeypatch.setattr(settings, "allowed_origins", ["http://127.0.0.1:5173"])
    monkeypatch.setattr("app.core.security.platform.system", lambda: "Windows")
    # Conftest's Engine guard STILL prohibits all real database connections.
    return settings


@pytest.mark.parametrize("index", range(7))
def test_local_super_admin_accepts_optional_categories_and_unicode(local_policy, index):
    from app.core.security import password_policy_errors

    values = ["zephyr", "ZEPHYR", "957284", "*?[]{}", "a b c d", "é" * 6, "😀" * 128]
    assert effective_password_policy() == {
        "min_length": 6,
        "max_length": 128,
        "require_categories": False,
    }
    assert not password_policy_errors(values[index])
    assert password_policy_errors("z" * 5)
    assert password_policy_errors("z" * 129)


@pytest.mark.parametrize(
    "case",
    [
        "disabled",
        "production",
        "staging",
        "test",
        "linux",
        "host",
        "port",
        "database",
        "administrator_role",
        "query",
        "driver",
        "origin",
        "empty_origins",
        "malformed",
    ],
)
def test_override_fails_closed_outside_approved_target(local_policy, monkeypatch, case):
    if case == "disabled":
        monkeypatch.setattr(local_policy, "windows_local_test_password_policy", False)
    elif case in {"production", "staging", "test"}:
        monkeypatch.setattr(local_policy, "environment", case)
    elif case == "linux":
        monkeypatch.setattr("app.core.security.platform.system", lambda: "Linux")
    elif case == "origin":
        monkeypatch.setattr(local_policy, "allowed_origins", ["https://example.invalid"])
    elif case == "empty_origins":
        monkeypatch.setattr(local_policy, "allowed_origins", [])
    else:
        urls = {
            "host": "postgresql+psycopg://lingaasys360_app@192.0.2.1:5432/lingaasys360",
            "port": "postgresql+psycopg://lingaasys360_app@127.0.0.1:55432/lingaasys360",
            "database": "postgresql+psycopg://lingaasys360_app@127.0.0.1:5432/production",
            "administrator_role": "postgresql+psycopg://postgres@127.0.0.1:5432/lingaasys360",
            "query": "postgresql+psycopg://lingaasys360_app@127.0.0.1:5432/lingaasys360?host=elsewhere",
            "driver": "postgresql://lingaasys360_app@127.0.0.1:5432/lingaasys360",
            "malformed": "not-a-database-url",
        }
        monkeypatch.setattr(local_policy, "database_url", urls[case])
    assert effective_password_policy() == {
        "min_length": 14,
        "max_length": 128,
        "require_categories": True,
    }


def test_existing_root_change_uses_local_policy_and_revokes_sessions(authenticated, local_policy):
    client, sessions, headers = authenticated
    response = client.get("/api/v1/auth/password-policy", headers=headers)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["data"]["min_length"] == 6
    assert client.get("/api/v1/auth/password-policy").status_code == 401
    user_before = client.get("/api/v1/auth/me", headers=headers).json()["data"]
    payload = {
        "current_password": "incorrect-fixture",
        "new_password": "zephyr",
        "confirm_password": "zephyr",
    }
    assert (
        client.post("/api/v1/auth/password", headers=headers, json=payload).json()["error"]["code"]
        == "current_password_invalid"
    )
    payload["current_password"] = "CorrectHorse!2345"
    payload["confirm_password"] = "different"
    assert client.post("/api/v1/auth/password", headers=headers, json=payload).status_code == 422
    payload["confirm_password"] = "zephyr"
    assert client.post("/api/v1/auth/password", headers=headers, json=payload).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    with sessions() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        assert str(user.id) == user_before["id"] and user.is_super_admin
        assert user.two_factor_required and user.two_factor_method == "totp"
        assert verify_password("zephyr", user.password_hash)
        assert not verify_password("CorrectHorse!2345", user.password_hash)
        assert all(
            item.revoked_at
            for item in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id))
        )
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": "CorrectHorse!2345"}
        ).status_code
        == 401
    )
    login = client.post("/api/v1/auth/login", json={"username": "admin", "password": "zephyr"})
    assert login.json()["data"]["authentication_state"] == "second_factor_required"
    assert not login.json()["data"]["access_token"]


def test_all_set_password_workflows_share_override(authenticated, local_policy):
    client, _, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    role = next(item for item in roles if item["name"] == "Administrator")
    assert all(item["password_policy"]["min_length"] == 6 for item in roles)
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "local-policy-fixture",
            "display_name": "Policy Fixture",
            "role_ids": [role["id"]],
            "temporary_password": "zephyr",
            "two_factor_required": False,
        },
    )
    assert created.status_code == 201
    user_id = created.json()["data"]["id"]
    assert (
        client.post(
            f"/api/v1/admin/users/{user_id}/reset-password",
            headers=headers,
            json={"temporary_password": "cobalt", "confirm_password": "cobalt"},
        ).status_code
        == 200
    )
    login = client.post(
        "/api/v1/auth/login", json={"username": "local-policy-fixture", "password": "cobalt"}
    ).json()["data"]
    assert login["user"]["password_policy"]["min_length"] == 6
    assert (
        client.post(
            "/api/v1/auth/challenge/password",
            json={
                "pending_token": login["pending_token"],
                "new_password": "meadow",
                "confirm_password": "meadow",
            },
        ).status_code
        == 200
    )
