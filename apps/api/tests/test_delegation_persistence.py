"""Disposable in-memory persistence tests; never execute the migration draft."""

import ast
import uuid
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import CheckConstraint, event, insert, text, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateTable
from test_rbac_authorization_adapter import ADMIN, BUSINESS, NOW, fixture, uid  # noqa: F401

from app.domains.admin.authorization import Policy, Principal, Request, RoleGrant, Target
from app.domains.admin.delegation_contract import (
    CAPABILITIES,
    AuthorizationContext,
    authorize_delegated,
)
from app.domains.admin.delegation_repository import DelegationRepository, ReviewedPolicyBinding
from app.models.entities import (
    ADMINISTRATIVE_CAPABILITIES,
    UserDepartmentAssignment,
)
from app.models.entities import (
    AdministrativeDelegation as Delegation,
)
from app.models.entities import (
    AdministrativeDelegationDepartment as Scope,
)
from app.models.entities import (
    OrganizationSecurityState as Org,
)


@pytest.fixture
def store(request):
    f = request.getfixturevalue("fixture")
    db = f.db
    db.connection().exec_driver_sql("PRAGMA foreign_keys=ON")
    assert db.scalar(text("PRAGMA foreign_keys")) == 1
    org = Org(
        organization_id=uid("organization"),
        authorization_version=1,
        policy_revision="persistence-1",
        registry_digest="a" * 64,
    )
    db.add(org)
    db.commit()
    pin = f.pin()
    policy = Policy(
        frozenset(role.role_id for role in pin.roles),
        pin.business_role_ids,
        pin.root_role_ids,
        immutable_role_ids=pin.builtin_role_ids,
    )
    binding = ReviewedPolicyBinding(org.policy_revision, org.registry_digest, policy)

    def grant(capability="users:view", departments=("a",), **overrides):
        values = dict(
            id=uuid.uuid4(),
            organization_id=org.organization_id,
            subject_user_id=f.users["actor"].id,
            capability=capability,
            granted_by_user_id=f.users["root"].id,
            created_at=NOW - timedelta(days=1),
            valid_from=NOW - timedelta(hours=1),
            expires_at=NOW + timedelta(hours=1),
            version=1,
            request_id=uuid.uuid4(),
        )
        values.update(overrides)
        value = Delegation(**values)
        value.departments = [
            Scope(organization_id=value.organization_id, department_id=f.departments[key].id)
            for key in departments
        ]
        db.add(value)
        db.commit()
        return value

    def context(action="user.view", old=("a",), new=None, actor="actor", target="target"):
        return AuthorizationContext(
            str(org.organization_id),
            str(f.users[actor].id),
            "prospective-user" if action == "user.create" else str(f.users[target].id),
            action,
            f.users[actor].security_generation,
            None if action == "user.create" else f.users[target].security_generation,
            frozenset(str(f.departments[key].id) for key in old),
            frozenset(str(f.departments[key].id) for key in (old if new is None else new)),
            org.authorization_version,
            binding.policy_revision,
            NOW,
        )

    yield SimpleNamespace(
        f=f,
        db=db,
        org=org,
        policy=policy,
        binding=binding,
        grant=grant,
        context=context,
        repo=DelegationRepository(db, org.organization_id),
    )


def assert_failure(result, reason):
    assert result.reason == reason
    assert result.registry is None


@pytest.mark.parametrize(
    "action,capabilities",
    [
        ("user.view", ("users:view",)),
        ("user.edit_profile", ("users:edit",)),
        ("user.disable", ("users:edit", "users:disable")),
        ("user.enable", ("users:edit", "users:disable")),
        ("user.assign_roles", ("users:edit", "users:assign_roles")),
        ("user.assign_departments", ("users:assign_departments",)),
        ("user.create", ("users:create", "users:assign_roles")),
    ],
)
def test_persistence_to_contract(store, action, capabilities):
    for capability in capabilities:
        store.grant(capability)
    ctx = store.context(action, old=() if action == "user.create" else ("a",), new=("a",))
    result = store.repo.evidence(ctx, store.binding)
    assert result.reason == "evidence_ready"
    assert len(result.evidence.selected_grants) == len(capabilities)
    actor = Principal(
        ctx.actor_id, False, ADMIN, frozenset({str(store.f.roles["admin"].id)}), None, frozenset()
    )
    target = Target(
        ctx.target_id,
        False,
        BUSINESS,
        frozenset({str(store.f.roles["business"].id)}),
        ctx.new_departments if action == "user.create" else ctx.old_departments,
    )
    kwargs = {}
    if action == "user.edit_profile":
        kwargs["fields"] = frozenset({"display_name"})
    if action in {"user.create", "user.assign_roles"}:
        kwargs["role_grants"] = (RoleGrant(str(store.f.roles["business"].id), BUSINESS),)
    if action in {"user.create", "user.assign_departments"}:
        kwargs.update(old_departments=ctx.old_departments, new_departments=ctx.new_departments)
    request = Request(actor, action, target, recent_mfa=True, **kwargs)
    assert authorize_delegated(request, store.policy, ctx, result.evidence, result.registry).allowed


