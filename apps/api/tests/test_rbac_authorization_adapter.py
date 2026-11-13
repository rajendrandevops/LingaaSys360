"""Synthetic ORM adapter tests; conftest forbids non-memory database connections."""

import ast
import sys
import uuid
from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from sqlalchemy import event, update

from app.domains.admin.authorization import LEGACY_ALIASES, RoleGrant
from app.domains.admin.authorization_adapter import (
    AuthenticatedState,
    Intent,
    RecoveryEvidence,
    ReviewedRegistry,
    ScopeEvidence,
    authorize,
)
from app.models.entities import (
    AuthSession,
    Department,
    Permission,
    Role,
    User,
    UserDepartmentAssignment,
)

NOW = datetime(2030, 1, 1, tzinfo=UTC)
DECISION_COUNTS = {"allowed": 0, "denied": 0}


def uid(value):
    return uuid.uuid5(uuid.NAMESPACE_URL, "offline-adapter/" + value)


BUSINESS = frozenset({"employees:view", "devices:view"})
ADMIN = BUSINESS | frozenset(
    {
        "users:view",
        "users:edit",
        "users:create",
        "users:disable",
        "users:assign_roles",
        "users:assign_departments",
    }
)


class SyntheticAuthority:
    """Test-only evidence source; no production provider is installed."""

    def __init__(self, scope, recovery=None):
        self.scope = scope
        self.approval = recovery

    def administrative_scope(self, actor_id):
        return self.scope

    def recovery(self, actor_id, target_id, action):
        return self.approval


@pytest.fixture
def fixture(api):
    _, sessions = api
    with sessions() as db:
        permissions = {}
        roles = {}
        role_keys = {
            "root": frozenset(),
            "admin": ADMIN,
            "business": BUSINESS,
            "custom": frozenset(),
            "security": BUSINESS | frozenset({"users:view", "security_settings:configure"}),
        }

        def permission(key):
            if key not in permissions:
                permissions[key] = Permission(
                    id=uid("permission/" + key), key=key, description="Synthetic permission"
                )
                db.add(permissions[key])
            return permissions[key]

        for label, keys in role_keys.items():
            roles[label] = Role(
                id=uid("role/" + label),
                name="Synthetic " + label,
                permissions=[permission(key) for key in sorted(keys)],
            )
            db.add(roles[label])
        users = {}
        for label, role, root, generation in (
            ("root", "root", True, 1),
            ("actor", "admin", False, 2),
            ("target", "business", False, 3),
        ):
            users[label] = User(
                id=uid("user/" + label),
                username="synthetic-" + label,
                display_name="Synthetic fixture",
                password_hash="not-a-real-password-hash",
                is_super_admin=root,
                is_active=True,
                security_generation=generation,
                roles=[roles[role]],
            )
            db.add(users[label])
        departments = {
            label: Department(
                id=uid("department/" + label), name="Synthetic " + label, status="active"
            )
            for label in ("a", "b", "c")
        }
        db.add_all(departments.values())
        db.flush()
        for label in ("actor", "target"):
            db.add(
                UserDepartmentAssignment(user_id=users[label].id, department_id=departments["a"].id)
            )
        sessions_by_user = {}
        for label in ("actor", "root"):
            sessions_by_user[label] = AuthSession(
                id=uid("session/" + label),
                user_id=users[label].id,
                token_hash="synthetic-not-a-session-token-" + label,
                security_generation=users[label].security_generation,
                authentication_strength="mfa",
                created_at=NOW - timedelta(seconds=30),
                last_activity_at=NOW - timedelta(seconds=10),
                expires_at=NOW + timedelta(minutes=1),
            )
            db.add(sessions_by_user[label])
        db.commit()

        def pin():
            # Explicit synthetic review, NOT a production auto-trust mechanism.
            return ReviewedRegistry(
                tuple(
                    RoleGrant(str(role.id), frozenset(item.key for item in role.permissions))
                    for role in roles.values()
                ),
                frozenset(str(roles[key].id) for key in ("root", "admin", "security")),
                frozenset(str(roles[key].id) for key in ("business", "custom")),
                frozenset({str(roles["root"].id)}),
            )

        state = AuthenticatedState(
            str(users["actor"].id), str(sessions_by_user["actor"].id), 2, NOW
        )
        scope = ScopeEvidence(
            state.actor_id,
            2,
            frozenset({str(departments["a"].id)}),
            NOW,
            NOW + timedelta(minutes=1),
        )
        value = SimpleNamespace(
            db=db,
            roles=roles,
            users=users,
            departments=departments,
            sessions=sessions_by_user,
            pin=pin,
            registry=pin(),
            state=state,
            scope=scope,
            permission=permission,
        )
        yield value


