"""Offline proposed policy; deliberately NOT imported by application endpoints.

Inputs are trusted synthetic snapshots, not HTTP claims. An integration must
independently attest identity, effective permission unions, role IDs, scopes,
fresh MFA and delegation provenance, and enforce returned obligations atomically.
No settings, environment, clock, database, network or role-name lookup occurs.
This bounded model does not replace authentication or define every app action.
"""

from dataclasses import dataclass

# Reviewed canonical vocabulary snapshot. No catalog rows or default roles change.
KNOWN_PERMISSIONS = frozenset(
    f"{domain}:{operation}"
    for domain, operations in {
        "dashboard": ("view",),
        "departments": ("view", "create", "edit", "delete"),
        "employees": ("view", "create", "edit", "delete"),
        "devices": ("view", "create", "edit", "delete", "configure"),
        "activity": ("view", "export"),
        "screenshots": ("view", "delete"),
        "apps_urls": ("view", "export"),
        "usb_events": ("view", "export"),
        "attendance": ("view", "edit", "export"),
        "productivity": ("view", "configure"),
        "alerts": ("view", "edit"),
        "policies": ("view", "create", "edit", "delete", "configure"),
        "reports": ("view", "export"),
        "users": (
            "view",
            "create",
            "edit",
            "delete",
            "administer",
            "disable",
            "assign_roles",
            "assign_departments",
            "reset_password",
            "reset_mfa",
            "disable_mfa",
            "force_password_change",
        ),
        "roles": ("view", "create", "edit", "delete", "administer"),
        "agents": ("view", "configure"),
        "organization_settings": ("view", "configure"),
        "security_settings": ("view", "configure"),
        "notification_settings": ("view", "configure"),
        "audit_logs": ("view", "export"),
    }.items()
    for operation in operations
)
LEGACY_ALIASES = frozenset(
    {
        "departments:read",
        "departments:write",
        "devices:read",
        "devices:write",
        "productivity:read",
        "productivity:write",
        "audit:read",
    }
)
# Callers may extend protection, never subtract these mandatory classifications.
NON_DELEGABLE = frozenset(
    key
    for key in KNOWN_PERMISSIONS
    if (key.startswith(("users:", "roles:")) and not key.endswith(":view"))
    or key
    in {
        "security_settings:configure",
        "organization_settings:configure",
        "notification_settings:configure",
        "agents:configure",
        "devices:configure",
        "usb_events:view",
        "usb_events:export",
    }
)
RECOVERY = {
    "user.reset_password": "users:reset_password",
    "user.reset_mfa": "users:reset_mfa",
    "user.disable_mfa": "users:disable_mfa",
    "user.force_password_change": "users:force_password_change",
}
REQUIRED = {
    "user.view": frozenset({"users:view"}),
    "user.create": frozenset({"users:create", "users:assign_roles"}),
    "user.edit_profile": frozenset({"users:edit"}),
    "user.disable": frozenset({"users:edit", "users:disable"}),
    "user.enable": frozenset({"users:edit", "users:disable"}),
    "user.assign_departments": frozenset({"users:assign_departments"}),
    "user.assign_roles": frozenset({"users:edit", "users:assign_roles"}),
    **{action: frozenset({key}) for action, key in RECOVERY.items()},
    "user.delete": frozenset({"users:delete"}),
    "user.edit_security": frozenset(),
    "role.create": frozenset({"roles:create"}),
    "role.edit": frozenset({"roles:edit"}),
    "role.delete": frozenset({"roles:delete"}),
    "security.configure": frozenset({"security_settings:configure"}),
    "employee.edit": frozenset({"employees:edit"}),
    "device.edit": frozenset({"devices:edit"}),
    "monitoring.view": frozenset({"activity:view"}),
}
ROOT_ONLY = frozenset(
    {"user.delete", "user.edit_security", "role.create", "role.edit", "role.delete"}
)
OPERATIONAL = frozenset({"employee.edit", "device.edit", "monitoring.view"})
READS = frozenset({"user.view", "monitoring.view"})


@dataclass(frozen=True)
class Principal:
    identity: str
    is_root: bool
    permissions: frozenset[str]
    role_ids: frozenset[str]
    administrative_scope: frozenset[str] | None
    data_scope: frozenset[str] | None


@dataclass(frozen=True)
class Target:
    identity: str
    is_root: bool
    permissions: frozenset[str]
    role_ids: frozenset[str]
    departments: frozenset[str]


@dataclass(frozen=True)
class RoleGrant:
    role_id: str
    permissions: frozenset[str]


