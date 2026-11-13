"""New passwords use one policy; legacy login verification remains compatible."""

import pytest

from app.core.security import hash_password, password_policy_errors, verify_password
from app.models.entities import User

SHORT_PASSWORD = "Aa1!x"
VALID_16 = "Aa1!" + "x" * 12


@pytest.mark.parametrize("length", [14, 16, 32, 64, 128])
def test_valid_lengths_hash_without_truncation(length):
    password = "Aa1!" + "x" * (length - 4)
    assert password_policy_errors(password) == []
    encoded = hash_password(password)
    assert verify_password(password, encoded)
    assert not verify_password(password + "x", encoded)


@pytest.mark.parametrize(
    ("password", "expected"),
    [
        (SHORT_PASSWORD, "Use at least 14 characters."),
        ("a1!" + "x" * 13, "Include an uppercase ASCII letter"),
        ("A1!" + "X" * 13, "Include a lowercase ASCII letter"),
        ("Aa!" + "x" * 13, "Include an ASCII digit"),
        ("Aa1" + "x" * 13, "Include an ASCII punctuation mark"),
        ("x" * 16, "Include an uppercase ASCII letter"),
        ("Aa1" + "😀" * 13, "Include an ASCII punctuation mark"),
        ("Aa١!" + "x" * 12, "Include an ASCII digit"),
        ("Ａa1!" + "x" * 12, "Include an uppercase ASCII letter"),
        ("Aa1!" + "x" * 11 + "\ud800", "Password contains invalid Unicode text"),
    ],
)
def test_policy_rejects_each_missing_requirement(password, expected):
    assert expected in " ".join(password_policy_errors(password))


def test_unicode_length_and_ascii_special_are_exact():
    assert "Use at least 14 characters." in password_policy_errors("Aa1!😀é")
    unicode_password = "Aa1!" + "😀" * 12
    assert password_policy_errors(unicode_password) == []
    assert verify_password(unicode_password, hash_password(unicode_password))
    assert password_policy_errors("Aa1!" + "é" * 12) == []
    assert password_policy_errors("Aa1 " + "😀" * 12) == [
        "Include an ASCII punctuation mark (for example !, @, or #)."
    ]


def test_password_text_is_not_trimmed_or_normalized():
    with_space = VALID_16 + " "
    assert password_policy_errors(with_space) == []
    encoded = hash_password(with_space)
    assert verify_password(with_space, encoded)
    assert not verify_password(VALID_16, encoded)


def test_legacy_long_hash_verification_remains_untruncated():
    password = "Aa1!" + "x" * 4092
    assert password_policy_errors(password) == ["Use at most 128 characters."]
    encoded = hash_password(password)
    assert verify_password(password, encoded)
    assert not verify_password(password[:128], encoded)


def test_common_and_account_specific_passwords_are_rejected():
    assert "commonly used" in " ".join(password_policy_errors("Password123456!"))
    assert "username" in " ".join(
        password_policy_errors("PolicyOwner2026!", username="policyowner")
    )
    assert "display name" in " ".join(
        password_policy_errors("JaneSmith2026!Aa", display_name="Jane Smith")
    )
    assert "email name" in " ".join(
        password_policy_errors("contact2026!AaBb", email="contact@example.com")
    )
    assert "organization name" in " ".join(password_policy_errors("LingaaSys360!Aa1"))


def test_bootstrap_rejects_context_specific_password(api):
    client, _ = api
    password = "PolicyOwner2026!"
    response = client.post(
        "/api/v1/bootstrap",
        json={
            "username": "policyowner",
            "display_name": "Policy Owner",
            "password": password,
            "confirm_password": password,
        },
    )
    assert response.status_code == 422
    assert password not in response.text


@pytest.mark.parametrize("length", [5, 6, 13, 14, 16, 32, 64, 128, 129, 256])
def test_bootstrap_enforces_policy_without_echoing_password(api, length):
    client, _ = api
    password = "Aa1!" + "x" * max(0, length - 4)
    response = client.post(
        "/api/v1/bootstrap",
        json={
            "username": "policyowner",
            "display_name": "Policy Owner",
            "password": password,
            "confirm_password": password,
        },
    )
    assert response.status_code == (201 if 14 <= length <= 128 else 422)
    assert password not in response.text
    if 14 <= length <= 128:
        login = client.post(
            "/api/v1/auth/login",
            json={"username": "policyowner", "password": password},
        )
        assert login.status_code == 200


def test_bootstrap_confirmation_mismatch_is_redacted(api):
    client, _ = api
    response = client.post(
        "/api/v1/bootstrap",
        json={
            "username": "policyowner",
            "display_name": "Policy Owner",
            "password": VALID_16,
            "confirm_password": VALID_16 + "different",
        },
    )
    assert response.status_code == 422
    assert VALID_16 not in response.text


