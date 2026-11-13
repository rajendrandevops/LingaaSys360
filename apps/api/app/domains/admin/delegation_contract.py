"""Unused pure capability-aware evidence gateway; no persistence or authority minting.

Context and GrantRegistry must be constructed from trusted, current server state
inside a future authorization transaction, never from a client payload or the
evidence itself. Their versions/root attestations are not authenticated here.
The existing flat-scope adapter is deliberately not wired to this gateway.
"""

from dataclasses import dataclass, replace
from datetime import UTC, datetime

from .authorization import Decision, Policy, Request, evaluate

# Closed routine capability vocabulary; no alias/recovery fallback.
REQUIRED_CAPABILITIES = {
    "user.view": frozenset({"users:view"}),
    "user.create": frozenset({"users:create", "users:assign_roles"}),
    "user.edit_profile": frozenset({"users:edit"}),
    "user.disable": frozenset({"users:edit", "users:disable"}),
    "user.enable": frozenset({"users:edit", "users:disable"}),
    "user.assign_roles": frozenset({"users:edit", "users:assign_roles"}),
    "user.assign_departments": frozenset({"users:assign_departments"}),
}
CAPABILITIES = frozenset(key for keys in REQUIRED_CAPABILITIES.values() for key in keys)


@dataclass(frozen=True)
class AuthorizationContext:
    organization_id: str
    actor_id: str
    target_id: str
    action: str
    actor_generation: int
    target_generation: int | None  # None only for a prospective create target.
    old_departments: frozenset[str]
    new_departments: frozenset[str]
    authorization_epoch: int
    policy_revision: str
    cutoff: datetime


@dataclass(frozen=True)
class Grant:
    delegation_id: str
    version: int
    organization_id: str
    subject_id: str
    capability: str
    departments: frozenset[str]
    valid_from: datetime
    expires_at: datetime
    revoked_at: datetime | None
    grantor_id: str
    grantor_is_active_root: bool


@dataclass(frozen=True)
class GrantRegistry:
    """Authoritative current-state side of witness comparison, not role policy."""

    organization_id: str
    actor_id: str
    actor_generation: int
    authorization_epoch: int
    policy_revision: str
    cutoff: datetime
    grants: tuple[Grant, ...]
    role_policy: Policy


@dataclass(frozen=True)
class DelegationEvidence:
    binding: AuthorizationContext
    required_capabilities: frozenset[str]
    selected_grants: tuple[Grant, ...]


class _Deny(Exception):
    pass


def _require(value, reason):
    if not value:
        raise _Deny(reason)


def _identifier(value):
    return type(value) is str and bool(value) and value == value.strip()


def _set(value):
    return type(value) is frozenset and all(_identifier(item) for item in value)


def _integer(value, minimum=0):
    return type(value) is int and value >= minimum


def _instant(value):
    _require(
        type(value) is datetime and value.tzinfo is not None and value.utcoffset() is not None,
        "invalid_timestamp",
    )
    return value.astimezone(UTC)


def _context(value):
    _require(type(value) is AuthorizationContext, "invalid_context")
    _require(
        all(
            _identifier(item)
            for item in (
                value.organization_id,
                value.actor_id,
                value.target_id,
                value.action,
                value.policy_revision,
            )
        ),
        "invalid_context",
    )
    _require(
        _integer(value.actor_generation) and _integer(value.authorization_epoch, 1),
        "invalid_context",
    )
    _require(
        value.target_generation is None or _integer(value.target_generation), "invalid_context"
    )
    _require(_set(value.old_departments) and _set(value.new_departments), "invalid_context")
    _instant(value.cutoff)


def _grant(value):
    _require(type(value) is Grant, "invalid_grant")
    _require(
        all(
            _identifier(item)
            for item in (
                value.delegation_id,
                value.organization_id,
                value.subject_id,
                value.capability,
                value.grantor_id,
            )
        ),
        "invalid_grant",
    )
    _require(
        _integer(value.version, 1) and _set(value.departments) and bool(value.departments),
        "invalid_grant",
    )
    _require(value.capability in CAPABILITIES, "non_delegable_capability")
    _require(value.grantor_id != value.subject_id, "invalid_grant")
    _require(type(value.grantor_is_active_root) is bool, "invalid_grant")
    _require(_instant(value.valid_from) < _instant(value.expires_at), "invalid_grant")
    if value.revoked_at is not None:
        _instant(value.revoked_at)


def _registry(value, context, policy):
    _require(type(value) is GrantRegistry, "invalid_registry")
    _require(type(value.role_policy) is Policy, "invalid_registry")
    _require(
        all(
            _set(getattr(value.role_policy, field))
            for field in (
                "known_role_ids",
                "business_role_ids",
                "root_role_ids",
                "extra_protected_permissions",
                "immutable_role_ids",
            )
        ),
        "invalid_registry",
    )
    _require(value.role_policy == policy, "policy_registry_mismatch")
    _require(
        all(
            _identifier(item)
            for item in (value.organization_id, value.actor_id, value.policy_revision)
        ),
        "invalid_registry",
    )
    _require(
        _integer(value.actor_generation) and _integer(value.authorization_epoch, 1),
        "invalid_registry",
    )
    _require(type(value.grants) is tuple, "invalid_registry")
    _require(value.organization_id == context.organization_id, "organization_mismatch")
    _require(value.actor_id == context.actor_id, "actor_mismatch")
    _require(value.actor_generation == context.actor_generation, "actor_generation_mismatch")
    _require(
        value.authorization_epoch == context.authorization_epoch, "authorization_epoch_mismatch"
    )
    _require(value.policy_revision == context.policy_revision, "policy_revision_mismatch")
    _require(_instant(value.cutoff) == _instant(context.cutoff), "cutoff_mismatch")
    indexed = {}
    for grant in value.grants:
        _grant(grant)
        _require(grant.delegation_id not in indexed, "ambiguous_registry")
        _require(grant.organization_id == context.organization_id, "organization_mismatch")
        _require(grant.subject_id == context.actor_id, "actor_mismatch")
        indexed[grant.delegation_id] = grant
    return indexed