def call(fixture, *, action="user.disable", actor=None, registry=None, authority=True, **kwargs):
    target_id = (
        str(fixture.users["target"].id)
        if action.startswith("user.") and action != "user.create"
        else None
    )
    intent = Intent(action, target_id=target_id, **kwargs)
    source = SyntheticAuthority(fixture.scope) if authority is True else authority
    return authorize(
        fixture.db,
        actor or fixture.state,
        registry or fixture.registry,
        intent,
        now=NOW,
        authority=source,
    )


def expect(result, allowed, reason):
    assert result.decision.allowed is allowed
    assert result.decision.reason == reason
    DECISION_COUNTS["allowed" if allowed else "denied"] += 1
    if not allowed:
        assert result.request is None and result.policy is None


@pytest.mark.parametrize(
    "action,extra",
    [
        ("user.view", {}),
        ("user.disable", {}),
        ("user.enable", {}),
        ("user.edit_profile", {"fields": frozenset({"display_name"})}),
        ("user.assign_roles", {"role_ids": frozenset({str(uid("role/business"))})}),
        ("user.assign_departments", {"new_departments": frozenset({str(uid("department/a"))})}),
        (
            "user.create",
            {
                "new_departments": frozenset({str(uid("department/a"))}),
                "role_ids": frozenset({str(uid("role/business"))}),
            },
        ),
    ],
)
def test_explicit_scope_routine_operations(fixture, action, extra):
    result = call(fixture, action=action, **extra)
    expect(result, True, "allowed")
    assert result.request.actor.permissions == ADMIN
    assert not result.request.actor.is_root


def test_root_derived_from_database(fixture):
    state = AuthenticatedState(
        str(fixture.users["root"].id), str(fixture.sessions["root"].id), 1, NOW
    )
    result = call(fixture, actor=state, authority=None)
    expect(result, True, "allowed")
    assert result.request.actor.is_root
    assert result.request.actor.administrative_scope is None
    assert str(fixture.roles["root"].id) in result.policy.immutable_role_ids


def test_actor_claim_cannot_switch_session_identity(fixture):
    state = replace(fixture.state, actor_id=str(fixture.users["root"].id), security_generation=1)
    expect(call(fixture, actor=state), False, "session_mismatch")


@pytest.mark.parametrize(
    "source,reason",
    [
        (None, "administrative_scope_unavailable"),
        ("empty", "outside_administrative_scope"),
        ("wrong", "stale_scope_evidence"),
        ("expired", "stale_scope_evidence"),
        ("old", "stale_scope_evidence"),
    ],
)
def test_no_scope_fallback(fixture, source, reason):
    evidence = fixture.scope
    if source == "empty":
        evidence = replace(evidence, departments=frozenset())
    if source == "wrong":
        evidence = replace(evidence, actor_id=str(fixture.users["target"].id))
    if source == "expired":
        evidence = replace(evidence, expires_at=NOW)
    if source == "old":
        evidence = replace(evidence, observed_at=NOW - timedelta(seconds=6))
    expect(
        call(fixture, authority=None if source is None else SyntheticAuthority(evidence)),
        False,
        reason,
    )


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"validated_at": NOW - timedelta(seconds=6)}, "stale_authentication_snapshot"),
        ({"validated_at": NOW + timedelta(seconds=1)}, "stale_authentication_snapshot"),
        ({"security_generation": 1}, "stale_security_generation"),
    ],
)
def test_stale_authentication(fixture, change, reason):
    expect(call(fixture, actor=replace(fixture.state, **change)), False, reason)


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("security_generation", 5, "stale_security_generation"),
        ("is_active", False, "actor_unavailable"),
        ("deleted_at", NOW, "actor_unavailable"),
        ("password_change_required", True, "actor_security_incomplete"),
    ],
)
def test_current_user_state_overrides_cached_model(fixture, field, value, reason):
    fixture.db.execute(
        update(User).where(User.id == fixture.users["actor"].id).values(**{field: value}),
        execution_options={"synchronize_session": False},
    )
    fixture.db.commit()
    expect(call(fixture), False, reason)


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("revoked_at", NOW, "session_unavailable"),
        ("expires_at", NOW, "session_unavailable"),
        ("security_generation", 0, "stale_security_generation"),
        ("created_at", NOW + timedelta(seconds=1), "session_unavailable"),
        ("verification_attempt_count", 5, "session_unavailable"),
        ("authentication_strength", "legacy", "session_unavailable"),
        ("authentication_strength", "password", "recent_mfa_required"),
        ("created_at", NOW - timedelta(seconds=301), "recent_mfa_required"),
    ],
)
def test_session_evidence(fixture, field, value, reason):
    setattr(fixture.sessions["actor"], field, value)
    fixture.db.commit()
    expect(call(fixture), False, reason)


