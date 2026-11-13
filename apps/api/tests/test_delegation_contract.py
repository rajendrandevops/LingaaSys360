"""Standalone synthetic witness tests. No ORM, credentials or service startup."""

import ast
import builtins
import sys
import types
import unittest
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.domains.admin import delegation_contract as contract  # noqa: E402
from app.domains.admin.authorization import (  # noqa: E402
    REQUIRED,
    Decision,
    Policy,
    Principal,
    Request,
    RoleGrant,
    Target,
)
from app.domains.admin.authorization_adapter import AdapterResult, ScopeEvidence  # noqa: E402

F = frozenset
NOW = datetime(2030, 1, 1, tzinfo=UTC)
BUSINESS = F({"employees:view", "devices:view"})
ADMIN = Principal(
    "actor", False, BUSINESS | contract.CAPABILITIES, F({"r-admin"}), None, F({"a", "b", "c"})
)
ROOT = Principal("root", True, F(), F({"r-root"}), None, F())
TARGET = Target("target", False, BUSINESS, F({"r-business"}), F({"a", "b"}))
POLICY = Policy(
    F({"r-root", "r-admin", "r-business", "r-custom"}), F({"r-business", "r-custom"}), F({"r-root"})
)


def fixture(action="user.disable", actor=ADMIN, target=TARGET, **kwargs):
    extra = {}
    if action == "user.edit_profile":
        extra["fields"] = F({"display_name"})
    if action in {"user.create", "user.assign_roles"}:
        extra["role_grants"] = (RoleGrant("r-business", BUSINESS),)
    if action == "user.create":
        extra.update(old_departments=F(), new_departments=target.departments)
    if action == "user.assign_departments":
        extra.update(old_departments=target.departments, new_departments=F({"b", "c"}))
    extra.update(kwargs)
    request = Request(actor, action, target, recent_mfa=True, **extra)
    old = F() if action == "user.create" else target.departments
    new = request.new_departments if action in {"user.create", "user.assign_departments"} else old
    context = contract.AuthorizationContext(
        "org-a",
        actor.identity,
        target.identity,
        action,
        1,
        None if action == "user.create" else 2,
        old,
        new,
        7,
        "policy-1",
        NOW,
    )
    grants = tuple(
        contract.Grant(
            "grant-" + str(index),
            1,
            "org-a",
            actor.identity,
            capability,
            old | new,
            NOW - timedelta(days=1),
            NOW + timedelta(days=1),
            None,
            "grantor-root",
            True,
        )
        for index, capability in enumerate(sorted(contract.REQUIRED_CAPABILITIES[action]))
    )
    registry = contract.GrantRegistry(
        "org-a", actor.identity, 1, 7, "policy-1", NOW, () if actor.is_root else grants, POLICY
    )
    evidence = (
        None
        if actor.is_root
        else contract.DelegationEvidence(context, contract.REQUIRED_CAPABILITIES[action], grants)
    )
    return request, context, evidence, registry