def _binding(actual, expected):
    _context(actual)
    for field, reason in (
        ("organization_id", "organization_mismatch"),
        ("actor_id", "actor_mismatch"),
        ("target_id", "target_mismatch"),
        ("action", "action_mismatch"),
        ("actor_generation", "actor_generation_mismatch"),
        ("target_generation", "target_generation_mismatch"),
        ("authorization_epoch", "authorization_epoch_mismatch"),
        ("policy_revision", "policy_revision_mismatch"),
        ("old_departments", "scope_binding_mismatch"),
        ("new_departments", "scope_binding_mismatch"),
    ):
        _require(getattr(actual, field) == getattr(expected, field), reason)
    _require(_instant(actual.cutoff) == _instant(expected.cutoff), "cutoff_mismatch")


def _validate(request, context, evidence, indexed):
    _require(
        type(evidence) is DelegationEvidence,
        "missing_delegation_evidence" if evidence is None else "invalid_delegation_evidence",
    )
    _binding(evidence.binding, context)
    required = REQUIRED_CAPABILITIES[request.action]
    _require(
        _set(evidence.required_capabilities) and evidence.required_capabilities == required,
        "capability_mismatch",
    )
    _require(required <= request.actor.permissions, "missing_permission")
    _require(type(evidence.selected_grants) is tuple, "invalid_delegation_evidence")
    _require(len(evidence.selected_grants) == len(required), "incomplete_capability_evidence")
    coverage = context.old_departments | context.new_departments
    _require(bool(coverage), "empty_required_scope")
    selected_ids, selected_capabilities = set(), set()
    for witness in evidence.selected_grants:
        _grant(witness)
        _require(witness.delegation_id not in selected_ids, "duplicate_delegation")
        _require(witness.capability not in selected_capabilities, "ambiguous_capability_witness")
        selected_ids.add(witness.delegation_id)
        selected_capabilities.add(witness.capability)
        current = indexed.get(witness.delegation_id)
        _require(current is not None, "unknown_delegation")
        _require(witness.version == current.version, "grant_version_mismatch")
        _require(witness == current, "grant_state_mismatch")
        _require(current.capability in required, "capability_mismatch")
        _require(current.revoked_at is None, "revoked_delegation")
        _require(current.grantor_is_active_root, "inactive_root_grantor")
        _require(
            _instant(current.valid_from) <= _instant(context.cutoff) < _instant(current.expires_at),
            "delegation_not_current",
        )
        _require(coverage <= current.departments, "insufficient_grant_scope")
    _require(selected_capabilities == required, "incomplete_capability_evidence")
    return coverage


def authorize_delegated(
    request: Request,
    policy: Policy,
    context: AuthorizationContext,
    evidence: DelegationEvidence | None,
    registry: GrantRegistry,
) -> Decision:
    """Validate witnesses, then invoke the existing evaluator without losing unions.

    Root needs no grant but still needs valid context/registries and every core
    protection. Only routine Users actions are modeled here; recovery is excluded.
    A proven exact required scope is translated to the old evaluator input solely
    for compatibility. No scope is inferred from ordinary data access or roles.
    This is not authentication, a provider, a DB registry reader or a transaction.
    """
    try:
        baseline = evaluate(request, policy)
        if not baseline.allowed and baseline.reason != "outside_administrative_scope":
            return baseline
        _context(context)
        _require(request.action in REQUIRED_CAPABILITIES, "non_delegable_action")
        _require(context.actor_id == request.actor.identity, "actor_mismatch")
        _require(context.target_id == request.target.identity, "target_mismatch")
        _require(context.action == request.action, "action_mismatch")
        if request.action == "user.create":
            old, new = frozenset(), request.target.departments
            _require(context.target_generation is None, "target_generation_mismatch")
        else:
            old = request.target.departments
            new = request.new_departments if request.action == "user.assign_departments" else old
            _require(_integer(context.target_generation), "target_generation_mismatch")
        _require(
            context.old_departments == old and context.new_departments == new,
            "scope_binding_mismatch",
        )
        indexed = _registry(registry, context, policy)
        if request.actor.is_root:
            _require(evidence is None, "unexpected_delegation_evidence")
            return baseline
        coverage = _validate(request, context, evidence, indexed)
        # Preserve every actor/target permission and role, including custom unions.
        bound_request = replace(
            request, actor=replace(request.actor, administrative_scope=coverage)
        )
        return evaluate(bound_request, policy)
    except _Deny as exc:
        return Decision(False, str(exc))
    except Exception:
        return Decision(False, "invalid_delegation_evidence")