@dataclass(frozen=True)
class RecoveryDelegation:
    """Hypothetical root-attested evidence, NOT a signed or persisted approval."""

    approver_id: str
    approver_is_root: bool
    actor_id: str
    target_id: str
    action: str
    departments: frozenset[str]


@dataclass(frozen=True)
class Policy:
    # Opaque reviewed IDs; no role display names are accepted or interpreted.
    known_role_ids: frozenset[str]
    business_role_ids: frozenset[str]
    root_role_ids: frozenset[str]
    extra_protected_permissions: frozenset[str] = frozenset()
    immutable_role_ids: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Request:
    actor: Principal
    action: str
    target: Target | None = None
    recent_mfa: bool = False
    old_departments: frozenset[str] | None = None
    new_departments: frozenset[str] | None = None
    role_grants: tuple[RoleGrant, ...] = ()
    fields: frozenset[str] = frozenset()
    delegation: RecoveryDelegation | None = None
    role_id: str | None = None


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    obligations: tuple[str, ...] = ()


def _identifier(value) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _strings(value) -> bool:
    return type(value) is frozenset and all(_identifier(item) for item in value)


def _permissions(value) -> bool:
    return _strings(value) and value <= KNOWN_PERMISSIONS


def _scope(value) -> bool:
    return value is None or _strings(value)


def _valid(request, policy) -> bool:
    if type(request) is not Request or type(policy) is not Policy:
        return False
    if not (
        _strings(policy.known_role_ids)
        and _strings(policy.business_role_ids)
        and policy.business_role_ids <= policy.known_role_ids
        and _strings(policy.root_role_ids)
        and policy.root_role_ids <= policy.known_role_ids
        and not policy.root_role_ids & policy.business_role_ids
        and _permissions(policy.extra_protected_permissions)
        and _strings(policy.immutable_role_ids)
        and policy.immutable_role_ids <= policy.known_role_ids
    ):
        return False
    actor = request.actor
    if type(actor) is not Principal or not (
        _identifier(actor.identity)
        and type(actor.is_root) is bool
        and _permissions(actor.permissions)
        and _strings(actor.role_ids)
        and (not actor.permissions or bool(actor.role_ids))
        and actor.role_ids <= policy.known_role_ids
        and _scope(actor.administrative_scope)
        and _scope(actor.data_scope)
    ):
        return False
    target = request.target
    if target is not None and (
        type(target) is not Target
        or not (
            _identifier(target.identity)
            and type(target.is_root) is bool
            and _permissions(target.permissions)
            and _strings(target.role_ids)
            and (not target.permissions or bool(target.role_ids))
            and target.role_ids <= policy.known_role_ids
            and _strings(target.departments)
        )
    ):
        return False
    if not (
        _identifier(request.action)
        and type(request.recent_mfa) is bool
        and _scope(request.old_departments)
        and _scope(request.new_departments)
        and _strings(request.fields)
        and type(request.role_grants) is tuple
        and (
            request.role_id is None
            or (_identifier(request.role_id) and request.role_id in policy.known_role_ids)
        )
    ):
        return False
    ids = []
    for grant in request.role_grants:
        if type(grant) is not RoleGrant or not (
            _identifier(grant.role_id)
            and grant.role_id in policy.known_role_ids
            and _permissions(grant.permissions)
        ):
            return False
        ids.append(grant.role_id)
    if len(set(ids)) != len(ids):
        return False
    delegation = request.delegation
    return delegation is None or (
        type(delegation) is RecoveryDelegation
        and (
            _identifier(delegation.approver_id)
            and type(delegation.approver_is_root) is bool
            and _identifier(delegation.actor_id)
            and _identifier(delegation.target_id)
            and _identifier(delegation.action)
            and _strings(delegation.departments)
        )
    )