class ContractTests(unittest.TestCase):
    allowed_cases = 0
    denied_cases = 0

    def check(self, values, allowed, reason="allowed", policy=POLICY):
        request, context, evidence, registry = values
        result = contract.authorize_delegated(request, policy, context, evidence, registry)
        self.assertEqual(result.allowed, allowed)
        self.assertEqual(result.reason, reason)
        self.assertEqual(
            contract.authorize_delegated(request, policy, context, evidence, registry), result
        )
        if allowed:
            type(self).allowed_cases += 1
        else:
            type(self).denied_cases += 1
            self.assertEqual(result.obligations, ())
        return result

    def test_complete_single_and_multiple_capabilities(self):
        for action in contract.REQUIRED_CAPABILITIES:
            with self.subTest(action=action):
                self.check(fixture(action), True)

    def test_no_partial_grant_combination(self):
        request, context, evidence, registry = fixture("user.view")
        original = evidence.selected_grants[0]
        for left, right in ((F({"a"}), F({"b"})), (F({"a", "c"}), F({"b", "c"}))):
            grants = (
                replace(original, delegation_id="partial-1", departments=left),
                replace(original, delegation_id="partial-2", departments=right),
            )
            current = replace(registry, grants=grants)
            self.check(
                (request, context, replace(evidence, selected_grants=grants), current),
                False,
                "incomplete_capability_evidence",
            )
            for grant in grants:
                self.check(
                    (request, context, replace(evidence, selected_grants=(grant,)), current),
                    False,
                    "insufficient_grant_scope",
                )
        # A separately issued complete grant works without combining partials.
        self.check(
            (request, context, evidence, replace(registry, grants=(*grants, original))), True
        )

    def test_capability_scope_cross_product_denied(self):
        request, context, evidence, registry = fixture()
        grants = tuple(
            replace(grant, departments=F({department}))
            for grant, department in zip(evidence.selected_grants, ("a", "b"), strict=True)
        )
        self.check(
            (
                request,
                context,
                replace(evidence, selected_grants=grants),
                replace(registry, grants=grants),
            ),
            False,
            "insufficient_grant_scope",
        )

    def test_missing_multiple_capability_and_duplicate_witness(self):
        request, context, evidence, registry = fixture()
        self.check(
            (
                request,
                context,
                replace(evidence, selected_grants=evidence.selected_grants[:1]),
                registry,
            ),
            False,
            "incomplete_capability_evidence",
        )
        first = evidence.selected_grants[0]
        self.check(
            (request, context, replace(evidence, selected_grants=(first, first)), registry),
            False,
            "duplicate_delegation",
        )
        copy = replace(first, delegation_id="other-id")
        self.check(
            (
                request,
                context,
                replace(evidence, selected_grants=(first, copy)),
                replace(registry, grants=(*registry.grants, copy)),
            ),
            False,
            "ambiguous_capability_witness",
        )

    def test_full_move_scope(self):
        self.check(fixture("user.assign_departments"), True)
        request, context, evidence, registry = fixture("user.assign_departments")
        for departments in (context.old_departments, context.new_departments, F({"b"})):
            grants = tuple(
                replace(grant, departments=departments) for grant in evidence.selected_grants
            )
            self.check(
                (
                    request,
                    context,
                    replace(evidence, selected_grants=grants),
                    replace(registry, grants=grants),
                ),
                False,
                "insufficient_grant_scope",
            )

    def test_all_binding_fields(self):
        request, context, evidence, registry = fixture()
        cases = [
            ({"organization_id": "org-b"}, "organization_mismatch"),
            ({"actor_id": "other"}, "actor_mismatch"),
            ({"target_id": "other"}, "target_mismatch"),
            ({"action": "user.enable"}, "action_mismatch"),
            ({"actor_generation": 2}, "actor_generation_mismatch"),
            ({"target_generation": 3}, "target_generation_mismatch"),
            ({"authorization_epoch": 8}, "authorization_epoch_mismatch"),
            ({"policy_revision": "policy-2"}, "policy_revision_mismatch"),
            ({"cutoff": NOW + timedelta(seconds=1)}, "cutoff_mismatch"),
            ({"old_departments": F({"a"})}, "scope_binding_mismatch"),
            ({"new_departments": F({"a"})}, "scope_binding_mismatch"),
        ]
        for change, reason in cases:
            with self.subTest(change=change):
                self.check(
                    (
                        request,
                        context,
                        replace(evidence, binding=replace(context, **change)),
                        registry,
                    ),
                    False,
                    reason,
                )

    def test_current_registry_bindings(self):
        request, context, evidence, registry = fixture()
        for field, value, reason in (
            ("organization_id", "org-b", "organization_mismatch"),
            ("actor_id", "other", "actor_mismatch"),
            ("actor_generation", 2, "actor_generation_mismatch"),
            ("authorization_epoch", 8, "authorization_epoch_mismatch"),
            ("policy_revision", "policy-2", "policy_revision_mismatch"),
            ("cutoff", NOW + timedelta(seconds=1), "cutoff_mismatch"),
        ):
            self.check(
                (request, context, evidence, replace(registry, **{field: value})), False, reason
            )

    def test_grant_identity_version_state_and_validity(self):
        request, context, evidence, registry = fixture("user.view")
        original = evidence.selected_grants[0]
        for change, reason in (
            ({"delegation_id": "unknown"}, "unknown_delegation"),
            ({"version": 2}, "grant_version_mismatch"),
            ({"departments": F({"a", "b", "c"})}, "grant_state_mismatch"),
            ({"subject_id": "other"}, "grant_state_mismatch"),
            ({"organization_id": "org-b"}, "grant_state_mismatch"),
        ):
            self.check(
                (
                    request,
                    context,
                    replace(evidence, selected_grants=(replace(original, **change),)),
                    registry,
                ),
                False,
                reason,
            )
        for change, reason in (
            ({"revoked_at": NOW}, "revoked_delegation"),
            ({"revoked_at": NOW + timedelta(days=1)}, "revoked_delegation"),
            ({"expires_at": NOW}, "delegation_not_current"),
            ({"valid_from": NOW + timedelta(seconds=1)}, "delegation_not_current"),
            ({"grantor_is_active_root": False}, "inactive_root_grantor"),
        ):
            grant = replace(original, **change)
            self.check(
                (
                    request,
                    context,
                    replace(evidence, selected_grants=(grant,)),
                    replace(registry, grants=(grant,)),
                ),
                False,
                reason,
            )
        grant = replace(original, valid_from=NOW)
        self.check(
            (
                request,
                context,
                replace(evidence, selected_grants=(grant,)),
                replace(registry, grants=(grant,)),
            ),
            True,
        )

    def test_capability_list_cannot_be_client_selected(self):
        request, context, evidence, registry = fixture()
        for required in (
            F(),
            F({"users:edit"}),
            F({"users:edit", "users:disable", "users:delete"}),
            ["users:edit", "users:disable"],
        ):
            self.check(
                (request, context, replace(evidence, required_capabilities=required), registry),
                False,
                "capability_mismatch",
            )
        for capability in (
            "users:administer",
            "users:reset_mfa",
            "users:*",
            "departments:write",
            "future:grant",
        ):
            grant = replace(evidence.selected_grants[0], capability=capability)
            self.check(
                (request, context, evidence, replace(registry, grants=(grant,))),
                False,
                "non_delegable_capability",
            )

    def test_role_capability_without_evidence_and_vice_versa(self):
        request, context, evidence, registry = fixture()
        self.check((request, context, None, registry), False, "missing_delegation_evidence")
        flat = replace(
            request, actor=replace(request.actor, administrative_scope=F({"a", "b", "c"}))
        )
        self.check((flat, context, None, registry), False, "missing_delegation_evidence")
        self.check(
            (
                replace(
                    request, actor=replace(request.actor, permissions=BUSINESS | F({"users:edit"}))
                ),
                context,
                evidence,
                registry,
            ),
            False,
            "missing_permission",
        )
        self.check(
            (
                request,
                context,
                ScopeEvidence("actor", 1, F({"a", "b"}), NOW, NOW + timedelta(seconds=1)),
                registry,
            ),
            False,
            "invalid_delegation_evidence",
        )

    def test_privilege_unions_are_not_reduced(self):
        protected = replace(
            TARGET, permissions=BUSINESS | F({"users:edit"}), role_ids=F({"r-custom", "r-business"})
        )
        self.check(fixture(target=protected), False, "protected_peer")
        peer = replace(TARGET, permissions=ADMIN.permissions, role_ids=F({"r-admin"}))
        self.check(fixture(target=peer), False, "protected_peer")
        incomparable = replace(TARGET, permissions=BUSINESS | F({"security_settings:view"}))
        self.check(fixture(target=incomparable), False, "incomparable_privileges")
        mixed = replace(
            ADMIN,
            permissions=ADMIN.permissions | F({"security_settings:view"}),
            role_ids=F({"r-admin", "r-custom"}),
        )
        self.check(fixture(actor=mixed, target=incomparable), True)
        # Losing actor business permissions during a capability intersection
        # would deny this ordinary target, so this proves they are retained.
        original = fixture()
        self.check(original, True)
        self.assertIsNone(original[0].actor.administrative_scope)
        self.assertEqual(original[0].actor.permissions, ADMIN.permissions)

    def test_root_self_and_mfa_guards(self):
        self.check(fixture(target=replace(TARGET, is_root=True)), False, "protected_root")
        self.check(
            fixture(actor=ROOT, target=replace(TARGET, is_root=True)), False, "protected_root"
        )
        self.check(fixture(target=replace(TARGET, role_ids=F({"r-root"}))), False, "protected_root")
        self.check(
            fixture(target=replace(TARGET, identity=ADMIN.identity)), False, "self_administration"
        )
        values = fixture()
        self.check(
            (replace(values[0], recent_mfa=False), *values[1:]), False, "recent_mfa_required"
        )
        root = fixture(actor=ROOT)
        result = self.check(root, True)
        self.assertEqual(result.obligations, ("recent_mfa", "audit", "invalidate_security"))
        self.check((replace(root[0], recent_mfa=False), *root[1:]), False, "recent_mfa_required")
        self.check((*root[:3], None), False, "invalid_registry")
        _, _, evidence, _ = fixture()
        self.check((root[0], root[1], evidence, root[3]), False, "unexpected_delegation_evidence")

    def test_unknown_role_permissions_and_policy(self):
        for change in (
            {"permissions": ADMIN.permissions | F({"future:read"})},
            {"permissions": ADMIN.permissions | F({"audit:read"})},
            {"role_ids": F({"missing-role"})},
        ):
            self.check(fixture(actor=replace(ADMIN, **change)), False, "invalid_evidence")
        for policy in (None, {}, replace(POLICY, business_role_ids=F({"missing-role"}))):
            self.check(fixture(), False, "invalid_evidence", policy)

    def test_recovery_is_not_part_of_routine_delegation(self):
        request, context, evidence, registry = fixture()
        for action, key in (
            ("user.reset_password", "users:reset_password"),
            ("user.reset_mfa", "users:reset_mfa"),
            ("user.disable_mfa", "users:disable_mfa"),
            ("user.force_password_change", "users:force_password_change"),
        ):
            actor = replace(ADMIN, permissions=ADMIN.permissions | F({key, "users:administer"}))
            value = replace(request, actor=actor, action=action)
            self.check(
                (value, replace(context, action=action), evidence, registry),
                False,
                "non_delegable_action",
            )

    def test_malformed_and_ambiguous_registries(self):
        request, context, evidence, registry = fixture()
        for value in (
            None,
            {},
            replace(registry, grants=[]),
            replace(registry, authorization_epoch=True),
            replace(registry, actor_generation=-1),
        ):
            self.check((request, context, evidence, value), False, "invalid_registry")
        self.check(
            (
                request,
                context,
                evidence,
                replace(registry, grants=(*registry.grants, registry.grants[0])),
            ),
            False,
            "ambiguous_registry",
        )
        self.check(
            (request, context, evidence, replace(registry, grants=())), False, "unknown_delegation"
        )
        for change, reason in (
            ({"organization_id": "org-b"}, "organization_mismatch"),
            ({"subject_id": "other"}, "actor_mismatch"),
        ):
            grant = replace(registry.grants[0], **change)
            self.check(
                (request, context, evidence, replace(registry, grants=(grant,))), False, reason
            )

    def test_malformed_context_and_grants(self):
        request, context, evidence, registry = fixture()
        for change in (
            {"organization_id": ""},
            {"authorization_epoch": True},
            {"actor_generation": True},
            {"old_departments": set()},
            {"policy_revision": " revision "},
        ):
            self.check(
                (request, replace(context, **change), evidence, registry), False, "invalid_context"
            )
        self.check((request, None, evidence, registry), False, "invalid_context")
        for change in (
            {"version": True},
            {"version": 0},
            {"departments": F()},
            {"grantor_is_active_root": 1},
            {"delegation_id": ""},
            {"expires_at": NOW - timedelta(days=2)},
        ):
            grant = replace(registry.grants[0], **change)
            self.check(
                (request, context, evidence, replace(registry, grants=(grant,))),
                False,
                "invalid_grant",
            )
        for change in ({"cutoff": NOW.replace(tzinfo=None)}, {"cutoff": "timestamp"}):
            self.check(
                (request, replace(context, **change), evidence, registry),
                False,
                "invalid_timestamp",
            )

    def test_request_context_cannot_change_scope_or_identity(self):
        request, context, evidence, registry = fixture()
        for field, value, reason in (
            ("actor_id", "other", "actor_mismatch"),
            ("target_id", "other", "target_mismatch"),
            ("action", "user.enable", "action_mismatch"),
            ("old_departments", F({"a"}), "scope_binding_mismatch"),
            ("new_departments", F({"a"}), "scope_binding_mismatch"),
        ):
            self.check(
                (request, replace(context, **{field: value}), evidence, registry), False, reason
            )

    def test_empty_scope_and_safe_profile(self):
        self.check(fixture(target=replace(TARGET, departments=F())), False, "invalid_grant")
        request, context, evidence, registry = fixture("user.edit_profile")
        self.check(
            (replace(request, fields=F({"display_name", "email"})), context, evidence, registry),
            False,
            "unsafe_fields",
        )

    def test_adapter_result_format_requires_new_witnesses(self):
        request, context, evidence, registry = fixture()
        # Actual adapter dataclass types; synthetic data, no ORM/provider call.
        adapted = AdapterResult(
            Decision(True, "allowed"),
            replace(request, actor=replace(ADMIN, administrative_scope=TARGET.departments)),
            POLICY,
        )
        self.check((adapted.request, context, evidence, registry), True, policy=adapted.policy)
        self.check(
            (adapted.request, context, None, registry),
            False,
            "missing_delegation_evidence",
            policy=adapted.policy,
        )

    def test_contract_is_immutable_and_reasons_are_sanitized(self):
        request, context, evidence, registry = fixture()
        for value, field in (
            (context, "actor_id"),
            (registry, "actor_id"),
            (evidence, "binding"),
            (registry.grants[0], "delegation_id"),
        ):
            with self.assertRaises(FrozenInstanceError):
                setattr(value, field, "SYNTHETIC_PRIVATE_VALUE")
        decision = self.check(
            (
                request,
                context,
                replace(evidence, binding=replace(context, actor_id="SYNTHETIC_PRIVATE_VALUE")),
                registry,
            ),
            False,
            "actor_mismatch",
        )
        self.assertNotIn("SYNTHETIC_PRIVATE_VALUE", repr(decision))

    def test_pure_import_and_execution(self):
        source = Path(contract.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        imports = [
            node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
        ]
        self.assertTrue(
            all(
                isinstance(node, ast.ImportFrom)
                and node.module in {"dataclasses", "datetime", "authorization"}
                for node in imports
            )
        )
        isolated = types.ModuleType("app.domains.admin._isolated_contract")
        isolated.__package__ = "app.domains.admin"
        original_import = builtins.__import__

        def restricted(name, *args, **kwargs):
            if name not in {"dataclasses", "datetime", "authorization"}:
                raise AssertionError("Unexpected dependency")
            return original_import(name, *args, **kwargs)

        code = compile(source, "isolated-contract", "exec")
        request, context, evidence, registry = fixture()
        with (
            patch.dict(sys.modules, {isolated.__name__: isolated}),
            patch("builtins.open", side_effect=AssertionError("File read forbidden")),
            patch("builtins.__import__", side_effect=restricted),
        ):
            exec(code, isolated.__dict__)
            local_context = isolated.AuthorizationContext(**context.__dict__)
            grants = tuple(isolated.Grant(**grant.__dict__) for grant in registry.grants)
            local_registry = isolated.GrantRegistry(**{**registry.__dict__, "grants": grants})
            local_evidence = isolated.DelegationEvidence(
                local_context, evidence.required_capabilities, grants
            )
            self.assertTrue(
                isolated.authorize_delegated(
                    request, POLICY, local_context, local_evidence, local_registry
                ).allowed
            )

    def test_required_capabilities_are_closed_and_match_core(self):
        self.assertEqual(
            contract.CAPABILITIES,
            F(
                {
                    "users:view",
                    "users:create",
                    "users:edit",
                    "users:disable",
                    "users:assign_roles",
                    "users:assign_departments",
                }
            ),
        )
        for action, required in contract.REQUIRED_CAPABILITIES.items():
            self.assertEqual(required, REQUIRED[action])

    def test_registry_binds_actual_reviewed_role_policy(self):
        values = fixture()
        different = replace(POLICY, business_role_ids=F({"r-business"}))
        self.check(values, False, "policy_registry_mismatch", policy=different)
        self.check((*values[:3], replace(values[3], role_policy=None)), False, "invalid_registry")
        malformed = replace(POLICY, known_role_ids=set(POLICY.known_role_ids))
        self.check(
            (*values[:3], replace(values[3], role_policy=malformed)), False, "invalid_registry"
        )

    def test_malformed_evidence_and_prospective_generation(self):
        request, context, evidence, registry = fixture()
        self.check(
            (request, context, replace(evidence, binding=None), registry), False, "invalid_context"
        )
        self.check(
            (request, context, replace(evidence, selected_grants=[]), registry),
            False,
            "invalid_delegation_evidence",
        )
        self.check(
            (request, replace(context, target_generation=None), evidence, registry),
            False,
            "target_generation_mismatch",
        )
        grant = replace(registry.grants[0], grantor_id=request.actor.identity)
        self.check(
            (request, context, evidence, replace(registry, grants=(grant,))), False, "invalid_grant"
        )
        request, context, evidence, registry = fixture("user.create")
        self.check(
            (request, replace(context, target_generation=1), evidence, registry),
            False,
            "target_generation_mismatch",
        )


if __name__ == "__main__":
    result = unittest.main(exit=False)
    print(
        f"Witness decisions: {ContractTests.allowed_cases} allowed, {ContractTests.denied_cases} denied"
    )
    raise SystemExit(not result.result.wasSuccessful())
