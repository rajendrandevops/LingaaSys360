"""Read-only authorization probes in the existing guarded in-memory ASGI fixture.

No protected mutation succeeds: allowed actors hit nonexistent targets, duplicate
identities, reserved role names or invalid policy input. Real configuration and
production/PostgreSQL connections are prohibited by tests/conftest.py.
"""

import json
import os
import uuid
from pathlib import Path

import pytest
from auth_helpers import finish_fixture_mfa
from sqlalchemy import select

from app.core.security import hash_password
from app.domains.admin.router import DEFAULT_ROLES
from app.models.entities import Role, User


@pytest.mark.parametrize("role_name", list(DEFAULT_ROLES))
def test_default_role_guard_audit(authenticated, role_name):
    client, sessions, root = authenticated
    role_rows = client.get("/api/v1/admin/roles", headers=root).json()["data"]
    auditor = next(r for r in role_rows if r["name"] == "Auditor / Read Only")
    if role_name == "Super Admin":
        headers = root
    else:
        username = "ui06a-" + uuid.uuid4().hex[:10]
        with sessions() as db:
            role = db.scalar(select(Role).where(Role.name == role_name))
            db.add(
                User(
                    username=username,
                    display_name="Synthetic Role Probe",
                    password_hash=hash_password("Synthetic!RoleProbe5821"),
                    two_factor_required=True,
                    roles=[role],
                )
            )
            db.commit()
        login = client.post(
            "/api/v1/auth/login", json={"username": username, "password": "Synthetic!RoleProbe5821"}
        )
        verified = finish_fixture_mfa(client, login)
        headers = {"Authorization": "Bearer " + verified.json()["data"]["access_token"]}
    profile = client.get("/api/v1/auth/me", headers=headers).json()["data"]
    permissions = set(profile["permissions"])

    def can(*keys):
        return profile["is_super_admin"] or set(keys).issubset(permissions)

    absent = str(uuid.uuid4())
    probes = [
        ("view_users", "GET", "/admin/users", None, can("users:view"), 200),
        (
            "create_user",
            "POST",
            "/admin/users",
            {
                "username": "admin",
                "display_name": "Duplicate Synthetic",
                "temporary_password": "Synthetic!Duplicate5821",
                "role_ids": [auditor["id"]],
            },
            can("users:create", "users:administer"),
            409,
        ),
        (
            "edit_user",
            "PATCH",
            f"/admin/users/{absent}",
            {"display_name": "Synthetic Profile"},
            can("users:edit"),
            404,
        ),
        (
            "disable_user",
            "PATCH",
            f"/admin/users/{absent}",
            {"is_active": False},
            can("users:edit", "users:administer"),
            404,
        ),
        ("delete_user", "DELETE", f"/admin/users/{absent}", None, can("users:delete"), 404),
        (
            "reset_password",
            "POST",
            f"/admin/users/{absent}/reset-password",
            {
                "temporary_password": "Synthetic!Reset5821",
                "confirm_password": "Synthetic!Reset5821",
            },
            can("users:administer"),
            404,
        ),
        (
            "reset_mfa",
            "POST",
            f"/admin/users/{absent}/reset-2fa",
            None,
            can("users:administer"),
            404,
        ),
        (
            "disable_factor",
            "POST",
            f"/admin/users/{absent}/disable-2fa",
            None,
            can("users:administer"),
            404,
        ),
        (
            "force_password",
            "POST",
            f"/admin/users/{absent}/force-password-change",
            None,
            can("users:administer"),
            404,
        ),
        (
            "assign_departments",
            "PUT",
            f"/admin/users/{absent}/departments",
            {"department_ids": []},
            profile["is_super_admin"],
            404,
        ),
        (
            "create_role",
            "POST",
            "/admin/roles",
            {"name": "Administrator", "permission_keys": []},
            can("roles:create"),
            409,
        ),
        (
            "edit_role",
            "PUT",
            f"/governance/roles/{absent}",
            {"name": "Synthetic Role", "permission_keys": []},
            can("roles:edit"),
            404,
        ),
        ("delete_role", "DELETE", f"/governance/roles/{absent}", None, can("roles:delete"), 404),
        ("view_security", "GET", "/settings/security", None, can("security_settings:view"), 200),
        (
            "change_security",
            "PUT",
            "/settings/security",
            {"session_timeout_minutes": 1},
            can("security_settings:configure"),
            422,
        ),
    ]
    records = []
    with sessions() as db:
        before_users = [
            (str(u.id), u.is_active, u.deleted_at, u.display_name)
            for u in db.scalars(select(User)).all()
        ]
    for action, method, path, payload, allowed, allowed_status in probes:
        # 06B.2D containment supersedes the historical broad permission gates.
        if action in {
            "edit_user",
            "disable_user",
            "delete_user",
            "reset_password",
            "reset_mfa",
            "disable_factor",
            "force_password",
            "create_role",
            "edit_role",
            "delete_role",
        }:
            allowed = profile["is_super_admin"]
        kwargs = {"headers": headers}
        if payload is not None:
            kwargs["json"] = payload
        response = client.request(method, "/api/v1" + path, **kwargs)
        expected = allowed_status if allowed else 403
        assert response.status_code == expected, (role_name, action, response.status_code, expected)
        records.append(
            {
                "action": action,
                "permission_gate": bool(allowed),
                "status": response.status_code,
                "evidence": "read success"
                if method == "GET" and allowed
                else "permission denied"
                if not allowed
                else "authorized guard then non-mutating fixture refusal",
            }
        )
    with sessions() as db:
        after_users = [
            (str(u.id), u.is_active, u.deleted_at, u.display_name)
            for u in db.scalars(select(User)).all()
        ]
    assert before_users == after_users
    if destination := os.environ.get("UI06A_REPORT_DIR"):
        output = Path(destination).resolve()
        assert Path.cwd().resolve() not in output.parents
        output.mkdir(parents=True, exist_ok=True)
        name = role_name.replace(" / ", "_").replace(" ", "_")
        (output / (name + ".json")).write_text(
            json.dumps(
                {
                    "role": role_name,
                    "is_super_admin": profile["is_super_admin"],
                    "permissions": sorted(permissions),
                    "probes": records,
                    "unchanged_user_records": True,
                },
                indent=2,
            ),
            encoding="utf-8",
        )


def test_administer_without_edit_is_rejected_by_toggle_endpoint(authenticated):
    from app.models.entities import Permission

    client, sessions, _root = authenticated
    with sessions() as db:
        keys = {"users:view", "users:administer"}
        permissions = list(db.scalars(select(Permission).where(Permission.key.in_(keys))))
        role = Role(name="UI06A Administer Only", permissions=permissions)
        db.add(
            User(
                username="ui06a-administer-only",
                display_name="Synthetic Custom Actor",
                password_hash=hash_password("Synthetic!RoleProbe5821"),
                two_factor_required=True,
                roles=[role],
            )
        )
        db.commit()
    verified = finish_fixture_mfa(
        client,
        client.post(
            "/api/v1/auth/login",
            json={"username": "ui06a-administer-only", "password": "Synthetic!RoleProbe5821"},
        ),
    )
    headers = {"Authorization": "Bearer " + verified.json()["data"]["access_token"]}
    absent = str(uuid.uuid4())
    assert (
        client.patch(
            f"/api/v1/admin/users/{absent}", headers=headers, json={"is_active": False}
        ).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/admin/users/{absent}/reset-2fa", headers=headers).status_code == 403
    )
