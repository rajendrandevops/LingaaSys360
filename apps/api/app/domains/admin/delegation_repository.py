"""Unused SELECT-only delegation persistence reader; not an authorization service.

The injected session, organization and reviewed policy binding are server-owned.
No engine, scope fallback, grant mutation, approval or session is created here.
The caller still needs authentication, the witness gateway and a locked mutation
transaction. SQLite tests do not qualify those PostgreSQL requirements.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select

from app.models.entities import (
    AdministrativeDelegation,
    AdministrativeDelegationDepartment,
    Department,
    OrganizationSecurityState,
    User,
    UserDepartmentAssignment,
)

from .authorization import KNOWN_PERMISSIONS, Policy
from .delegation_contract import (
    CAPABILITIES,
    REQUIRED_CAPABILITIES,
    AuthorizationContext,
    DelegationEvidence,
    Grant,
    GrantRegistry,
)


@dataclass(frozen=True)
class ReviewedPolicyBinding:
    """Server-reviewed manifest reference; a matching string is not its provenance."""

    policy_revision: str
    registry_digest: str
    role_policy: Policy


@dataclass(frozen=True)
class GrantStatus:
    delegation_id: str
    state: str
    record: Grant | None


@dataclass(frozen=True)
class ReadResult:
    reason: str
    registry: GrantRegistry | None = None
    statuses: tuple[GrantStatus, ...] = ()
    actor_is_root: bool = False


@dataclass(frozen=True)
class EvidenceResult:
    reason: str
    registry: GrantRegistry | None = None
    evidence: DelegationEvidence | None = None
    statuses: tuple[GrantStatus, ...] = ()


class _Invalid(Exception):
    pass


def _require(value, reason):
    if not value:
        raise _Invalid(reason)


def _id(value):
    try:
        return type(value) is str and str(uuid.UUID(value)) == value
    except ValueError:
        return False


def _ids(values):
    return type(values) is frozenset and all(_id(value) for value in values)


class DelegationRepository:
    def __init__(self, session, organization_id: uuid.UUID):
        self.session = session
        self.organization_id = organization_id

    def read(self, context: AuthorizationContext, binding: ReviewedPolicyBinding) -> ReadResult:
        """Return stored records/status, never an allow/deny authorization decision."""
        try:
            with self.session.no_autoflush:
                return self._read(context, binding)
        except _Invalid as exc:
            return ReadResult(str(exc))
        except Exception:
            return ReadResult("delegation_source_unavailable")

    def _read(self, context, binding):
        db = self.session
        _require(type(self.organization_id) is uuid.UUID, "invalid_organization")
        _require(
            type(context) is AuthorizationContext and type(binding) is ReviewedPolicyBinding,
            "invalid_context",
        )
        _require(context.organization_id == str(self.organization_id), "organization_mismatch")
        _require(
            _id(context.actor_id)
            and _ids(context.old_departments)
            and _ids(context.new_departments),
            "invalid_context",
        )
        _require(
            type(context.actor_generation) is int and context.actor_generation >= 0,
            "invalid_context",
        )
        _require(
            type(context.authorization_epoch) is int and context.authorization_epoch > 0,
            "invalid_context",
        )
        _require(
            type(context.cutoff) is datetime
            and context.cutoff.tzinfo is not None
            and context.cutoff.utcoffset() is not None,
            "invalid_cutoff",
        )
        cutoff = context.cutoff.astimezone(UTC)
        _require(context.action in REQUIRED_CAPABILITIES, "unsupported_action")
        _require(
            type(binding.policy_revision) is str
            and bool(binding.policy_revision)
            and binding.policy_revision == binding.policy_revision.strip()
            and binding.policy_revision == context.policy_revision,
            "policy_revision_mismatch",
        )
        _require(
            type(binding.registry_digest) is str
            and re.fullmatch(r"[0-9a-f]{64}", binding.registry_digest) is not None,
            "invalid_policy_binding",
        )
        _require(
            type(binding.role_policy) is Policy
            and all(
                type(getattr(binding.role_policy, key)) is frozenset
                for key in (
                    "known_role_ids",
                    "business_role_ids",
                    "root_role_ids",
                    "extra_protected_permissions",
                    "immutable_role_ids",
                )
            ),
            "invalid_policy_binding",
        )
        role_policy = binding.role_policy
        _require(
            _ids(role_policy.known_role_ids)
            and role_policy.business_role_ids <= role_policy.known_role_ids
            and role_policy.root_role_ids <= role_policy.known_role_ids
            and role_policy.immutable_role_ids <= role_policy.known_role_ids
            and not role_policy.business_role_ids & role_policy.root_role_ids
            and role_policy.extra_protected_permissions <= KNOWN_PERMISSIONS,
            "invalid_policy_binding",
        )
        _require(not db.new and not db.dirty and not db.deleted, "pending_unit_of_work")
        OrgModel, D, C = (
            OrganizationSecurityState,
            AdministrativeDelegation,
            AdministrativeDelegationDepartment,
        )
        anchor_query = select(
            OrgModel.organization_id,
            OrgModel.authorization_version,
            OrgModel.policy_revision,
            OrgModel.registry_digest,
        )
        anchors = db.execute(anchor_query).all()
        _require(
            len(anchors) == 1,
            "organization_unconfigured" if not anchors else "ambiguous_organization",
        )
        anchor = anchors[0]
        _require(anchor.organization_id == self.organization_id, "organization_mismatch")
        _require(
            anchor.authorization_version == context.authorization_epoch,
            "authorization_epoch_mismatch",
        )
        _require(anchor.policy_revision == binding.policy_revision, "policy_revision_mismatch")
        _require(anchor.registry_digest == binding.registry_digest, "registry_digest_mismatch")
        user_query = select(
            User.id, User.is_active, User.deleted_at, User.is_super_admin, User.security_generation
        )
        users = {str(row.id): row for row in db.execute(user_query)}
        actor = users.get(context.actor_id)
        _require(
            actor is not None and actor.is_active and actor.deleted_at is None, "actor_unavailable"
        )
        _require(actor.security_generation == context.actor_generation, "actor_generation_mismatch")
        if context.action == "user.create":
            _require(
                context.target_id == "prospective-user"
                and context.target_generation is None
                and not context.old_departments,
                "invalid_create_context",
            )
        else:
            _require(_id(context.target_id), "invalid_target")
            target = users.get(context.target_id)
            _require(target is not None and target.deleted_at is None, "target_unavailable")
            _require(
                type(context.target_generation) is int
                and context.target_generation >= 0
                and target.security_generation == context.target_generation,
                "target_generation_mismatch",
            )
            actual_scope = frozenset(
                str(key)
                for key in db.scalars(
                    select(UserDepartmentAssignment.department_id).where(
                        UserDepartmentAssignment.user_id == uuid.UUID(context.target_id)
                    )
                )
            )
            _require(actual_scope == context.old_departments, "target_scope_mismatch")
        if context.action not in {"user.create", "user.assign_departments"}:
            _require(context.old_departments == context.new_departments, "scope_binding_mismatch")
        departments = {
            str(key): status for key, status in db.execute(select(Department.id, Department.status))
        }
        _require(
            all(
                departments.get(key) == "active"
                for key in context.old_departments | context.new_departments
            ),
            "inactive_or_unknown_department",
        )
        rows = (
            db.execute(
                select(D.__table__)
                .where(
                    D.organization_id == self.organization_id,
                    D.subject_user_id == uuid.UUID(context.actor_id),
                )
                .order_by(D.id)
            )
            .mappings()
            .all()
        )
        scope_rows = (
            db.execute(
                select(C.organization_id, C.delegation_id, C.department_id).where(
                    C.delegation_id.in_([row["id"] for row in rows])
                )
            ).all()
            if rows
            else []
        )
        scopes = {row["id"]: [] for row in rows}
        for scope in scope_rows:
            _require(scope.organization_id == self.organization_id, "inconsistent_organization")
            scopes[scope.delegation_id].append(str(scope.department_id))
        records, statuses = [], []
        _require(not actor.is_super_admin or not rows, "inconsistent_root_grants")
        for row in rows:
            scope = scopes[row["id"]]
            _require(scope and len(scope) == len(set(scope)), "incomplete_grant_scope")
            _require(
                row["capability"] in CAPABILITIES
                and type(row["version"]) is int
                and row["version"] > 0,
                "inconsistent_grant_record",
            )
            _require(
                row["created_at"] <= row["valid_from"] < row["expires_at"],
                "inconsistent_grant_record",
            )
            _require(
                (
                    row["revoked_at"] is None
                    and row["version"] == 1
                    and row["revoked_by_user_id"] is None
                    and row["revocation_reason_code"] is None
                )
                or (
                    row["revoked_at"] is not None
                    and row["version"] > 1
                    and row["revoked_by_user_id"] is not None
                    and row["revocation_reason_code"] is not None
                ),
                "inconsistent_grant_record",
            )
            grantor = users.get(str(row["granted_by_user_id"]))
            active_root = bool(
                grantor is not None
                and grantor.is_super_admin
                and grantor.is_active
                and grantor.deleted_at is None
            )
            record = Grant(
                str(row["id"]),
                row["version"],
                str(row["organization_id"]),
                context.actor_id,
                row["capability"],
                frozenset(scope),
                row["valid_from"],
                row["expires_at"],
                row["revoked_at"],
                str(row["granted_by_user_id"]),
                active_root,
            )
            _require(record.grantor_id != record.subject_id, "inconsistent_grant_record")
            if record.revoked_at is not None:
                state = "revoked"
            elif cutoff >= record.expires_at:
                state = "expired"
            elif cutoff < record.valid_from:
                state = "not_yet_valid"
            elif not active_root or any(
                departments.get(key) != "active" for key in record.departments
            ):
                state = "inactive_reference"
            else:
                state = "active"
            records.append(record)
            statuses.append(GrantStatus(record.delegation_id, state, record))
        _require(db.execute(anchor_query).all() == anchors, "authorization_state_changed")
        return ReadResult(
            "snapshot_ready",
            GrantRegistry(
                context.organization_id,
                context.actor_id,
                context.actor_generation,
                context.authorization_epoch,
                context.policy_revision,
                context.cutoff,
                tuple(records),
                binding.role_policy,
            ),
            tuple(statuses),
            actor.is_super_admin,
        )

    def lookup(self, context, binding, delegation_id: str, expected_version: int) -> GrantStatus:
        snapshot = self.read(context, binding)
        if snapshot.registry is None:
            return GrantStatus(delegation_id, snapshot.reason, None)
        if not _id(delegation_id) or type(expected_version) is not int or expected_version <= 0:
            return GrantStatus("", "invalid_lookup", None)
        for status in snapshot.statuses:
            if status.delegation_id == delegation_id:
                if status.record.version != expected_version:
                    return GrantStatus(delegation_id, "version_mismatch", None)
                return status
        return GrantStatus(delegation_id, "missing", None)

    def evidence(self, context, binding) -> EvidenceResult:
        """Select one complete ACTIVE record per capability; never merge scopes."""
        snapshot = self.read(context, binding)
        if snapshot.registry is None:
            return EvidenceResult(snapshot.reason)
        if snapshot.actor_is_root:
            return EvidenceResult(
                "root_reference_ready", snapshot.registry, None, snapshot.statuses
            )
        coverage = context.old_departments | context.new_departments
        if not coverage:
            return EvidenceResult(
                "empty_required_scope", snapshot.registry, None, snapshot.statuses
            )
        selected = []
        required = REQUIRED_CAPABILITIES[context.action]
        for capability in sorted(required):
            candidates = [
                entry.record
                for entry in snapshot.statuses
                if entry.state == "active" and entry.record.capability == capability
            ]
            if not candidates:
                return EvidenceResult(
                    "no_active_capability_grant", snapshot.registry, None, snapshot.statuses
                )
            complete = [record for record in candidates if coverage <= record.departments]
            if not complete:
                return EvidenceResult(
                    "no_complete_capability_grant", snapshot.registry, None, snapshot.statuses
                )
            selected.append(min(complete, key=lambda record: record.delegation_id))
        return EvidenceResult(
            "evidence_ready",
            snapshot.registry,
            DelegationEvidence(context, required, tuple(selected)),
            snapshot.statuses,
        )
