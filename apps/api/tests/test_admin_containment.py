"""Real ASGI containment regressions; synthetic in-memory records only."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, select
from test_rbac_endpoint_inventory import SENSITIVE
from test_rbac_endpoint_inventory import world as world

from app.models.entities import AuditLog, AuthSession, PendingAuthentication, Role, User


@pytest.mark.parametrize("action,method,suffix,payload,status,audit", SENSITIVE)
def test_root_sensitive_operations_keep_audit_and_invalidation(
    world, action, method, suffix, payload, status, audit
):
    response = world.client.request(
        method,
        f"/api/v1/admin/users/{world.ids.target}{suffix}",
        headers=world.root,
        json=payload,
    )
    assert response.status_code == status
    with world.sessions() as db:
        target = db.get(User, world.ids.target)
        assert db.get(AuthSession, world.ids.session).revoked_at is not None
        assert db.get(PendingAuthentication, world.ids.pending).consumed_at is not None
        assert db.scalar(select(AuditLog.id).where(AuditLog.action == audit)) is not None
        if action == "delete":
            assert target.deleted_at is not None and not target.is_active and not target.roles
        else:
            assert target.security_generation > 0
        if action in {"mfa_reset", "factor_remove"}:
            assert target.two_factor_method is None and target.two_factor_required


@pytest.mark.parametrize("role", ["Administrator", "Security Administrator"])
@pytest.mark.parametrize(
    "payload",
    [
        {"display_name": "Denied display"},
        {"email": "denied@example.com"},
        {"role_ids": []},
        {"is_active": False},
        {"is_active": True},
        {"two_factor_required": False},
        {"password_never_expires": True},
        {"display_name": "No partial write", "email": "mixed@example.com"},
        {"display_name": "No partial write", "two_factor_required": False, "role_ids": []},
    ],
)
def test_all_admin_patch_fields_fail_closed_without_scope(world, role, payload):
    _, headers = world.actor([role])
    with world.sessions() as db:
        target = db.get(User, world.ids.target)
        before = (
            target.display_name,
            target.email,
            target.is_active,
            target.two_factor_required,
            target.password_never_expires,
            target.security_generation,
            tuple(r.id for r in target.roles),
        )
    response = world.client.patch(
        f"/api/v1/admin/users/{world.ids.target}", headers=headers, json=payload
    )
    assert response.status_code == 403
    with world.sessions() as db:
        target = db.get(User, world.ids.target)
        after = (
            target.display_name,
            target.email,
            target.is_active,
            target.two_factor_required,
            target.password_never_expires,
            target.security_generation,
            tuple(r.id for r in target.roles),
        )
        assert after == before
        assert db.get(AuthSession, world.ids.session).revoked_at is None
        assert db.get(PendingAuthentication, world.ids.pending).consumed_at is None
        assert db.scalar(select(AuditLog.id).where(AuditLog.action == "user.updated")) is None


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_security_administrator_cannot_mutate_existing_shared_role(world, method):
    _, headers = world.actor(["Security Administrator", "Administrator"])
    with world.sessions() as db:
        role = Role(name="Containment Custom", permissions=[])
        db.add(role)
        db.flush()
        identity = role.id
        db.commit()
    response = world.client.request(
        method,
        f"/api/v1/governance/roles/{identity}",
        headers=headers,
        json={"name": "Forbidden rename", "permission_keys": ["users:administer"]}
        if method == "PUT"
        else None,
    )
    assert response.status_code == 403
    with world.sessions() as db:
        role = db.get(Role, identity)
        assert role.name == "Containment Custom" and not role.permissions
        assert (
            db.scalar(
                select(AuditLog.id).where(AuditLog.action.in_(["role.updated", "role.deleted"]))
            )
            is None
        )


@pytest.mark.parametrize("router", ["admin", "governance"])
def test_root_shared_role_create_update_delete(world, router):
    created = world.client.post(
        f"/api/v1/{router}/roles",
        headers=world.root,
        json={"name": "Containment Root Role", "permission_keys": ["users:view"]},
    )
    assert created.status_code == 201
    identity = created.json()["data"]["id"]
    assert (
        world.client.put(
            f"/api/v1/governance/roles/{identity}",
            headers=world.root,
            json={"name": "Containment Root Edited", "permission_keys": []},
        ).status_code
        == 200
    )
    assert (
        world.client.delete(f"/api/v1/governance/roles/{identity}", headers=world.root).status_code
        == 204
    )
    with world.sessions() as db:
        for action in ["role.created", "role.updated", "role.deleted"]:
            assert db.scalar(select(AuditLog.id).where(AuditLog.action == action)) is not None


@pytest.mark.parametrize("action,method,suffix,payload,status,audit", SENSITIVE)
def test_root_managed_api_still_rejects_root_and_self_targets(
    world, action, method, suffix, payload, status, audit
):
    with world.sessions() as db:
        identity = db.scalar(select(User.id).where(User.is_super_admin.is_(True)))
    assert (
        world.client.request(
            method, f"/api/v1/admin/users/{identity}{suffix}", headers=world.root, json=payload
        ).status_code
        == 409
    )


def test_root_still_needs_recent_mfa(world):
    with world.sessions() as db:
        identity = db.scalar(select(User.id).where(User.is_super_admin.is_(True)))
        session = db.scalar(select(AuthSession).where(AuthSession.user_id == identity))
        session.created_at = datetime.now(UTC) - timedelta(seconds=301)
        db.commit()
    assert (
        world.client.delete(
            f"/api/v1/admin/users/{world.ids.target}", headers=world.root
        ).status_code
        == 403
    )
    with world.sessions() as db:
        assert db.get(User, world.ids.target).deleted_at is None


def test_root_role_assignment_retains_invalidation(world):
    with world.sessions() as db:
        role_id = db.scalar(select(Role.id).where(Role.name == "Department Manager"))
    assert (
        world.client.patch(
            f"/api/v1/admin/users/{world.ids.target}",
            headers=world.root,
            json={"role_ids": [str(role_id)]},
        ).status_code
        == 200
    )
    with world.sessions() as db:
        target = db.get(User, world.ids.target)
        assert [r.id for r in target.roles] == [role_id]
        assert target.security_generation > 0
        assert db.get(AuthSession, world.ids.session).revoked_at is not None
        assert db.get(PendingAuthentication, world.ids.pending).consumed_at is not None


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_absent_admin_role_mutation_alternatives_remain_absent(world, method):
    _, headers = world.actor(["Security Administrator"])
    for actor_headers in [headers, world.root]:
        assert world.client.request(
            method,
            f"/api/v1/admin/roles/{world.ids.target}",
            headers=actor_headers,
            json={"name": "No alternate handler", "permission_keys": []}
            if method == "PUT"
            else None,
        ).status_code in {404, 405}


def test_role_label_cannot_supply_root_authority(world):
    identity, headers = world.actor(["Super Admin", "Administrator", "Security Administrator"])
    with world.sessions() as db:
        assert not db.get(User, identity).is_super_admin
    assert (
        world.client.post(
            f"/api/v1/admin/users/{world.ids.target}/reset-2fa", headers=headers
        ).status_code
        == 403
    )
    assert (
        world.client.post(
            "/api/v1/admin/roles",
            headers=headers,
            json={"name": "Forged root", "permission_keys": []},
        ).status_code
        == 403
    )


def test_non_root_safe_self_profile_remains_available(world):
    identity, headers = world.actor(["Administrator"])
    with world.sessions() as db:
        username = db.get(User, identity).username
    assert (
        world.client.patch(
            f"/api/v1/admin/users/{identity}",
            headers=headers,
            json={"display_name": "Not through administrative route"},
        ).status_code
        == 403
    )
    assert (
        world.client.patch(
            "/api/v1/auth/profile",
            headers=headers,
            json={"username": username, "display_name": "Safe self display"},
        ).status_code
        == 200
    )
    assert (
        world.client.patch(
            "/api/v1/auth/profile",
            headers=headers,
            json={"username": username, "display_name": "No escalation", "is_super_admin": True},
        ).status_code
        == 422
    )
    with world.sessions() as db:
        actor = db.get(User, identity)
        assert actor.display_name == "Safe self display" and not actor.is_super_admin


@pytest.mark.parametrize(
    "payload",
    [
        {"display_name": "Root profile", "email": "root-edited@example.com"},
        {"two_factor_required": False, "password_never_expires": True},
        {"is_active": True},
    ],
)
def test_root_patch_fields_continue_working(world, payload):
    assert (
        world.client.patch(
            f"/api/v1/admin/users/{world.ids.target}", headers=world.root, json=payload
        ).status_code
        == 200
    )
    with world.sessions() as db:
        target = db.get(User, world.ids.target)
        for key, value in payload.items():
            assert getattr(target, key) == value
        assert db.scalar(select(AuditLog.id).where(AuditLog.action == "user.updated"))


def test_current_server_root_flag_and_no_delegation_table_dependency(world):
    statements = []
    with world.sessions() as db:
        engine = db.get_bind()
        identity = db.scalar(select(User.id).where(User.is_super_admin.is_(True)))
        db.get(User, identity).is_super_admin = False
        db.commit()

    def observe(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement.lower())

    event.listen(engine, "before_cursor_execute", observe)
    try:
        assert (
            world.client.delete(
                f"/api/v1/admin/users/{world.ids.target}", headers=world.root
            ).status_code
            == 403
        )
    finally:
        event.remove(engine, "before_cursor_execute", observe)
    assert statements
    assert not any(
        table in statement
        for statement in statements
        for table in [
            "organization_security_states",
            "administrative_delegations",
            "administrative_delegation_departments",
        ]
    )
