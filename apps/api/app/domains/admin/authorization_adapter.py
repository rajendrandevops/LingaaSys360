"""Unused offline adapter for authoritative ORM snapshots; no route integration.

Importing this module does not initialize settings, models or an engine. Callers
must already have authenticated with the existing session dependency, supply a
reviewed registry and an open read transaction, and enforce decision obligations.
No production administrative-scope/recovery provider exists: defaults deny.
"""

import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from .authorization import (
    KNOWN_PERMISSIONS,
    LEGACY_ALIASES,
    RECOVERY,
    REQUIRED,
    Decision,
    Policy,
    Principal,
    RecoveryDelegation,
    Request,
    RoleGrant,
    Target,
    evaluate,
)


@dataclass(frozen=True)
class AuthenticatedState:
    """Server-only reference captured AFTER existing get_current_session succeeds."""

    actor_id: str
    session_id: str
    security_generation: int
    validated_at: datetime


@dataclass(frozen=True)
class ReviewedRegistry:
    """Pinned server review artifact, never a client-provided role catalog."""

    roles: tuple[RoleGrant, ...]
    builtin_role_ids: frozenset[str]
    business_role_ids: frozenset[str]
    root_role_ids: frozenset[str]


@dataclass(frozen=True)
class Intent:
    """Selectors only: no actor ID, permission union, root flag or MFA claim."""

    action: str
    target_id: str | None = None
    new_departments: frozenset[str] | None = None
    role_ids: frozenset[str] | None = None
    fields: frozenset[str] = frozenset()
    role_id: str | None = None


@dataclass(frozen=True)
class ScopeEvidence:
    actor_id: str
    security_generation: int
    departments: frozenset[str]
    observed_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class RecoveryEvidence:
    actor_id: str
    actor_generation: int
    target_id: str
    target_generation: int
    approver_id: str
    approver_generation: int
    action: str
    departments: frozenset[str]
    observed_at: datetime
    expires_at: datetime


class AuthoritySource(Protocol):
    """Reserved server extension; only synthetic implementations exist in tests.

    A future source needs approved durable provenance/revocation and transaction
    semantics. A dictionary of department read assignments is not such a source.
    """

    def administrative_scope(self, actor_id: str) -> ScopeEvidence | None: ...

    def recovery(self, actor_id: str, target_id: str, action: str) -> RecoveryEvidence | None: ...


@dataclass(frozen=True)
class AdapterResult:
    decision: Decision
    request: Request | None = None
    policy: Policy | None = None


class _Rejected(Exception):
    pass


def _require(condition, code):
    if not condition:
        raise _Rejected(code)


def _id(value):
    return type(value) is str and str(uuid.UUID(value)) == value


def _ids(value):
    return type(value) is frozenset and all(_id(item) for item in value)


def _time(value):
    # ORM SQLite timestamps are naive UTC under the application's UTC contract.
    _require(type(value) is datetime, "incomplete_snapshot")
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _recent(observed, now):
    _require(type(observed) is datetime and observed.tzinfo is not None, "incomplete_snapshot")
    return 0 <= (now - _time(observed)).total_seconds() <= 5


def _generation(value):
    return type(value) is int and value >= 0


def _permissions(keys):
    _require(not keys & LEGACY_ALIASES, "compatibility_review_required")
    _require(keys <= KNOWN_PERMISSIONS, "unknown_permission")
    return keys


def _registry(registry):
    _require(type(registry) is ReviewedRegistry, "invalid_registry")
    _require(type(registry.roles) is tuple, "invalid_registry")
    roles = {}
    for role in registry.roles:
        _require(type(role) is RoleGrant and _id(role.role_id), "invalid_registry")
        _require(role.role_id not in roles, "invalid_registry")
        _require(type(role.permissions) is frozenset, "invalid_registry")
        _require(all(type(key) is str for key in role.permissions), "invalid_registry")
        _require(role.permissions <= KNOWN_PERMISSIONS | LEGACY_ALIASES, "unknown_permission")
        roles[role.role_id] = role.permissions
    for ids in (registry.builtin_role_ids, registry.business_role_ids, registry.root_role_ids):
        _require(_ids(ids) and ids <= roles.keys(), "invalid_registry")
    _require(not registry.root_role_ids & registry.business_role_ids, "invalid_registry")
    return roles