def test_no_data_scope_fallback(store):
    result = store.repo.evidence(store.context(), store.binding)
    assert result.reason == "no_active_capability_grant"
    assert result.registry.grants == ()
    assert result.evidence is None


def test_no_partial_union_and_full_move(store):
    store.grant("users:assign_departments", ("a",))
    store.grant("users:assign_departments", ("b",))
    ctx = store.context("user.assign_departments", new=("b",))
    assert store.repo.evidence(ctx, store.binding).reason == "no_complete_capability_grant"
    value = store.grant("users:assign_departments", ("a", "b"))
    result = store.repo.evidence(ctx, store.binding)
    assert result.reason == "evidence_ready"
    assert result.evidence.selected_grants[0].delegation_id == str(value.id)


@pytest.mark.parametrize(
    "capability",
    ["*", "users:*", "users:delete", "users:reset_mfa", "devices:write", "users:view users:edit"],
)
def test_closed_capability_constraint(store, capability):
    with pytest.raises(IntegrityError):
        store.grant(capability)
    store.db.rollback()


@pytest.mark.parametrize(
    "field,value",
    [
        ("version", 0),
        ("valid_from", NOW + timedelta(days=2)),
        ("expires_at", NOW - timedelta(days=2)),
    ],
)
def test_version_and_validity_constraints(store, field, value):
    with pytest.raises(IntegrityError):
        store.grant(**{field: value})
    store.db.rollback()


@pytest.mark.parametrize("kind", ["missing", "duplicate", "inactive"])
def test_invalid_department_scope(store, kind):
    if kind == "inactive":
        store.f.departments["a"].status = "inactive"
        store.db.commit()
    with pytest.raises(ValueError):
        store.grant(
            departments=() if kind == "missing" else ("a", "a") if kind == "duplicate" else ("a",)
        )
    store.db.rollback()


def test_scope_composite_foreign_key_and_uniqueness(store):
    value = store.grant()
    for values in (
        dict(
            organization_id=store.org.organization_id,
            delegation_id=value.id,
            department_id=store.f.departments["a"].id,
        ),
        dict(
            organization_id=uid("wrong-organization"),
            delegation_id=value.id,
            department_id=store.f.departments["b"].id,
        ),
        dict(
            organization_id=store.org.organization_id,
            delegation_id=value.id,
            department_id=uid("unknown-department"),
        ),
    ):
        with pytest.raises(IntegrityError):
            store.db.execute(insert(Scope.__table__).values(**values))
            store.db.commit()
        store.db.rollback()


@pytest.mark.parametrize(
    "kind", ["root_subject", "nonroot_grantor", "inactive_grantor", "missing_subject"]
)
def test_root_and_reference_validation(store, kind):
    values = {}
    if kind == "root_subject":
        values["subject_user_id"] = store.f.users["root"].id
    if kind == "nonroot_grantor":
        values["granted_by_user_id"] = store.f.users["target"].id
    if kind == "inactive_grantor":
        store.f.users["root"].is_active = False
        store.db.commit()
    if kind == "missing_subject":
        values["subject_user_id"] = uid("unknown-user")
    with pytest.raises(ValueError):
        store.grant(**values)
    store.db.rollback()


def revoke(store, value):
    value.version = 2
    value.revoked_at = NOW
    value.revoked_by_user_id = store.f.users["root"].id
    value.revocation_reason_code = "root_revoked"
    store.db.commit()