@pytest.mark.parametrize(
    "kind,reason",
    [
        ("root", "protected_root"),
        ("peer", "protected_peer"),
        ("custom", "protected_peer"),
        ("incomparable", "incomparable_privileges"),
    ],
)
def test_target_permissions_resolved_completely(fixture, kind, reason):
    target = fixture.users["target"]
    if kind == "root":
        target.is_super_admin = True
    if kind == "peer":
        target.roles.append(fixture.roles["admin"])
    if kind == "custom":
        fixture.roles["custom"].permissions = [fixture.permission("users:reset_mfa")]
        target.roles.append(fixture.roles["custom"])
    if kind == "incomparable":
        fixture.roles["custom"].permissions = [fixture.permission("security_settings:view")]
        target.roles.append(fixture.roles["custom"])
    fixture.db.commit()
    expect(call(fixture, registry=fixture.pin()), False, reason)


def test_role_label_is_not_root_authority(fixture):
    fixture.roles["admin"].name = "Super Admin"
    fixture.db.commit()
    result = call(fixture)
    expect(result, True, "allowed")
    assert not result.request.actor.is_root


def test_self_administration(fixture):
    value = Intent("user.disable", target_id=fixture.state.actor_id)
    result = authorize(
        fixture.db,
        fixture.state,
        fixture.registry,
        value,
        now=NOW,
        authority=SyntheticAuthority(fixture.scope),
    )
    expect(result, False, "self_administration")


def test_complete_cross_department_target(fixture):
    fixture.db.add(
        UserDepartmentAssignment(
            user_id=fixture.users["target"].id, department_id=fixture.departments["b"].id
        )
    )
    fixture.db.commit()
    expect(call(fixture), False, "outside_administrative_scope")
    expect(
        call(fixture, action="user.assign_departments", new_departments=fixture.scope.departments),
        False,
        "outside_administrative_scope",
    )


def test_non_delegable_role_from_database(fixture):
    expect(
        call(
            fixture,
            action="user.assign_roles",
            role_ids=frozenset({str(fixture.roles["admin"].id)}),
        ),
        False,
        "non_delegable_grant",
    )


@pytest.mark.parametrize("alias", sorted(LEGACY_ALIASES))
def test_aliases_are_not_normalized(fixture, alias):
    fixture.roles["custom"].permissions = [fixture.permission(alias)]
    fixture.users["actor"].roles.append(fixture.roles["custom"])
    fixture.db.commit()
    expect(call(fixture, registry=fixture.pin()), False, "compatibility_review_required")


def test_unknown_custom_permission(fixture):
    fixture.roles["custom"].permissions = [fixture.permission("future:write")]
    fixture.db.commit()
    expect(call(fixture, registry=fixture.pin()), False, "unknown_permission")


