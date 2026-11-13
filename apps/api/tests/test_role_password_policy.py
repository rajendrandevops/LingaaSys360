"""Role/environment boundaries and transactional password workflows on isolated fixtures."""

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import effective_password_policy, password_policy_errors, verify_password
from app.models.entities import AuditLog, AuthSession, User


@pytest.mark.parametrize("length", [0, 5, 6, 13, 14, 127, 128, 129, 4096])
def test_ordinary_boundaries(length):
    errors = password_policy_errors(
        "z" * length, policy=effective_password_policy(privileged=False)
    )
    assert bool(errors) == (length < 6 or length > 128)


@pytest.mark.parametrize("index", range(4))
def test_ordinary_unicode_and_spaces_preserved(index):
    values = ["zephyr meadow", "é" * 6, "😀" * 128, "  zéphyr  "]
    assert not password_policy_errors(
        values[index], policy=effective_password_policy(privileged=False)
    )


def test_common_and_invalid_unicode_rejected_for_ordinary():
    policy = effective_password_policy(privileged=False)
    for value in ["123456", "password", "qwerty", "abc123", "      ", "zephyr\ud800"]:
        assert password_policy_errors(value, policy=policy)


def test_production_and_configured_minimum_fail_strong(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "environment", "production")
    assert effective_password_policy(privileged=False) == effective_password_policy()
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr(settings, "development_password_min_length", 10)
    assert effective_password_policy(privileged=False)["min_length"] == 10
    assert effective_password_policy()["min_length"] >= 14


@pytest.mark.parametrize(
    "role_name",
    [
        "Auditor / Read Only",
        "Administrator",
        "Security Administrator",
        "Monitoring Manager",
        "Department Manager",
    ],
)
def test_create_reset_required_and_self_change_share_effective_policy(authenticated, role_name):
    client, sessions, root = authenticated
    roles = client.get("/api/v1/admin/roles", headers=root).json()["data"]
    role = next(item for item in roles if item["name"] == role_name)
    ordinary = role_name == "Auditor / Read Only"
    assert role["password_policy"]["min_length"] == (6 if ordinary else 14)
    short = "zephyr"
    strong = "Aa1!" + "z" * 20
    creation = {
        "username": "fixture-reader",
        "display_name": "Fixture Reader",
        "temporary_password": short,
        "role_ids": [role["id"]],
        "two_factor_required": False,
    }
    response = client.post("/api/v1/admin/users", headers=root, json=creation)
    assert response.status_code == (201 if ordinary else 422)
    if not ordinary:
        creation["temporary_password"] = strong
        response = client.post("/api/v1/admin/users", headers=root, json=creation)
    assert response.status_code == 201
    user_id = response.json()["data"]["id"]
    assert response.json()["data"]["password_policy"] == role["password_policy"]
    login = client.post(
        "/api/v1/auth/login",
        json={"username": creation["username"], "password": creation["temporary_password"]},
    ).json()["data"]
    assert login["user"]["password_policy"] == role["password_policy"]
    pending = login["pending_token"]
    next_password = "cobalt" if ordinary else "Bb2@" + "y" * 20
    if not ordinary:
        invalid = client.post(
            "/api/v1/auth/challenge/password",
            json={"pending_token": pending, "new_password": short, "confirm_password": short},
        )
        assert invalid.status_code == 422
    changed = client.post(
        "/api/v1/auth/challenge/password",
        json={
            "pending_token": pending,
            "new_password": next_password,
            "confirm_password": next_password,
        },
    )
    assert changed.status_code == 200
    headers = {"Authorization": "Bearer " + changed.json()["data"]["access_token"]}
    another = client.post(
        "/api/v1/auth/login", json={"username": creation["username"], "password": next_password}
    ).json()["data"]
    final_password = "  meadow é😀  " if ordinary else "Cc3#" + "q" * 124
    payload = {
        "current_password": "incorrect-fixture",
        "new_password": final_password,
        "confirm_password": final_password,
    }
    wrong = client.post("/api/v1/auth/password", headers=headers, json=payload)
    assert wrong.status_code == 400 and wrong.json()["error"]["code"] == "current_password_invalid"
    payload["current_password"] = next_password
    payload["confirm_password"] += "x"
    assert client.post("/api/v1/auth/password", headers=headers, json=payload).status_code == 422
    payload["confirm_password"] = final_password
    assert client.post("/api/v1/auth/password", headers=headers, json=payload).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer " + another["access_token"]}
        ).status_code
        == 401
    )
    # New ORM connection verifies committed hash, identity and revoked sessions.
    with sessions() as db:
        user = db.scalar(select(User).where(User.username == creation["username"]))
        assert str(user.id) == user_id and user.roles[0].name == role_name
        assert verify_password(final_password, user.password_hash)
        assert not verify_password(final_password.strip() + "x", user.password_hash)
        assert not verify_password(next_password, user.password_hash)
        assert all(
            item.revoked_at
            for item in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id))
        )
        assert db.scalar(
            select(AuditLog).where(
                AuditLog.action == "auth.password_changed", AuditLog.target_id == user_id
            )
        )
    reset = {"temporary_password": short, "confirm_password": short, "force_change": False}
    result = client.post(f"/api/v1/admin/users/{user_id}/reset-password", headers=root, json=reset)
    assert result.status_code == (200 if ordinary else 422)
    if not ordinary:
        reset.update(temporary_password=strong, confirm_password=strong)
        assert (
            client.post(
                f"/api/v1/admin/users/{user_id}/reset-password", headers=root, json=reset
            ).status_code
            == 200
        )