def _construct(db, authenticated, registry, intent, now, authority):
    _require(type(authenticated) is AuthenticatedState and type(intent) is Intent, "invalid_input")
    _require(type(now) is datetime and now.tzinfo is not None, "invalid_input")
    now = _time(now)
    _require(_id(authenticated.actor_id) and _id(authenticated.session_id), "invalid_input")
    _require(_generation(authenticated.security_generation), "invalid_input")
    _require(_recent(authenticated.validated_at, now), "stale_authentication_snapshot")
    _require(
        intent.action in REQUIRED
        and intent.action
        not in {
            "employee.edit",
            "device.edit",
            "monitoring.view",
        },
        "unsupported_adapter_action",
    )
    _require(type(intent.fields) is frozenset, "invalid_input")
    for value in (intent.target_id, intent.role_id):
        _require(value is None or _id(value), "invalid_input")
    for value in (intent.new_departments, intent.role_ids):
        _require(value is None or _ids(value), "invalid_input")
    reviewed = _registry(registry)
    # Avoid importing entities (and thereby core.database/settings) ourselves.
    models = sys.modules.get("app.models.entities")
    _require(models is not None, "models_not_initialized")
    from sqlalchemy import select

    _require(not db.new and not db.dirty and not db.deleted, "pending_unit_of_work")
    U, S = models.User, models.AuthSession
    # Detect changes observed during construction, including provider callbacks.
    # This is not a substitute for a locked transaction at a future mutation.
    revision_queries = (
        select(
            U.id,
            U.is_super_admin,
            U.is_active,
            U.deleted_at,
            U.security_generation,
            U.password_change_required,
        ),
        select(
            S.user_id,
            S.security_generation,
            S.created_at,
            S.expires_at,
            S.last_activity_at,
            S.revoked_at,
            S.authentication_strength,
            S.verification_attempt_count,
        ).where(S.id == uuid.UUID(authenticated.session_id)),
        select(models.Role.id),
        select(models.RolePermission.role_id, models.RolePermission.permission_id),
        select(models.Permission.id, models.Permission.key),
        select(models.UserRole.user_id, models.UserRole.role_id),
        select(models.Department.id, models.Department.status),
        select(
            models.UserDepartmentAssignment.user_id, models.UserDepartmentAssignment.department_id
        ),
    )

    def revision():
        return tuple(
            frozenset(tuple(row) for row in db.execute(query)) for query in revision_queries
        )

    observed_revision = revision()
    # Explicit columns avoid stale ORM relationship caches and credential reads.
    users = {
        str(row.id): row
        for row in db.execute(
            select(
                U.id,
                U.is_super_admin,
                U.is_active,
                U.deleted_at,
                U.security_generation,
                U.password_change_required,
            )
        )
    }
    actor = users.get(authenticated.actor_id)
    _require(
        actor is not None and actor.is_active and actor.deleted_at is None, "actor_unavailable"
    )
    _require(not actor.password_change_required, "actor_security_incomplete")
    _require(_generation(actor.security_generation), "incomplete_snapshot")
    _require(
        actor.security_generation == authenticated.security_generation, "stale_security_generation"
    )
    session = db.execute(
        select(
            S.user_id,
            S.security_generation,
            S.created_at,
            S.expires_at,
            S.last_activity_at,
            S.revoked_at,
            S.authentication_strength,
            S.verification_attempt_count,
        ).where(S.id == uuid.UUID(authenticated.session_id))
    ).one_or_none()
    _require(
        session is not None and str(session.user_id) == authenticated.actor_id, "session_mismatch"
    )
    _require(session.security_generation == actor.security_generation, "stale_security_generation")
    _require(session.revoked_at is None and _time(session.expires_at) > now, "session_unavailable")
    _require(0 <= (now - _time(session.created_at)).total_seconds(), "session_unavailable")
    _require(
        _time(session.created_at) <= _time(session.last_activity_at) <= now, "session_unavailable"
    )
    _require(
        type(session.verification_attempt_count) is int
        and 0 <= session.verification_attempt_count < 5,
        "session_unavailable",
    )
    _require(session.authentication_strength in {"mfa", "password"}, "session_unavailable")

    actual = {str(key): set() for key in db.scalars(select(models.Role.id))}
    for role_id, key in db.execute(
        select(models.RolePermission.role_id, models.Permission.key).outerjoin(
            models.Permission, models.Permission.id == models.RolePermission.permission_id
        )
    ):
        _require(str(role_id) in actual and type(key) is str, "incomplete_role_snapshot")
        actual[str(role_id)].add(key)
    actual = {key: frozenset(value) for key, value in actual.items()}
    _require(actual == reviewed, "role_registry_drift")
    memberships = {key: set() for key in users}
    for user_id, role_id in db.execute(select(models.UserRole.user_id, models.UserRole.role_id)):
        _require(str(user_id) in users and str(role_id) in actual, "incomplete_role_snapshot")
        memberships[str(user_id)].add(str(role_id))
    assigned_root_roles = frozenset(
        role for key, user in users.items() if user.is_super_admin for role in memberships[key]
    )
    _require(registry.root_role_ids <= assigned_root_roles, "root_registry_mismatch")
    policy = Policy(
        frozenset(actual),
        registry.business_role_ids,
        registry.root_role_ids,
        immutable_role_ids=registry.builtin_role_ids | assigned_root_roles,
    )
    departments = {
        str(key): status
        for key, status in db.execute(select(models.Department.id, models.Department.status))
    }
    assignments = {key: set() for key in users}
    for user_id, department_id in db.execute(
        select(
            models.UserDepartmentAssignment.user_id, models.UserDepartmentAssignment.department_id
        )
    ):
        _require(
            str(user_id) in users and str(department_id) in departments, "incomplete_scope_snapshot"
        )
        assignments[str(user_id)].add(str(department_id))

    def full_scope(key):
        value = frozenset(assignments[key])
        _require(all(departments[item] == "active" for item in value), "inactive_department")
        return value

    def union(key):
        return _permissions(
            frozenset(permission for role in memberships[key] for permission in actual[role])
        )

    data_scope = full_scope(authenticated.actor_id)
    admin_scope = None
    if not actor.is_super_admin and intent.action.startswith("user."):
        evidence = (
            None if authority is None else authority.administrative_scope(authenticated.actor_id)
        )
        _require(type(evidence) is ScopeEvidence, "administrative_scope_unavailable")
        _require(_generation(evidence.security_generation), "invalid_administrative_scope")
        _require(
            type(evidence.expires_at) is datetime and evidence.expires_at.tzinfo is not None,
            "invalid_administrative_scope",
        )
        _require(
            evidence.actor_id == authenticated.actor_id
            and evidence.security_generation == actor.security_generation,
            "stale_scope_evidence",
        )
        _require(
            _recent(evidence.observed_at, now) and _time(evidence.expires_at) > now,
            "stale_scope_evidence",
        )
        _require(
            _ids(evidence.departments)
            and all(departments.get(key) == "active" for key in evidence.departments),
            "invalid_administrative_scope",
        )
        admin_scope = evidence.departments
    principal = Principal(
        authenticated.actor_id,
        actor.is_super_admin,
        union(authenticated.actor_id),
        frozenset(memberships[authenticated.actor_id]),
        admin_scope,
        data_scope,
    )
    grants = ()
    if intent.role_ids is not None:
        _require(intent.role_ids <= actual.keys(), "unknown_role")
        grants = tuple(RoleGrant(key, _permissions(actual[key])) for key in sorted(intent.role_ids))
    if intent.new_departments is not None:
        _require(
            all(departments.get(key) == "active" for key in intent.new_departments),
            "invalid_department",
        )
    target = None
    target_user = None
    if intent.action == "user.create":
        _require(
            intent.target_id is None and intent.new_departments is not None, "invalid_create_intent"
        )
        target = Target(
            "prospective-user",
            False,
            frozenset(key for grant in grants for key in grant.permissions),
            frozenset(grant.role_id for grant in grants),
            intent.new_departments,
        )
    elif intent.action.startswith("user."):
        target_user = users.get(intent.target_id)
        _require(target_user is not None and target_user.deleted_at is None, "target_unavailable")
        _require(
            target_user.is_active
            or intent.action in {"user.view", "user.enable", "user.disable", "user.delete"},
            "target_unavailable",
        )
        target = Target(
            intent.target_id,
            target_user.is_super_admin,
            union(intent.target_id),
            frozenset(memberships[intent.target_id]),
            full_scope(intent.target_id),
        )
    else:
        _require(intent.target_id is None, "unexpected_target")
    delegation = None
    if intent.action in RECOVERY and not actor.is_super_admin:
        evidence = (
            None
            if authority is None
            else authority.recovery(authenticated.actor_id, intent.target_id, intent.action)
        )
        _require(type(evidence) is RecoveryEvidence, "recovery_delegation_unavailable")
        _require(
            all(
                _generation(value)
                for value in (
                    evidence.actor_generation,
                    evidence.target_generation,
                    evidence.approver_generation,
                )
            ),
            "invalid_root_approval",
        )
        _require(
            type(evidence.expires_at) is datetime and evidence.expires_at.tzinfo is not None,
            "invalid_root_approval",
        )
        approver = users.get(evidence.approver_id)
        _require(
            approver is not None
            and approver.is_super_admin
            and approver.is_active
            and approver.deleted_at is None,
            "invalid_root_approval",
        )
        _require(
            evidence.actor_id == authenticated.actor_id
            and evidence.target_id == intent.target_id
            and evidence.action == intent.action,
            "invalid_root_approval",
        )
        _require(
            evidence.actor_generation == actor.security_generation
            and evidence.target_generation == target_user.security_generation
            and evidence.approver_generation == approver.security_generation,
            "stale_recovery_evidence",
        )
        _require(
            _recent(evidence.observed_at, now) and _time(evidence.expires_at) > now,
            "stale_recovery_evidence",
        )
        _require(evidence.departments == target.departments, "invalid_root_approval")
        delegation = RecoveryDelegation(
            evidence.approver_id,
            approver.is_super_admin,
            authenticated.actor_id,
            intent.target_id,
            intent.action,
            evidence.departments,
        )
    old = (
        frozenset()
        if intent.action == "user.create"
        else (target.departments if intent.action == "user.assign_departments" else None)
    )
    request = Request(
        principal,
        intent.action,
        target,
        session.authentication_strength == "mfa"
        and 0 <= (now - _time(session.created_at)).total_seconds() <= 300,
        old,
        intent.new_departments,
        grants,
        intent.fields,
        delegation,
        intent.role_id,
    )
    _require(revision() == observed_revision, "authoritative_snapshot_changed")
    return request, policy


def authorize(
    db, authenticated, registry, intent, *, now, authority: AuthoritySource | None = None
) -> AdapterResult:
    """SELECT-only, unused prototype. Never authenticates a client session ID.

    AuthenticatedState must originate from the existing full authentication
    dependency (idle/absolute expiry, MFA policy, CSRF included). This adapter
    rechecks status/generation/basic expiry and snapshot age, not that protocol.
    No scope provider is installed; non-root Users operations therefore deny.
    """
    try:
        with db.no_autoflush:
            request, policy = _construct(db, authenticated, registry, intent, now, authority)
            _require(not db.new and not db.dirty and not db.deleted, "pending_unit_of_work")
        decision = evaluate(request, policy)
        return AdapterResult(
            decision, request if decision.allowed else None, policy if decision.allowed else None
        )
    except _Rejected as exc:
        return AdapterResult(Decision(False, str(exc)))
    except Exception:
        # Never return SQL text, provider exceptions or connection/configuration details.
        return AdapterResult(Decision(False, "adapter_evidence_unavailable"))