@pytest.mark.parametrize(
    "kind", ["duplicate", "unknown_business", "overlap", "missing_role", "permission_drift"]
)
def test_bad_registries_and_drift(fixture, kind):
    registry = fixture.registry
    reason = "invalid_registry"
    if kind == "duplicate":
        registry = replace(registry, roles=registry.roles + registry.roles[:1])
    if kind == "unknown_business":
        registry = replace(registry, business_role_ids=frozenset({str(uid("unknown"))}))
    if kind == "overlap":
        registry = replace(registry, business_role_ids=registry.root_role_ids)
    if kind == "missing_role":
        registry = replace(
            registry,
            roles=registry.roles[:-1],
            builtin_role_ids=registry.builtin_role_ids - {str(fixture.roles["security"].id)},
        )
        reason = "role_registry_drift"
    if kind == "permission_drift":
        fixture.roles["custom"].permissions = [fixture.permission("users:administer")]
        fixture.db.commit()
        reason = "role_registry_drift"
    expect(call(fixture, registry=registry), False, reason)


def test_custom_mixed_actor_union(fixture):
    fixture.roles["custom"].permissions = [fixture.permission("audit_logs:view")]
    fixture.users["actor"].roles.append(fixture.roles["custom"])
    fixture.db.commit()
    result = call(fixture, registry=fixture.pin())
    expect(result, True, "allowed")
    assert result.request.actor.permissions == ADMIN | frozenset({"audit_logs:view"})


@pytest.mark.parametrize(
    "kind,reason",
    [
        ("missing", "recovery_delegation_unavailable"),
        ("nonroot", "invalid_root_approval"),
        ("stale", "stale_recovery_evidence"),
        ("wrong_action", "invalid_root_approval"),
        ("valid", "allowed"),
    ],
)
def test_recovery_requires_authoritative_approver(fixture, kind, reason):
    fixture.roles["custom"].permissions = [fixture.permission("users:reset_mfa")]
    fixture.users["actor"].roles.append(fixture.roles["custom"])
    fixture.db.commit()
    evidence = RecoveryEvidence(
        fixture.state.actor_id,
        2,
        str(fixture.users["target"].id),
        3,
        str(fixture.users["root"].id),
        1,
        "user.reset_mfa",
        fixture.scope.departments,
        NOW,
        NOW + timedelta(seconds=30),
    )
    if kind == "nonroot":
        evidence = replace(
            evidence, approver_id=str(fixture.users["target"].id), approver_generation=3
        )
    if kind == "stale":
        evidence = replace(evidence, approver_generation=0)
    if kind == "wrong_action":
        evidence = replace(evidence, action="user.reset_password")
    source = SyntheticAuthority(fixture.scope, None if kind == "missing" else evidence)
    expect(
        call(fixture, action="user.reset_mfa", registry=fixture.pin(), authority=source),
        kind == "valid",
        reason,
    )


def test_legacy_administer_never_becomes_recovery(fixture):
    fixture.roles["custom"].permissions = [fixture.permission("users:administer")]
    fixture.users["actor"].roles.append(fixture.roles["custom"])
    fixture.db.commit()
    result = call(fixture, action="user.reset_mfa", registry=fixture.pin())
    expect(result, False, "recovery_delegation_unavailable")


def test_adapter_executes_selects_only(fixture):
    statements = []

    def record(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement.strip().split()[0].upper())

    event.listen(fixture.db.bind, "before_cursor_execute", record)
    try:
        result = call(fixture)
    finally:
        event.remove(fixture.db.bind, "before_cursor_execute", record)
    expect(result, True, "allowed")
    assert statements and set(statements) == {"SELECT"}
    assert not fixture.db.new and not fixture.db.dirty and not fixture.db.deleted


def test_pending_unit_of_work_refused(fixture):
    fixture.users["actor"].display_name = "uncommitted synthetic change"
    expect(call(fixture), False, "pending_unit_of_work")


def test_provider_error_sanitized(fixture):
    class BrokenProvider:
        def administrative_scope(self, actor_id):
            raise RuntimeError("SYNTHETIC_SECRET_MUST_NOT_LEAK")

    first = call(fixture, authority=BrokenProvider())
    second = call(fixture, authority=BrokenProvider())
    expect(first, False, "adapter_evidence_unavailable")
    assert first == second and "SYNTHETIC_SECRET" not in repr(first)