def test_legacy_password_login_and_new_policy_on_change(authenticated):
    client, session_factory, _ = authenticated
    legacy_password = "Old1!"
    with session_factory() as db:
        user = User(
            username="legacy-user",
            display_name="Legacy User",
            password_hash=hash_password(legacy_password),
        )
        db.add(user)
        db.commit()
    login = client.post(
        "/api/v1/auth/login",
        json={"username": "legacy-user", "password": legacy_password},
    )
    assert login.status_code == 200
    assert login.json()["data"]["authentication_state"] == "authenticated"
    headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
    rejected = client.post(
        "/api/v1/auth/password",
        headers=headers,
        json={
            "current_password": legacy_password,
            "new_password": SHORT_PASSWORD,
            "confirm_password": SHORT_PASSWORD,
        },
    )
    assert rejected.status_code == 422
    assert legacy_password not in rejected.text
    context_password = "LegacyUser2026!Aa"
    context_rejected = client.post(
        "/api/v1/auth/password",
        headers=headers,
        json={
            "current_password": legacy_password,
            "new_password": context_password,
            "confirm_password": context_password,
        },
    )
    assert context_rejected.status_code == 422
    assert context_password not in context_rejected.text
    changed = client.post(
        "/api/v1/auth/password",
        headers=headers,
        json={
            "current_password": legacy_password,
            "new_password": VALID_16,
            "confirm_password": VALID_16,
        },
    )
    assert changed.status_code == 200
    assert VALID_16 not in changed.text
    assert (
        client.post(
            "/api/v1/auth/login", json={"username": "legacy-user", "password": VALID_16}
        ).status_code
        == 200
    )


def test_admin_create_reset_and_required_change_use_new_policy(authenticated):
    client, _, headers = authenticated
    roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
    viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
    temporary = "Aa1!" + "x" * 60
    invalid_create = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "policyuser",
            "display_name": "Policy User",
            "email": "policyuser@example.com",
            "temporary_password": SHORT_PASSWORD,
            "role_ids": [viewer["id"]],
            "two_factor_required": False,
        },
    )
    assert invalid_create.status_code == 422
    assert SHORT_PASSWORD not in invalid_create.text
    context_password = "PolicyUser2026!Aa"
    context_create = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "policyuser",
            "display_name": "Policy User",
            "email": "policyuser@example.com",
            "temporary_password": context_password,
            "role_ids": [viewer["id"]],
            "two_factor_required": False,
        },
    )
    assert context_create.status_code == 422
    assert context_password not in context_create.text
    created = client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "policyuser",
            "display_name": "Policy User",
            "email": "policyuser@example.com",
            "temporary_password": temporary,
            "role_ids": [viewer["id"]],
            "two_factor_required": False,
        },
    )
    assert created.status_code == 201
    assert temporary not in created.text
    user_id = created.json()["data"]["id"]
    login = client.post(
        "/api/v1/auth/login", json={"username": "policyuser", "password": temporary}
    )
    assert login.json()["data"]["authentication_state"] == "password_change_required"
    pending_token = login.json()["data"]["pending_token"]
    rejected = client.post(
        "/api/v1/auth/challenge/password",
        json={
            "pending_token": pending_token,
            "new_password": SHORT_PASSWORD,
            "confirm_password": SHORT_PASSWORD,
        },
    )
    assert rejected.status_code == 422
    assert temporary not in rejected.text
    context_change = client.post(
        "/api/v1/auth/challenge/password",
        json={
            "pending_token": pending_token,
            "new_password": context_password,
            "confirm_password": context_password,
        },
    )
    assert context_change.status_code == 422
    assert context_password not in context_change.text
    changed = client.post(
        "/api/v1/auth/challenge/password",
        json={
            "pending_token": pending_token,
            "new_password": VALID_16,
            "confirm_password": VALID_16,
        },
    )
    assert changed.status_code == 200
    reset_password = "Zz9@" + "q" * 124
    mismatch = client.post(
        f"/api/v1/admin/users/{user_id}/reset-password",
        headers=headers,
        json={
            "temporary_password": reset_password,
            "confirm_password": reset_password + " ",
        },
    )
    assert mismatch.status_code == 422
    assert reset_password not in mismatch.text
    too_short = client.post(
        f"/api/v1/admin/users/{user_id}/reset-password",
        headers=headers,
        json={
            "temporary_password": SHORT_PASSWORD,
            "confirm_password": SHORT_PASSWORD,
        },
    )
    assert too_short.status_code == 422
    assert SHORT_PASSWORD not in too_short.text
    context_reset = client.post(
        f"/api/v1/admin/users/{user_id}/reset-password",
        headers=headers,
        json={
            "temporary_password": context_password,
            "confirm_password": context_password,
        },
    )
    assert context_reset.status_code == 422
    assert context_password not in context_reset.text
    reset = client.post(
        f"/api/v1/admin/users/{user_id}/reset-password",
        headers=headers,
        json={
            "temporary_password": reset_password,
            "confirm_password": reset_password,
            "force_change": True,
        },
    )
    assert reset.status_code == 200
    assert reset_password not in reset.text
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"username": "policyuser", "password": reset_password},
        ).json()["data"]["authentication_state"]
        == "password_change_required"
    )