def evaluate(request: Request, policy: Policy) -> Decision:
    """Fail closed on incomplete/unknown evidence; return only fixed reason codes.

    None scope means absent evidence, never global non-root authority. All sets
    must be explicit frozensets. Unknown/legacy permission strings are rejected,
    including on root inputs. users:administer is recognized as protected legacy
    authority but grants no action here. Role union/grant snapshots must already
    be attested by a future adapter; this function cannot discover omitted roles.
    """
    if not _valid(request, policy):
        return Decision(False, "invalid_evidence")
    action, actor, target = request.action, request.actor, request.target
    if action not in REQUIRED:
        return Decision(False, "unsupported_action")
    user_action = action.startswith("user.")
    if (user_action or action in OPERATIONAL) and target is None:
        return Decision(False, "missing_target")
    if not user_action and action not in OPERATIONAL and target is not None:
        return Decision(False, "unexpected_target")
    if user_action and (target.is_root or target.role_ids & policy.root_role_ids):
        return Decision(False, "protected_root")
    if user_action and action not in READS and actor.identity == target.identity:
        return Decision(False, "self_administration")
    if action not in READS and action not in OPERATIONAL and not request.recent_mfa:
        return Decision(False, "recent_mfa_required")
    if action in ROOT_ONLY and not actor.is_root:
        return Decision(False, "root_required")
    if not actor.is_root and not REQUIRED[action] <= actor.permissions:
        return Decision(False, "missing_permission")
    if action in {"role.edit", "role.delete"}:
        if request.role_id is None:
            return Decision(False, "missing_role_target")
        if request.role_id in policy.root_role_ids | policy.immutable_role_ids:
            return Decision(False, "protected_role")
    elif request.role_id is not None:
        return Decision(False, "unexpected_role_target")
    if action == "user.edit_profile":
        if request.fields != frozenset({"display_name"}):
            return Decision(False, "unsafe_fields")
    elif action == "user.edit_security":
        if not request.fields or not request.fields <= {
            "email",
            "two_factor_required",
            "password_never_expires",
        }:
            return Decision(False, "unsafe_fields")
    elif request.fields:
        return Decision(False, "unexpected_fields")

    department_change = action == "user.assign_departments" or (
        action in {"employee.edit", "device.edit"} and request.new_departments is not None
    )
    if department_change:
        if request.old_departments != target.departments or request.new_departments is None:
            return Decision(False, "ambiguous_scope_change")
    elif action == "user.create":
        if request.old_departments != frozenset() or request.new_departments != target.departments:
            return Decision(False, "ambiguous_scope_change")
    elif request.old_departments is not None or request.new_departments is not None:
        return Decision(False, "unexpected_scope_change")

    protected = NON_DELEGABLE | policy.extra_protected_permissions
    if not actor.is_root and user_action:
        scope = actor.administrative_scope
        if scope is None or not target.departments or not target.departments <= scope:
            return Decision(False, "outside_administrative_scope")
        if action not in READS:
            if target.permissions & protected:
                return Decision(False, "protected_peer")
            if not target.permissions <= actor.permissions:
                return Decision(False, "incomparable_privileges")
        if department_change and (
            not request.new_departments or not request.new_departments <= scope
        ):
            return Decision(False, "outside_administrative_scope")
    if not actor.is_root and action in OPERATIONAL:
        scope = actor.data_scope
        if scope is None or not target.departments or not target.departments <= scope:
            return Decision(False, "outside_data_scope")
        if department_change and (
            not request.new_departments or not request.new_departments <= scope
        ):
            return Decision(False, "outside_data_scope")

    if action in {"user.create", "user.assign_roles"}:
        if not request.role_grants:
            return Decision(False, "missing_role_grants")
        if any(grant.role_id in policy.root_role_ids for grant in request.role_grants):
            return Decision(False, "protected_root_role")
        permissions = frozenset(key for grant in request.role_grants for key in grant.permissions)
        if action == "user.create" and (
            permissions != target.permissions
            or frozenset(grant.role_id for grant in request.role_grants) != target.role_ids
        ):
            return Decision(False, "inconsistent_role_union")
        if not actor.is_root:
            if permissions & protected or not all(
                grant.role_id in policy.business_role_ids for grant in request.role_grants
            ):
                return Decision(False, "non_delegable_grant")
            if not permissions <= actor.permissions:
                return Decision(False, "grant_exceeds_authority")
    elif request.role_grants:
        return Decision(False, "unexpected_role_grants")

    if action in RECOVERY and not actor.is_root:
        delegation = request.delegation
        if delegation is None or not (
            delegation.approver_is_root
            and delegation.approver_id not in {actor.identity, target.identity}
            and delegation.actor_id == actor.identity
            and delegation.target_id == target.identity
            and delegation.action == action
            and delegation.departments == target.departments
        ):
            return Decision(False, "root_delegation_required")
    elif request.delegation is not None:
        return Decision(False, "unexpected_delegation")

    obligations = ()
    if action not in READS:
        obligations = ("audit",)
        if action not in OPERATIONAL:
            obligations = ("recent_mfa", "audit")
        if action in RECOVERY or action in {
            "user.disable",
            "user.enable",
            "user.delete",
            "user.assign_departments",
            "user.assign_roles",
            "user.edit_security",
            "role.edit",
        }:
            obligations += ("invalidate_security",)
        if action.startswith("role."):
            obligations += ("validate_builtin_and_root_role_protection",)
    return Decision(True, "allowed", obligations)