@pytest.mark.parametrize(
    "state,intent",
    [(None, Intent("user.view")), ({}, Intent("user.view")), ("normal", None), ("normal", {})],
)
def test_malformed_inputs(fixture, state, intent):
    result = authorize(
        fixture.db, fixture.state if state == "normal" else state, fixture.registry, intent, now=NOW
    )
    expect(result, False, "invalid_input")


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"security_generation": True}, "invalid_administrative_scope"),
        ({"security_generation": 7}, "stale_scope_evidence"),
        ({"observed_at": NOW.replace(tzinfo=None)}, "incomplete_snapshot"),
        ({"expires_at": NOW.replace(tzinfo=None)}, "invalid_administrative_scope"),
        (
            {"departments": frozenset({str(uid("missing-department"))})},
            "invalid_administrative_scope",
        ),
    ],
)
def test_scope_evidence_is_strict(fixture, change, reason):
    expect(
        call(fixture, authority=SyntheticAuthority(replace(fixture.scope, **change))), False, reason
    )


def test_root_assigned_custom_role_becomes_immutable(fixture):
    fixture.users["root"].roles.append(fixture.roles["custom"])
    fixture.db.commit()
    state = AuthenticatedState(
        str(fixture.users["root"].id), str(fixture.sessions["root"].id), 1, NOW
    )
    expect(
        call(fixture, action="role.edit", actor=state, role_id=str(fixture.roles["custom"].id)),
        False,
        "protected_role",
    )


def test_root_registry_must_match_authoritative_root_membership(fixture):
    registry = replace(fixture.registry, root_role_ids=frozenset({str(fixture.roles["custom"].id)}))
    registry = replace(registry, business_role_ids=frozenset({str(fixture.roles["business"].id)}))
    expect(call(fixture, registry=registry), False, "root_registry_mismatch")


def test_bad_scope_provider_cannot_leave_pending_mutations(fixture):
    class MutatingProvider:
        def administrative_scope(self, actor_id):
            fixture.users["actor"].display_name = "synthetic pending mutation"
            return fixture.scope

    expect(call(fixture, authority=MutatingProvider()), False, "pending_unit_of_work")


def test_no_model_initialization_or_engine_fallback(fixture):
    with patch.dict(sys.modules, {"app.models.entities": None}):
        result = authorize(
            SimpleNamespace(no_autoflush=nullcontext()),
            fixture.state,
            fixture.registry,
            Intent("user.view"),
            now=NOW,
        )
    expect(result, False, "models_not_initialized")


def test_module_imports_no_settings_or_models():
    source = Path(__file__).parents[1] / "app/domains/admin/authorization_adapter.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    modules = [node.module for node in tree.body if isinstance(node, ast.ImportFrom)]
    assert set(modules) <= {"dataclasses", "datetime", "typing", "authorization"}
    assert not any(
        isinstance(node, ast.Import)
        and any(item.name.startswith(("app.", "sqlalchemy")) for item in node.names)
        for node in tree.body
    )


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"is_active": False}, "target_unavailable"),
        ({"deleted_at": NOW}, "target_unavailable"),
    ],
)
def test_target_status_is_authoritative(fixture, change, reason):
    fixture.db.execute(
        update(User).where(User.id == fixture.users["target"].id).values(**change),
        execution_options={"synchronize_session": False},
    )
    fixture.db.commit()
    expect(
        call(fixture, action="user.edit_profile", fields=frozenset({"display_name"})), False, reason
    )


def test_roleless_unassigned_target_fails_closed(fixture):
    fixture.users["target"].roles = []
    fixture.db.query(UserDepartmentAssignment).filter(
        UserDepartmentAssignment.user_id == fixture.users["target"].id
    ).delete()
    fixture.db.commit()
    expect(call(fixture), False, "outside_administrative_scope")


def test_committed_authority_change_during_construction_refused(fixture):
    class RevokingProvider:
        def administrative_scope(self, actor_id):
            fixture.db.execute(
                update(User)
                .where(User.id == fixture.users["actor"].id)
                .values(security_generation=9)
            )
            fixture.db.commit()
            return fixture.scope

    expect(call(fixture, authority=RevokingProvider()), False, "authoritative_snapshot_changed")


def test_exact_mfa_freshness_boundary(fixture):
    fixture.sessions["actor"].created_at = NOW - timedelta(seconds=300)
    fixture.db.commit()
    expect(call(fixture), True, "allowed")
