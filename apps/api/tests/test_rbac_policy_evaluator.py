"""Standalone offline tests: run directly with Python; no API conftest required."""

import ast
import builtins
import importlib.util
import sys
import types
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "app/domains/admin/authorization.py"
SPEC = importlib.util.spec_from_file_location("offline_rbac_policy", SOURCE)
policy_module = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = policy_module
SPEC.loader.exec_module(policy_module)
Principal = policy_module.Principal
Target = policy_module.Target
Policy = policy_module.Policy
RoleGrant = policy_module.RoleGrant
Request = policy_module.Request
RecoveryDelegation = policy_module.RecoveryDelegation
evaluate = policy_module.evaluate
F = frozenset
POLICY = Policy(
    F(
        {
            "r-root",
            "r-admin",
            "r-security",
            "r-department",
            "r-monitoring",
            "r-audit",
            "r-business",
            "r-custom",
        }
    ),
    F({"r-business", "r-custom"}),
    F({"r-root"}),
    immutable_role_ids=F({"r-admin", "r-security", "r-department", "r-monitoring", "r-audit"}),
)
BUSINESS = F({"employees:view", "devices:view"})
ADMIN = Principal(
    "actor-a",
    False,
    BUSINESS
    | F(
        {
            "users:view",
            "users:create",
            "users:edit",
            "users:disable",
            "users:assign_roles",
            "users:assign_departments",
        }
    ),
    F({"r-admin"}),
    F({"d-a", "d-b"}),
    F({"d-a", "d-b"}),
)
ROOT = Principal("actor-root", True, F(), F({"r-root"}), F(), F())
SECURITY = Principal(
    "actor-security",
    False,
    BUSINESS
    | F({"users:view", "security_settings:view", "security_settings:configure", "audit_logs:view"}),
    F({"r-security"}),
    F({"d-a"}),
    F({"d-a"}),
)
ORDINARY = Target("target-a", False, BUSINESS, F({"r-business"}), F({"d-a"}))
GRANT = RoleGrant("r-business", BUSINESS)


def request(action, actor=ADMIN, target=ORDINARY, **kwargs):
    return Request(actor, action, target, recent_mfa=True, **kwargs)