def test_terminal_revocation_orm_and_raw_sql(store):
    value = store.grant()
    revoke(store, value)
    assert store.repo.lookup(store.context(), store.binding, str(value.id), 2).state == "revoked"
    assert (
        store.repo.lookup(store.context(), store.binding, str(value.id), 1).state
        == "version_mismatch"
    )
    value.revoked_at = None
    value.revoked_by_user_id = None
    value.revocation_reason_code = None
    value.version = 1
    with pytest.raises(ValueError):
        store.db.commit()
    store.db.rollback()
    with pytest.raises(IntegrityError):
        store.db.execute(
            update(Delegation.__table__)
            .where(Delegation.id == value.id)
            .values(
                revoked_at=None, revoked_by_user_id=None, revocation_reason_code=None, version=1
            )
        )
        store.db.commit()
    store.db.rollback()


@pytest.mark.parametrize("state", ["expired", "not_yet_valid", "inactive_reference"])
def test_stored_statuses(store, state):
    kwargs = {}
    if state == "expired":
        kwargs.update(valid_from=NOW - timedelta(hours=2), expires_at=NOW)
    if state == "not_yet_valid":
        kwargs.update(valid_from=NOW + timedelta(minutes=1), expires_at=NOW + timedelta(hours=1))
    value = store.grant(**kwargs)
    if state == "inactive_reference":
        store.f.users["root"].is_active = False
        store.db.commit()
    assert store.repo.lookup(store.context(), store.binding, str(value.id), 1).state == state
    assert store.repo.evidence(store.context(), store.binding).evidence is None


def test_missing_and_organization_versions(store):
    assert (
        store.repo.lookup(store.context(), store.binding, str(uid("absent-grant")), 1).state
        == "missing"
    )
    assert_failure(
        store.repo.read(replace(store.context(), authorization_epoch=2), store.binding),
        "authorization_epoch_mismatch",
    )
    assert_failure(
        DelegationRepository(store.db, uid("other-org")).read(store.context(), store.binding),
        "organization_mismatch",
    )
    assert_failure(
        store.repo.read(store.context(), replace(store.binding, registry_digest="b" * 64)),
        "registry_digest_mismatch",
    )
    assert_failure(
        store.repo.read(store.context(), replace(store.binding, policy_revision="wrong")),
        "policy_revision_mismatch",
    )


def test_organization_singleton_and_monotonic_version(store):
    store.db.add(
        Org(
            organization_id=uid("second-org"),
            authorization_version=1,
            policy_revision="x",
            registry_digest="a" * 64,
        )
    )
    with pytest.raises(IntegrityError):
        store.db.commit()
    store.db.rollback()
    store.org.authorization_version = 2
    store.db.commit()
    store.org.authorization_version = 1
    with pytest.raises(ValueError):
        store.db.commit()
    store.db.rollback()
    store.org.policy_revision = "new-policy"
    with pytest.raises(ValueError):
        store.db.commit()
    store.db.rollback()


@pytest.mark.parametrize(
    "kind", ["field", "append_scope", "change_scope", "delete_scope", "delete_grant"]
)
def test_immutable_grant_and_scope(store, kind):
    value = store.grant()
    with pytest.raises(ValueError):
        if kind == "field":
            value.expires_at = NOW + timedelta(days=3)
        if kind == "append_scope":
            value.departments.append(
                Scope(
                    organization_id=store.org.organization_id,
                    department_id=store.f.departments["b"].id,
                )
            )
        if kind == "change_scope":
            value.departments[0].department_id = store.f.departments["b"].id
        if kind == "delete_scope":
            store.db.delete(value.departments[0])
        if kind == "delete_grant":
            store.db.delete(value)
        store.db.commit()
    store.db.rollback()


def test_request_identifier_unique(store):
    value = store.grant()
    with pytest.raises(IntegrityError):
        store.grant(request_id=value.request_id)
    store.db.rollback()


def test_incomplete_stored_scope_fails_closed(store):
    # Core insert deliberately bypasses ORM validation to simulate bad stored data.
    store.db.execute(
        insert(Delegation.__table__).values(
            id=uid("incomplete-grant"),
            organization_id=store.org.organization_id,
            subject_user_id=store.f.users["actor"].id,
            capability="users:view",
            granted_by_user_id=store.f.users["root"].id,
            created_at=NOW - timedelta(days=1),
            valid_from=NOW - timedelta(hours=1),
            expires_at=NOW + timedelta(hours=1),
            version=1,
            request_id=uuid.uuid4(),
        )
    )
    store.db.commit()
    assert_failure(store.repo.read(store.context(), store.binding), "incomplete_grant_scope")