def test_custom_write_role_cannot_select_relaxed_policy(authenticated):
    client, _, headers = authenticated
    role = client.post(
        "/api/v1/admin/roles",
        headers=headers,
        json={"name": "Custom fixture operator", "permission_keys": ["devices:edit"]},
    ).json()["data"]
    response = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "custom-fixture",
            "display_name": "Custom Fixture",
            "temporary_password": "zephyr",
            "role_ids": [role["id"]],
            "two_factor_required": False,
        },
    )
    assert response.status_code == 422


def test_promotion_requires_stronger_password_before_privileged_access(authenticated):
    client, _, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    privileged = next(item for item in roles if item["name"] == "Administrator")
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "promotion-fixture",
            "display_name": "Promotion Fixture",
            "temporary_password": "zephyr",
            "role_ids": [viewer["id"]],
            "two_factor_required": False,
        },
    ).json()["data"]
    # Administrator reset clears the initial-change flag through the supported flow.
    assert (
        client.post(
            f"/api/v1/admin/users/{created['id']}/reset-password",
            headers=headers,
            json={
                "temporary_password": "cobalt",
                "confirm_password": "cobalt",
                "force_change": False,
            },
        ).status_code
        == 200
    )
    original_login = client.post(
        "/api/v1/auth/login", json={"username": created["username"], "password": "cobalt"}
    ).json()["data"]
    promoted = client.patch(
        f"/api/v1/admin/users/{created['id']}",
        headers=headers,
        json={"role_ids": [privileged["id"]]},
    )
    assert promoted.status_code == 200 and promoted.json()["data"]["password_change_required"]
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer " + original_login["access_token"]}
        ).status_code
        == 401
    )
    login = client.post(
        "/api/v1/auth/login", json={"username": created["username"], "password": "cobalt"}
    ).json()["data"]
    assert login["authentication_state"] == "password_change_required"
    assert login["user"]["password_policy"]["min_length"] == 14


@pytest.mark.parametrize("field", ["new_password", "confirm_password", "current_password"])
@pytest.mark.parametrize(
    "value", [None, 123456, ["invalid"], {}], ids=["null", "number", "array", "object"]
)
def test_invalid_password_request_types_are_redacted(optional_authenticated, field, value):
    client, _, headers = optional_authenticated
    payload = {
        "current_password": "CorrectHorse!2345",
        "new_password": "zephyr",
        "confirm_password": "zephyr",
    }
    payload[field] = value
    response = client.post("/api/v1/auth/password", headers=headers, json=payload)
    assert response.status_code == 422
    assert "CorrectHorse" not in response.text and "zephyr" not in response.text
