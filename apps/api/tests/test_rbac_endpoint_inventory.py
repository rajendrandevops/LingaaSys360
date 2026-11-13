"""Live ASGI containment tests and remaining out-of-scope characterizations.

Historical sensitive-operation successes are retained in external 06B.2C evidence.
Remaining successes labelled GAP deliberately prove the production-code contract
against real disposable targets. No permission dependency is mocked or overridden.
"""

import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from auth_helpers import finish_fixture_mfa
from fastapi import HTTPException
from sqlalchemy import select

from app.core.security import hash_password, hash_token
from app.domains.auth.webauthn_router import require_schema
from app.models.entities import (
    AdministrativeDelegation,
    AdministrativeDelegationDepartment,
    AuditLog,
    AuthSession,
    Department,
    OrganizationSecurityState,
    PendingAuthentication,
    Permission,
    Role,
    TotpEnrollment,
    User,
    UserDepartmentAssignment,
)

PASSWORD = "Synthetic!InventoryPass4926"


def record(case, current, target, **facts):
    """Only allowlisted, non-secret facts leave the transient test application."""
    if destination := os.environ.get("RBAC_06B2C_EVIDENCE"):
        path = Path(destination).resolve()
        assert not path.is_relative_to(Path.cwd().resolve())
        path.mkdir(parents=True, exist_ok=True)
        with (path / "live-cases.jsonl").open("a", encoding="utf-8") as output:
            output.write(
                json.dumps(
                    {"case": case, "current": current, "target": target, **facts}, sort_keys=True
                )
                + "\n"
            )