def test_source_only_selects_and_timezone(store):
    value = store.grant()
    assert value.expires_at.tzinfo is not None
    statements = []

    def record(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement.strip().split()[0].upper())

    event.listen(store.db.bind, "before_cursor_execute", record)
    try:
        result = store.repo.evidence(store.context(), store.binding)
    finally:
        event.remove(store.db.bind, "before_cursor_execute", record)
    assert result.reason == "evidence_ready" and statements and set(statements) == {"SELECT"}


def test_actor_target_generation_and_target_scope(store):
    assert_failure(
        store.repo.read(replace(store.context(), actor_generation=9), store.binding),
        "actor_generation_mismatch",
    )
    assert_failure(
        store.repo.read(replace(store.context(), target_generation=9), store.binding),
        "target_generation_mismatch",
    )
    store.db.add(
        UserDepartmentAssignment(
            user_id=store.f.users["target"].id, department_id=store.f.departments["b"].id
        )
    )
    store.db.commit()
    assert_failure(store.repo.read(store.context(), store.binding), "target_scope_mismatch")


def test_model_and_migration_structure_offline():
    assert frozenset(ADMINISTRATIVE_CAPABILITIES) == CAPABILITIES
    path = (
        Path(__file__).parents[1] / "migrations/versions/f4a83b29d610_administrative_delegations.py"
    )
    tree = ast.parse(path.read_text())
    literals = {
        node.targets[0].id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    }
    assert literals["revision"] == "f4a83b29d610" and literals["down_revision"] == "e6b4a92f7c31"
    upgrade = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "upgrade"
    )
    created = {
        ast.literal_eval(node.args[0]): node
        for node in ast.walk(upgrade)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "op"
        and node.func.attr == "create_table"
    }
    tables = [Org.__table__, Delegation.__table__, Scope.__table__]
    assert set(created) == {table.name for table in tables}
    for table in tables:
        call = created[table.name]
        columns = {
            ast.literal_eval(node.args[0])
            for node in call.args[1:]
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "Column"
        }
        assert columns == set(table.columns.keys())
        checks = {
            ast.literal_eval(node.args[0])
            for node in call.args[1:]
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "CheckConstraint"
        }
        assert checks == {
            str(constraint.sqltext)
            for constraint in table.constraints
            if isinstance(constraint, CheckConstraint)
        }
        foreign_keys = {
            (
                tuple(ast.literal_eval(node.args[0])),
                tuple(ast.literal_eval(node.args[1])),
                next(
                    (ast.literal_eval(key.value) for key in node.keywords if key.arg == "ondelete"),
                    None,
                ),
            )
            for node in call.args[1:]
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "ForeignKeyConstraint"
        }
        assert foreign_keys == {
            (
                tuple(column.name for column in constraint.columns),
                tuple(element.target_fullname for element in constraint.elements),
                constraint.ondelete,
            )
            for constraint in table.foreign_key_constraints
        }
        uniques = {
            tuple(ast.literal_eval(value) for value in node.args)
            for node in call.args[1:]
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "UniqueConstraint"
        }
        assert uniques == {
            tuple(column.name for column in constraint.columns)
            for constraint in table.constraints
            if constraint.__class__.__name__ == "UniqueConstraint"
        }
        # Compilation only: no PostgreSQL connection and no migration function call.
        assert "CREATE TABLE" in str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert not any(
        isinstance(node, ast.Attribute)
        and node.attr in {"bulk_insert", "add_column", "alter_column"}
        for node in ast.walk(upgrade)
    )
    sql_drafts = [
        ast.literal_eval(node.args[0])
        for node in ast.walk(upgrade)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "op"
        and node.func.attr == "execute"
    ]
    assert len(sql_drafts) == 4
    assert all(sql.lstrip().upper().startswith("CREATE ") for sql in sql_drafts)
    assert not any(
        term in sql.upper()
        for sql in sql_drafts
        for term in ("INSERT INTO", "UPDATE USERS", "ROLE_PERMISSIONS", "USER_ROLES")
    )


def test_raw_epoch_cannot_decrease(store):
    store.org.authorization_version = 2
    store.db.commit()
    with pytest.raises(IntegrityError):
        store.db.execute(update(Org.__table__).values(authorization_version=1))
        store.db.commit()
    store.db.rollback()