class PolicyTests(unittest.TestCase):
    allowed_cases = 0
    denied_cases = 0

    def check(self, value, allowed, reason="allowed", policy=POLICY):
        decision = evaluate(value, policy)
        self.assertEqual(decision.allowed, allowed, (value.action, decision))
        self.assertEqual(decision.reason, reason)
        self.assertEqual(evaluate(value, policy), decision)
        if allowed:
            type(self).allowed_cases += 1
        else:
            type(self).denied_cases += 1
            self.assertEqual(decision.obligations, ())
        return decision

    def test_administrator_routine_matrix(self):
        cases = [
            request("user.view"),
            request("user.edit_profile", fields=F({"display_name"})),
            request("user.disable"),
            request("user.enable"),
            request(
                "user.assign_departments",
                old_departments=ORDINARY.departments,
                new_departments=F({"d-b"}),
            ),
            request("user.assign_roles", role_grants=(GRANT,)),
            request(
                "user.create",
                old_departments=F(),
                new_departments=ORDINARY.departments,
                role_grants=(GRANT,),
            ),
        ]
        for value in cases:
            with self.subTest(action=value.action):
                self.check(value, True)

    def test_administrator_sensitive_matrix(self):
        for action in policy_module.RECOVERY:
            self.check(request(action), False, "missing_permission")
        for action in ("user.delete", "user.edit_security"):
            self.check(request(action), False, "root_required")
        for action in ("role.create", "role.edit", "role.delete"):
            self.check(request(action, target=None), False, "root_required")
        self.check(request("security.configure", target=None), False, "missing_permission")

    def test_root_positive_and_protected_paths(self):
        for action in ("user.delete", "user.disable", "user.enable", *policy_module.RECOVERY):
            self.check(request(action, ROOT), True)
        self.check(request("user.edit_security", ROOT, fields=F({"email"})), True)
        self.check(request("user.view", ROOT, replace(ORDINARY, departments=F())), True)
        for action in ("role.create", "role.edit", "role.delete", "security.configure"):
            kwargs = {"role_id": "r-custom"} if action in {"role.edit", "role.delete"} else {}
            result = self.check(request(action, ROOT, target=None, **kwargs), True)
            self.assertIn("audit", result.obligations)
            self.assertIn("recent_mfa", result.obligations)
        for actor in (ROOT, ADMIN):
            self.check(
                request("user.view", actor, replace(ORDINARY, is_root=True)),
                False,
                "protected_root",
            )
            self.check(
                request("user.disable", actor, replace(ORDINARY, role_ids=F({"r-root"}))),
                False,
                "protected_root",
            )
        self.check(
            request("user.delete", ROOT, replace(ORDINARY, identity=ROOT.identity)),
            False,
            "self_administration",
        )
        root_grant = RoleGrant("r-root", F())
        self.check(
            request("user.assign_roles", ROOT, role_grants=(root_grant,)),
            False,
            "protected_root_role",
        )

    def test_fresh_mfa_and_audit_obligations(self):
        for actor in (ADMIN, ROOT):
            value = request("user.disable", actor)
            self.check(replace(value, recent_mfa=False), False, "recent_mfa_required")
            self.assertEqual(
                self.check(value, True).obligations, ("recent_mfa", "audit", "invalidate_security")
            )
        self.assertEqual(
            self.check(replace(request("user.view"), recent_mfa=False), True).obligations, ()
        )

    def test_protected_equal_and_incomparable_targets(self):
        for keys in (
            F({"users:administer"}),
            ADMIN.permissions,
            SECURITY.permissions,
            F({"roles:edit"}),
            F({"agents:configure"}),
        ):
            self.check(
                request("user.disable", target=replace(ORDINARY, permissions=keys)),
                False,
                "protected_peer",
            )
        self.check(
            request(
                "user.edit_profile",
                target=replace(ORDINARY, permissions=F({"security_settings:view"})),
                fields=F({"display_name"}),
            ),
            False,
            "incomparable_privileges",
        )
        extra = replace(POLICY, extra_protected_permissions=F({"employees:view"}))
        self.check(request("user.disable"), False, "protected_peer", extra)
        self.check(
            request("user.view", target=replace(ORDINARY, permissions=ADMIN.permissions)), True
        )

    def test_custom_mixed_roles_and_no_name_authority(self):
        custom = replace(ADMIN, role_ids=F({"r-custom"}))
        self.check(request("user.disable", custom), True)
        mixed = replace(custom, role_ids=F({"r-custom", "r-business"}))
        self.check(request("user.assign_roles", mixed, role_grants=(GRANT,)), True)
        self.check(
            request("user.disable", replace(ADMIN, permissions=F({"users:view"}))),
            False,
            "missing_permission",
        )
        self.check(
            request("user.disable", replace(ADMIN, role_ids=F({"Administrator"}))),
            False,
            "invalid_evidence",
        )
        self.check(
            request(
                "user.disable",
                target=replace(
                    ORDINARY,
                    permissions=BUSINESS | F({"users:reset_mfa"}),
                    role_ids=F({"r-custom", "r-business"}),
                ),
            ),
            False,
            "protected_peer",
        )

    def test_scope_boundaries_and_data_is_not_administrative(self):
        for scope in (None, F(), F({"d-b"})):
            self.check(
                request("user.disable", replace(ADMIN, administrative_scope=scope)),
                False,
                "outside_administrative_scope",
            )
        for departments in (F(), F({"d-a", "d-c"}), F({"d-c"})):
            self.check(
                request("user.disable", target=replace(ORDINARY, departments=departments)),
                False,
                "outside_administrative_scope",
            )
        self.check(
            request("user.disable", target=replace(ORDINARY, departments=F({"d-a", "d-b"}))), True
        )
        for new in (F(), F({"d-c"}), F({"d-a", "d-c"})):
            self.check(
                request(
                    "user.assign_departments",
                    old_departments=ORDINARY.departments,
                    new_departments=new,
                ),
                False,
                "outside_administrative_scope",
            )
        for old, new in (
            (None, F({"d-a"})),
            (F({"d-b"}), F({"d-a"})),
            (ORDINARY.departments, None),
        ):
            self.check(
                request("user.assign_departments", old_departments=old, new_departments=new),
                False,
                "ambiguous_scope_change",
            )
        self.check(
            request("user.disable", old_departments=ORDINARY.departments),
            False,
            "unexpected_scope_change",
        )

    def test_self_administration(self):
        target = replace(ORDINARY, identity=ADMIN.identity)
        for action in (
            "user.disable",
            "user.enable",
            "user.assign_roles",
            "user.assign_departments",
            "user.reset_mfa",
            "user.edit_profile",
        ):
            self.check(request(action, target=target), False, "self_administration")
        self.check(request("user.view", target=target), True)

    def test_role_grants_and_create_union(self):
        for value in (
            request("user.assign_roles"),
            request("user.create", old_departments=F(), new_departments=ORDINARY.departments),
        ):
            self.check(value, False, "missing_role_grants")
        for key in (
            "users:edit",
            "users:reset_mfa",
            "users:assign_roles",
            "roles:edit",
            "agents:configure",
        ):
            grant = RoleGrant("r-custom", F({key}))
            self.check(
                request("user.assign_roles", role_grants=(grant,)), False, "non_delegable_grant"
            )
        self.check(
            request(
                "user.assign_roles",
                role_grants=(RoleGrant("r-custom", F({"security_settings:view"})),),
            ),
            False,
            "grant_exceeds_authority",
        )
        self.check(
            request("user.assign_roles", role_grants=(RoleGrant("r-audit", BUSINESS),)),
            False,
            "non_delegable_grant",
        )
        value = request(
            "user.create",
            old_departments=F(),
            new_departments=ORDINARY.departments,
            role_grants=(RoleGrant("r-business", F()),),
        )
        self.check(value, False, "inconsistent_role_union")
        self.check(
            replace(
                value, role_grants=(GRANT,), target=replace(ORDINARY, role_ids=F({"r-custom"}))
            ),
            False,
            "inconsistent_role_union",
        )
        self.check(
            request(
                "user.create", old_departments=F(), new_departments=F({"d-b"}), role_grants=(GRANT,)
            ),
            False,
            "ambiguous_scope_change",
        )
        self.check(request("user.disable", role_grants=(GRANT,)), False, "unexpected_role_grants")
        self.check(
            request("user.assign_roles", role_grants=(GRANT, GRANT)), False, "invalid_evidence"
        )

    def test_safe_profile_fields(self):
        for fields in (
            F(),
            F({"email"}),
            F({"display_name", "email"}),
            F({"two_factor_required"}),
            F({"password_never_expires"}),
            F({"role_ids"}),
        ):
            self.check(request("user.edit_profile", fields=fields), False, "unsafe_fields")
        self.check(request("user.disable", fields=F({"email"})), False, "unexpected_fields")
        self.check(
            request("user.edit_security", ROOT, fields=F({"role_ids"})), False, "unsafe_fields"
        )

    def test_recovery_delegation_matrix(self):
        for action, key in policy_module.RECOVERY.items():
            with self.subTest(action=action):
                self.check(request(action, SECURITY), False, "missing_permission")
                actor = replace(SECURITY, permissions=SECURITY.permissions | F({key}))
                delegation = RecoveryDelegation(
                    "approver-root",
                    True,
                    actor.identity,
                    ORDINARY.identity,
                    action,
                    ORDINARY.departments,
                )
                value = request(action, actor, delegation=delegation)
                self.check(value, True)
                self.check(replace(value, delegation=None), False, "root_delegation_required")
                for change in (
                    {"approver_is_root": False},
                    {"approver_id": actor.identity},
                    {"approver_id": ORDINARY.identity},
                    {"actor_id": "other-actor"},
                    {"target_id": "other-target"},
                    {"action": "user.delete"},
                    {"departments": F({"d-a", "d-b"})},
                ):
                    self.check(
                        replace(value, delegation=replace(delegation, **change)),
                        False,
                        "root_delegation_required",
                    )
                self.check(
                    replace(value, target=replace(ORDINARY, permissions=SECURITY.permissions)),
                    False,
                    "protected_peer",
                )
                self.check(
                    replace(value, target=replace(ORDINARY, departments=F({"d-c"}))),
                    False,
                    "outside_administrative_scope",
                )
                self.check(replace(value, actor=SECURITY), False, "missing_permission")
        self.check(request("user.disable", delegation=delegation), False, "unexpected_delegation")

    def test_legacy_and_unknown_permissions(self):
        legacy = replace(SECURITY, permissions=SECURITY.permissions | F({"users:administer"}))
        for action in policy_module.RECOVERY:
            self.check(request(action, legacy), False, "missing_permission")
        for key in (*policy_module.LEGACY_ALIASES, "users:*", "future:write", "users:reset_2fa"):
            self.check(
                request("user.disable", replace(ADMIN, permissions=ADMIN.permissions | F({key}))),
                False,
                "invalid_evidence",
            )
            self.check(
                request("user.disable", ROOT, replace(ORDINARY, permissions=BUSINESS | F({key}))),
                False,
                "invalid_evidence",
            )
        self.check(
            request("user.disable", role_grants=(RoleGrant("r-custom", F({"future:write"})),)),
            False,
            "invalid_evidence",
        )

    def test_department_and_monitoring_bounded_operations(self):
        manager = Principal(
            "actor-dept",
            False,
            BUSINESS | F({"employees:edit", "devices:edit"}),
            F({"r-department"}),
            None,
            F({"d-a", "d-b"}),
        )
        for action in ("employee.edit", "device.edit"):
            self.check(request(action, manager), True)
            self.check(
                request(
                    action,
                    manager,
                    old_departments=ORDINARY.departments,
                    new_departments=F({"d-b"}),
                ),
                True,
            )
            self.check(
                request(
                    action,
                    manager,
                    old_departments=ORDINARY.departments,
                    new_departments=F({"d-c"}),
                ),
                False,
                "outside_data_scope",
            )
            for departments in (F(), F({"d-a", "d-c"})):
                self.check(
                    request(action, manager, replace(ORDINARY, departments=departments)),
                    False,
                    "outside_data_scope",
                )
            self.check(
                request(action, replace(manager, data_scope=None)), False, "outside_data_scope"
            )
        for action in ("employee.create", "employee.delete", "device.enroll", "agent.configure"):
            self.check(request(action, manager), False, "unsupported_action")
        self.check(request("user.disable", manager), False, "missing_permission")
        monitoring = replace(
            manager,
            identity="actor-monitor",
            role_ids=F({"r-monitoring"}),
            permissions=manager.permissions | F({"activity:view"}),
        )
        for action in ("employee.edit", "device.edit", "monitoring.view"):
            self.check(request(action, monitoring), True)
        for action in policy_module.RECOVERY:
            self.check(request(action, monitoring), False, "missing_permission")
        self.check(
            request("security.configure", monitoring, target=None), False, "missing_permission"
        )

    def test_auditor_and_security_settings(self):
        auditor = replace(
            ADMIN,
            identity="actor-audit",
            permissions=BUSINESS | F({"users:view", "security_settings:view"}),
            role_ids=F({"r-audit"}),
        )
        self.check(request("user.view", auditor), True)
        for action in ("user.disable", "user.create", "user.edit_profile", *policy_module.RECOVERY):
            self.check(request(action, auditor), False, "missing_permission")
        self.check(request("security.configure", auditor, target=None), False, "missing_permission")
        self.check(request("security.configure", SECURITY, target=None), True)
        for action in ("role.create", "role.edit", "role.delete"):
            self.check(request(action, SECURITY, target=None), False, "root_required")

    def test_missing_and_malformed_evidence(self):
        value = request("user.disable")
        for change in (
            {"actor": None},
            {"actor": {}},
            {"recent_mfa": 1},
            {"action": None},
            {"fields": {"display_name"}},
            {"role_grants": []},
            {"old_departments": ["d-a"]},
            {"new_departments": "d-a"},
            {"delegation": {}},
            {"target": {}},
        ):
            self.check(replace(value, **change), False, "invalid_evidence")
        for change in (
            {"identity": ""},
            {"identity": " actor "},
            {"is_root": "false"},
            {"is_root": 1},
            {"permissions": {"users:edit"}},
            {"permissions": F({1})},
            {"role_ids": F({"missing-role"})},
            {"role_ids": F()},
            {"administrative_scope": []},
            {"data_scope": F({None})},
        ):
            self.check(replace(value, actor=replace(ADMIN, **change)), False, "invalid_evidence")
        for change in (
            {"identity": None},
            {"role_ids": F({"missing-role"})},
            {"role_ids": F()},
            {"departments": None},
            {"is_root": 0},
        ):
            self.check(
                replace(value, target=replace(ORDINARY, **change)), False, "invalid_evidence"
            )
        for policy in (
            None,
            {},
            replace(POLICY, known_role_ids=None),
            replace(POLICY, business_role_ids=F({"missing-role"})),
            replace(POLICY, extra_protected_permissions=F({"unknown:edit"})),
            replace(POLICY, business_role_ids=F({"r-root"})),
        ):
            self.check(value, False, "invalid_evidence", policy)
        self.assertFalse(evaluate(None, POLICY).allowed)
        self.assertFalse(evaluate({}, POLICY).allowed)
        self.check(replace(value, target=None), False, "missing_target")
        self.check(request("security.configure", ROOT), False, "unexpected_target")
        self.check(request("typo.action", ROOT), False, "unsupported_action")

    def test_purity_and_reason_secrecy(self):
        source = SOURCE.read_text(encoding="utf-8")
        tree = ast.parse(source)
        imports = [
            node for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
        ]
        self.assertTrue(
            all(
                isinstance(node, ast.ImportFrom) and node.module == "dataclasses"
                for node in imports
            )
        )
        module = types.ModuleType("isolated_rbac_no_io")
        code = compile(source, str(SOURCE), "exec")
        original_import = builtins.__import__

        def restricted_import(name, *args, **kwargs):
            if name != "dataclasses":
                raise AssertionError("Non-stdlib policy import forbidden")
            return original_import(name, *args, **kwargs)

        with (
            patch.dict(sys.modules, {module.__name__: module}),
            patch("builtins.open", side_effect=AssertionError("File access forbidden")),
            patch("builtins.__import__", side_effect=restricted_import),
        ):
            exec(code, module.__dict__)
            principal = module.Principal(
                "synthetic-private-actor", False, F({"users:view"}), F({"r-audit"}), F({"d-a"}), F()
            )
            target = module.Target("synthetic-private-target", False, F(), F(), F({"d-a"}))
            config = module.Policy(
                POLICY.known_role_ids, POLICY.business_role_ids, POLICY.root_role_ids
            )
            decision = module.evaluate(module.Request(principal, "user.disable", target), config)
            self.assertFalse(decision.allowed)
            self.assertNotIn("synthetic-private", repr(decision))

    def test_role_target_and_delegation_evidence(self):
        for action in ("role.edit", "role.delete"):
            self.check(request(action, ROOT, target=None), False, "missing_role_target")
            for role_id in ("r-root", "r-admin", "r-audit"):
                self.check(
                    request(action, ROOT, target=None, role_id=role_id), False, "protected_role"
                )
        self.check(request("user.disable", role_id="r-custom"), False, "unexpected_role_target")
        self.check(
            request("role.edit", ROOT, target=None, role_id="unknown"), False, "invalid_evidence"
        )
        self.check(
            request("user.disable", replace(ROOT, permissions=F({"unknown:permission"}))),
            False,
            "invalid_evidence",
        )
        delegation = RecoveryDelegation(
            "root-approver",
            True,
            SECURITY.identity,
            ORDINARY.identity,
            "user.reset_mfa",
            ORDINARY.departments,
        )
        for change in (
            {"approver_is_root": 1},
            {"approver_id": ""},
            {"departments": []},
            {"action": None},
        ):
            self.check(
                request("user.reset_mfa", SECURITY, delegation=replace(delegation, **change)),
                False,
                "invalid_evidence",
            )

    def test_catalog_snapshot_without_importing_application(self):
        # Inspect literals only; do not execute or import service/settings code.
        service = SOURCE.parents[1] / "auth/service.py"
        tree = ast.parse(service.read_text(encoding="utf-8"))
        base = next(
            node.value
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "BASE_PERMISSIONS"
                for target in node.targets
            )
        )
        domains = ast.literal_eval(base.generators[0].iter.func.value)
        canonical = F(
            f"{domain}:{operation}"
            for domain, operations in domains.items()
            for operation in operations
        )
        granular = F(
            {
                "users:disable",
                "users:assign_roles",
                "users:assign_departments",
                "users:reset_password",
                "users:reset_mfa",
                "users:disable_mfa",
                "users:force_password_change",
            }
        )
        self.assertEqual(policy_module.KNOWN_PERMISSIONS, canonical | granular)
        aliases = next(
            node.value
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "LEGACY_PERMISSION_EQUIVALENTS"
                for target in node.targets
            )
        )
        self.assertEqual(policy_module.LEGACY_ALIASES, F(ast.literal_eval(aliases)))


if __name__ == "__main__":
    result = unittest.main(exit=False)
    print(
        f"Policy decisions: {PolicyTests.allowed_cases} allowed, {PolicyTests.denied_cases} denied"
    )
    raise SystemExit(not result.result.wasSuccessful())