@pytest.fixture
def world(authenticated):
    client, sessions, root = authenticated
    with sessions() as db:
        a = Department(name="Inventory Department A", status="active")
        b = Department(name="Inventory Department B", status="active")
        ordinary = db.scalar(select(Role).where(Role.name == "Auditor / Read Only"))
        target = User(
            username="inventory-target",
            display_name="CrossScopeSyntheticTarget",
            email="inventory-target@example.com",
            password_hash=hash_password(PASSWORD),
            roles=[ordinary],
            two_factor_required=True,
            two_factor_method="totp",
        )
        db.add_all([a, b, target])
        db.flush()
        db.add(UserDepartmentAssignment(user_id=target.id, department_id=b.id))
        db.add(
            TotpEnrollment(
                user_id=target.id,
                secret_ciphertext=b"SYNTHETIC-NOT-A-TOTP-SECRET",
                verified_at=datetime.now(UTC),
            )
        )
        session = AuthSession(
            user_id=target.id,
            token_hash=hash_token("SYNTHETIC-UNUSED-TARGET-SESSION"),
            authentication_strength="mfa",
            security_generation=target.security_generation,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
        pending = PendingAuthentication(
            user_id=target.id,
            token_hash=hash_token("SYNTHETIC-UNUSED-PENDING"),
            security_generation=target.security_generation,
            required_action="second_factor",
            method="totp",
            expires_at=datetime.now(UTC) + timedelta(minutes=5),
        )
        db.add_all([session, pending])
        db.flush()
        ids = SimpleNamespace(
            target=target.id, a=a.id, b=b.id, session=session.id, pending=pending.id
        )
        db.commit()

    def actor(role_names, *, keys=None):
        with sessions() as db:
            roles = list(db.scalars(select(Role).where(Role.name.in_(role_names))))
            if keys is not None:
                permissions = list(db.scalars(select(Permission).where(Permission.key.in_(keys))))
                custom = Role(name="Inventory Custom " + uuid.uuid4().hex, permissions=permissions)
                db.add(custom)
                roles.append(custom)
            user = User(
                username="inventory-actor-" + uuid.uuid4().hex[:8],
                display_name="Synthetic Inventory Actor",
                password_hash=hash_password(PASSWORD),
                roles=roles,
                two_factor_required=True,
            )
            db.add(user)
            db.flush()
            db.add(UserDepartmentAssignment(user_id=user.id, department_id=ids.a))
            username, actor_id = user.username, user.id
            db.commit()
        login = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
        verified = finish_fixture_mfa(client, login)
        assert verified.status_code == 200
        headers = {"Authorization": "Bearer " + verified.json()["data"]["access_token"]}
        return actor_id, headers

    return SimpleNamespace(client=client, sessions=sessions, root=root, ids=ids, actor=actor)


SENSITIVE = [
    ("delete", "DELETE", "", None, 204, "user.deleted"),
    (
        "password",
        "POST",
        "/reset-password",
        {"temporary_password": PASSWORD, "confirm_password": PASSWORD},
        200,
        "user.password_reset",
    ),
    ("mfa_reset", "POST", "/reset-2fa", None, 204, "user.two_factor_reset"),
    ("factor_remove", "POST", "/disable-2fa", None, 204, "user.two_factor_disabled"),
    ("force_change", "POST", "/force-password-change", None, 204, "user.password_change_forced"),
    ("disable", "PATCH", "", {"is_active": False}, 200, "user.updated"),
]


@pytest.mark.parametrize("role", ["Administrator", "Security Administrator"])
@pytest.mark.parametrize("action,method,suffix,payload,status,audit", SENSITIVE)
def test_live_containment_broad_role_sensitive_cross_scope_without_delegation(
    world, role, action, method, suffix, payload, status, audit
):
    _, headers = world.actor([role])
    response = world.client.request(
        method, f"/api/v1/admin/users/{world.ids.target}{suffix}", headers=headers, json=payload
    )
    assert response.status_code == 403
    with world.sessions() as db:
        target = db.get(User, world.ids.target)
        assert target.deleted_at is None and target.is_active and target.security_generation == 0
        assert target.two_factor_required and target.two_factor_method == "totp"
        assert db.get(AuthSession, world.ids.session).revoked_at is None
        assert db.get(PendingAuthentication, world.ids.pending).consumed_at is None
        assert db.scalar(select(AuditLog.id).where(AuditLog.action == audit)) is None
    record(f"{role}:{action}", "contained_live", "deny", before_http_status=status, http_status=403)


@pytest.mark.parametrize("route", ["/admin/users", "/admin/users/directory"])
@pytest.mark.parametrize("role", ["Administrator", "Security Administrator", "Auditor / Read Only"])
def test_live_gap_user_list_and_count_unscoped(world, role, route):
    _, headers = world.actor([role])
    response = world.client.get("/api/v1" + route, headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]
    rows = data["items"] if isinstance(data, dict) else data
    assert str(world.ids.target) in {r["id"] for r in rows}
    if isinstance(data, dict):
        found = world.client.get(
            "/api/v1/admin/users/directory?q=CrossScopeSyntheticTarget", headers=headers
        ).json()["data"]
        assert found["total"] == 1 and found["items"][0]["id"] == str(world.ids.target)
    record(f"{role}:{route}", "GAP_unscoped_read", "approved_read_scope_required")


@pytest.mark.parametrize(
    "method,suffix,payload,status", [(x[1], x[2], x[3], x[4]) for x in SENSITIVE]
)
def test_live_auditor_mutation_denied(world, method, suffix, payload, status):
    _, headers = world.actor(["Auditor / Read Only"])
    response = world.client.request(
        method, f"/api/v1/admin/users/{world.ids.target}{suffix}", headers=headers, json=payload
    )
    assert response.status_code == 403
    with world.sessions() as db:
        target = db.get(User, world.ids.target)
        assert target.deleted_at is None and target.is_active and target.security_generation == 0
    record(f"Auditor:{method}:{suffix}", "enforced_live", "deny", http_status=403)


def test_live_department_manager_data_scope_and_users_gate(world):
    _, headers = world.actor(["Department Manager"])
    assert (
        world.client.get(f"/api/v1/departments/{world.ids.a}", headers=headers).status_code == 200
    )
    assert (
        world.client.get(f"/api/v1/departments/{world.ids.b}", headers=headers).status_code == 404
    )
    assert world.client.get("/api/v1/admin/users", headers=headers).status_code == 403
    assert (
        world.client.patch(
            f"/api/v1/admin/users/{world.ids.target}", headers=headers, json={"display_name": "No"}
        ).status_code
        == 403
    )
    record("DepartmentManager:cross_scope", "enforced_live_data_scope_and_users_permission", "deny")


def test_live_containment_mixed_custom_union_cannot_edit_privileged_target_identity(world):
    _, headers = world.actor(["Department Manager"], keys={"users:edit"})
    with world.sessions() as db:
        target = db.get(User, world.ids.target)
        target.roles = [db.scalar(select(Role).where(Role.name == "Security Administrator"))]
        db.commit()
    response = world.client.patch(
        f"/api/v1/admin/users/{world.ids.target}",
        headers=headers,
        json={"display_name": "Changed privileged target", "email": "changed@example.com"},
    )
    assert response.status_code == 403
    record(
        "mixed_custom:privileged_identity_patch",
        "contained_live",
        "deny_peer_and_identity_change",
    )


def test_live_containment_administrator_cannot_redelegate_administrator_role(world):
    _, headers = world.actor(["Administrator"])
    with world.sessions() as db:
        role_id = db.scalar(select(Role.id).where(Role.name == "Administrator"))
    response = world.client.patch(
        f"/api/v1/admin/users/{world.ids.target}",
        headers=headers,
        json={"role_ids": [str(role_id)]},
    )
    assert response.status_code == 403
    with world.sessions() as db:
        target = db.get(User, world.ids.target)
        assert [r.name for r in target.roles] == ["Auditor / Read Only"]
        assert target.security_generation == 0
    record(
        "Administrator:assign_privileged_owned_role",
        "contained_live",
        "approved_business_roles_only",
    )


def test_live_containment_administrator_cannot_reset_security_administrator_password(world):
    _, headers = world.actor(["Administrator"])
    with world.sessions() as db:
        target = db.get(User, world.ids.target)
        target.roles = [db.scalar(select(Role).where(Role.name == "Security Administrator"))]
        db.commit()
    response = world.client.post(
        f"/api/v1/admin/users/{world.ids.target}/reset-password",
        headers=headers,
        json={"temporary_password": PASSWORD, "confirm_password": PASSWORD},
    )
    assert response.status_code == 403
    record("Administrator:privileged_peer_password_reset", "contained_live", "deny_privileged_peer")


@pytest.mark.parametrize("action", ["profile", "disable", "reset", "delete", "roles"])
def test_live_root_target_protected_from_administrator(world, action):
    _, headers = world.actor(["Administrator"])
    with world.sessions() as db:
        root_id = db.scalar(select(User.id).where(User.is_super_admin.is_(True)))
    method, suffix, payload = {
        "profile": ("PATCH", "", {"display_name": "No root edit"}),
        "disable": ("PATCH", "", {"is_active": False}),
        "reset": ("POST", "/reset-2fa", None),
        "delete": ("DELETE", "", None),
        "roles": ("PATCH", "", {"role_ids": []}),
    }[action]
    assert (
        world.client.request(
            method, f"/api/v1/admin/users/{root_id}{suffix}", headers=headers, json=payload
        ).status_code
        == 403
    )
    record(f"root_protection:{action}", "enforced_live", "deny", http_status=403)


@pytest.mark.parametrize(
    "state,expected",
    [("old_mfa", 403), ("password_only", 403), ("generation", 401), ("revoked", 401)],
)
def test_live_session_and_freshness_guards(world, state, expected):
    actor_id, headers = world.actor(["Administrator"])
    with world.sessions() as db:
        session = db.scalar(select(AuthSession).where(AuthSession.user_id == actor_id))
        if state == "old_mfa":
            session.created_at = datetime.now(UTC) - timedelta(seconds=301)
        elif state == "password_only":
            # Preserve a valid password-only session for an ordinary optional-MFA account.
            actor = db.get(User, actor_id)
            actor.two_factor_required = False
            actor.two_factor_method = None
            db.scalar(
                select(TotpEnrollment).where(TotpEnrollment.user_id == actor_id)
            ).disabled_at = datetime.now(UTC)
            session.authentication_strength = "password"
        elif state == "generation":
            db.get(User, actor_id).security_generation += 1
        else:
            session.revoked_at = datetime.now(UTC)
        db.commit()
    response = world.client.post(
        f"/api/v1/admin/users/{world.ids.target}/reset-2fa", headers=headers
    )
    assert response.status_code == expected
    record(f"session:{state}", "enforced_live", "deny", http_status=expected)


def test_live_generic_patch_security_fields_need_administer(world):
    _, headers = world.actor([], keys={"users:edit"})
    response = world.client.patch(
        f"/api/v1/admin/users/{world.ids.target}",
        headers=headers,
        json={"display_name": "Do not partially apply", "two_factor_required": False},
    )
    assert response.status_code == 403
    with world.sessions() as db:
        assert db.get(User, world.ids.target).display_name == "CrossScopeSyntheticTarget"
    record("PATCH:edit_only_mixed_security", "enforced_live", "deny")


def test_live_containment_broad_administrator_mixed_patch_preserves_mfa_policy(world):
    _, headers = world.actor(["Administrator"])
    response = world.client.patch(
        f"/api/v1/admin/users/{world.ids.target}",
        headers=headers,
        json={"display_name": "Mixed patch accepted", "two_factor_required": False},
    )
    assert response.status_code == 403
    with world.sessions() as db:
        assert db.get(User, world.ids.target).two_factor_required
        assert db.get(User, world.ids.target).display_name == "CrossScopeSyntheticTarget"
    record("PATCH:Administrator_mixed_security", "contained_live", "deny_mfa_policy_change")


def test_live_alias_permissions_expand_but_administer_is_not_granular(world):
    actor_id, headers = world.actor([], keys={"devices:write", "users:administer"})
    permissions = set(
        world.client.get("/api/v1/auth/me", headers=headers).json()["data"]["permissions"]
    )
    assert {"devices:write", "devices:edit", "agents:configure"} <= permissions
    assert "users:reset_mfa" not in permissions
    assert (
        world.client.post(
            f"/api/v1/admin/users/{world.ids.target}/reset-2fa", headers=headers
        ).status_code
        == 403
    )
    record(
        "legacy:administer_without_granular_recovery",
        "contained_live",
        "deny_without_exact_capability_and_approval",
    )


@pytest.mark.parametrize("path", ["/api/v1/admin/roles", "/api/v1/governance/roles"])
def test_live_containment_security_administrator_shared_role_creation(world, path):
    _, headers = world.actor(["Security Administrator"])
    response = world.client.post(
        path,
        headers=headers,
        json={"name": "Synthetic delegated security", "permission_keys": ["users:administer"]},
    )
    assert response.status_code == 403
    record(path, "contained_live", "root_only_shared_role_mutation")


def test_future_migration_revision_rejected_by_live_passkey_schema_allowlist():
    # White-box production helper with a fake non-SQLite connection; no SQL engine.
    db = SimpleNamespace(
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
        execute=lambda statement: SimpleNamespace(scalar_one_or_none=lambda: "f4a83b29d610"),
    )
    with pytest.raises(HTTPException) as error:
        require_schema(db=db)
    assert error.value.status_code == 503
    record(
        "passkey_schema_future_revision",
        "source_helper_rejects_f4",
        "review_compatibility_before_live_migration",
    )


def test_live_gap_create_has_no_administrative_scope_or_department_input(world):
    _, headers = world.actor(["Administrator"])
    with world.sessions() as db:
        permission = db.scalar(select(Permission).where(Permission.key == "employees:view"))
        role = Role(name="Inventory Business Role", permissions=[permission])
        db.add(role)
        db.flush()
        role_id = role.id
        db.commit()
    response = world.client.post(
        "/api/v1/admin/users",
        headers=headers,
        json={
            "username": "inventory-created",
            "display_name": "Created Directory Account",
            "temporary_password": PASSWORD,
            "role_ids": [str(role_id)],
        },
    )
    assert response.status_code == 201
    with world.sessions() as db:
        created = db.scalar(select(User).where(User.username == "inventory-created"))
        assert not list(
            db.scalars(
                select(UserDepartmentAssignment).where(
                    UserDepartmentAssignment.user_id == created.id
                )
            )
        )
        assert not list(db.scalars(select(AdministrativeDelegation)))
    record(
        "Administrator:create_without_scope",
        "GAP_live_success",
        "explicit_complete_proposed_scope_required",
    )


@pytest.mark.parametrize("state", ["expired", "revoked"])
def test_live_containment_expired_or_revoked_grants_do_not_gate_patch(world, state):
    actor_id, headers = world.actor(["Administrator"])
    with world.sessions() as db:
        root_id = db.scalar(select(User.id).where(User.is_super_admin.is_(True)))
        org = OrganizationSecurityState(
            organization_id=uuid.uuid4(), policy_revision="synthetic-only", registry_digest="a" * 64
        )
        db.add(org)
        db.flush()
        now = datetime.now(UTC)
        grant = AdministrativeDelegation(
            organization_id=org.organization_id,
            subject_user_id=actor_id,
            capability="users:edit",
            granted_by_user_id=root_id,
            created_at=now - timedelta(days=2),
            valid_from=now - timedelta(days=2),
            expires_at=now - timedelta(days=1) if state == "expired" else now + timedelta(days=1),
            version=1,
            request_id=uuid.uuid4(),
            departments=[
                AdministrativeDelegationDepartment(
                    organization_id=org.organization_id, department_id=world.ids.b
                )
            ],
        )
        db.add(grant)
        db.flush()
        if state == "revoked":
            grant.revoked_at = now
            grant.revoked_by_user_id = root_id
            grant.revocation_reason_code = "root_revoked"
            grant.version = 2
        db.commit()
    response = world.client.patch(
        f"/api/v1/admin/users/{world.ids.target}",
        headers=headers,
        json={"display_name": "Inactive grant ignored"},
    )
    assert response.status_code == 403
    record(
        f"delegation:{state}",
        "contained_live",
        "deny_without_valid_complete_witness",
    )