@pytest.mark.parametrize("reason", [None, "unreviewed-reason"])
def test_revocation_reason_required_and_closed(store, reason):
    value = store.grant()
    value.version = 2
    value.revoked_at = NOW
    value.revoked_by_user_id = store.f.users["root"].id
    value.revocation_reason_code = reason
    with pytest.raises(IntegrityError):
        store.db.commit()
    store.db.rollback()


def test_lookup_malformed_and_stale_evidence(store):
    assert (
        store.repo.lookup(store.context(), store.binding, "not-a-uuid", 1).state == "invalid_lookup"
    )
    value = store.grant()
    old = store.repo.evidence(store.context(), store.binding)
    revoke(store, value)
    current = store.repo.read(store.context(), store.binding)
    # Same context, but an old selected version can never match current records.
    assert current.registry.grants[0].version == 2
    assert old.evidence.selected_grants[0].version == 1


@pytest.mark.parametrize(
    "kind,reason",
    [
        ("digest", "invalid_policy_binding"),
        ("policy", "invalid_policy_binding"),
        ("context", "invalid_context"),
        ("naive", "invalid_cutoff"),
    ],
)
def test_malformed_provider_input(store, kind, reason):
    binding = store.binding
    context = store.context()
    if kind == "digest":
        binding = replace(binding, registry_digest="g" * 64)
    if kind == "policy":
        binding = replace(binding, role_policy=None)
    if kind == "context":
        context = None
    if kind == "naive":
        context = replace(context, cutoff=NOW.replace(tzinfo=None))
    first = store.repo.read(context, binding)
    second = store.repo.read(context, binding)
    assert_failure(first, reason)
    assert first == second


def test_current_inactive_department_blocks_authority(store):
    store.grant()
    store.f.departments["a"].status = "inactive"
    store.db.commit()
    assert_failure(
        store.repo.read(store.context(), store.binding), "inactive_or_unknown_department"
    )


def test_empty_anchor_means_no_authority(store):
    # Separate disposable memory schema, not a migration or anchor provisioner.
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.core.database import Base

    engine = create_engine("sqlite+pysqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as session:
            assert_failure(
                DelegationRepository(session, store.org.organization_id).read(
                    store.context(), store.binding
                ),
                "organization_unconfigured",
            )
    finally:
        engine.dispose()


def test_overlapping_partial_scopes_do_not_authorize_move(store):
    store.grant("users:assign_departments", ("a", "b"))
    store.grant("users:assign_departments", ("b", "c"))
    assert (
        store.repo.evidence(
            store.context("user.assign_departments", new=("b", "c")), store.binding
        ).reason
        == "no_complete_capability_grant"
    )


def test_root_reference_without_issuing_a_grant(store):
    ctx = store.context(actor="root")
    result = store.repo.evidence(ctx, store.binding)
    assert (
        result.reason == "root_reference_ready"
        and result.evidence is None
        and not result.registry.grants
    )


def test_provider_does_not_bypass_protected_target(store):
    store.grant()
    store.f.users["target"].is_super_admin = True
    store.db.commit()
    ctx = store.context()
    result = store.repo.evidence(ctx, store.binding)
    assert result.reason == "evidence_ready"
    request = Request(
        Principal(
            ctx.actor_id,
            False,
            ADMIN,
            frozenset({str(store.f.roles["admin"].id)}),
            None,
            frozenset(),
        ),
        "user.view",
        Target(
            ctx.target_id,
            store.f.users["target"].is_super_admin,
            BUSINESS,
            frozenset({str(store.f.roles["business"].id)}),
            ctx.old_departments,
        ),
    )
    decision = authorize_delegated(request, store.policy, ctx, result.evidence, result.registry)
    assert not decision.allowed and decision.reason == "protected_root"


def test_underlying_role_permission_still_required(store):
    store.grant()
    ctx = store.context()
    result = store.repo.evidence(ctx, store.binding)
    request = Request(
        Principal(
            ctx.actor_id,
            False,
            BUSINESS,
            frozenset({str(store.f.roles["business"].id)}),
            None,
            frozenset(),
        ),
        "user.view",
        Target(
            ctx.target_id,
            False,
            BUSINESS,
            frozenset({str(store.f.roles["business"].id)}),
            ctx.old_departments,
        ),
    )
    assert result.reason == "evidence_ready"
    assert (
        authorize_delegated(request, store.policy, ctx, result.evidence, result.registry).reason
        == "missing_permission"
    )
