"""Memory source contracts; NOT PostgreSQL/native qualification."""

import importlib.util
import io
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from test_installer_lifecycle_phase2m import approve, signed
from test_installer_lifecycle_phase2m import contract as _source_contract

from app.domains.installer_lifecycle import service
from app.domains.installer_lifecycle.models import InstallerOperation, InstallerStart
from app.domains.installer_lifecycle.msi_authority import (
    AttestedMsiTransaction,
    InstallerMsiPermit,
    NativeMsiAuthority,
    NativeMsiContext,
)
from app.models.entities import User

# Register the existing explicit memory-adapter fixture without duplicating it.
contract = _source_contract


def prepared(contract, kind="install", *, wrong_package=False):
    operation, _ = approve(contract, kind)
    call = signed(contract, operation)
    context = NativeMsiContext(
        "{" + str(uuid.uuid4()) + "}", uuid.uuid4().hex + uuid.uuid4().hex, kind
    )
    key = ec.generate_private_key(ec.SECP256R1())

    def attest(call, context):
        with contract[1]() as db:
            row = db.get(InstallerOperation, operation)
            return AttestedMsiTransaction(
                operation,
                context.product_code,
                context.nonce,
                context.kind,
                "b" * 64 if wrong_package else row.package_sha256,
                row.machine_id,
                row.device_id,
                row.device_uid,
            )

    authority = NativeMsiAuthority(
        gate=SimpleNamespace(require=lambda: None),
        attestor=SimpleNamespace(verify=attest),
        sign=lambda raw: key.sign(raw, ec.ECDSA(hashes.SHA256())),
    )
    return operation, call, context, authority, key


def test_default_issuer_refuses_before_any_dependency():
    def unexpected(*args):
        pytest.fail("Default gate accessed a dependency")

    with pytest.raises(RuntimeError, match="QUALIFICATION_REQUIRED"):
        NativeMsiAuthority().issue(unexpected, None, None)


@pytest.mark.parametrize("kind", ["install", "remove", "repair", "feature"])
def test_committed_one_use_permit_matches_native_wire(contract, kind):
    operation, call, context, authority, key = prepared(contract, kind)
    frame = authority.issue(contract[1], call, context)
    assert len(frame) == 276
    with contract[1]() as db:
        row = db.get(InstallerOperation, operation)
        assert db.get(InstallerStart, operation) and db.get(InstallerMsiPermit, operation)
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "agent/src"))
        from lingaasys_agent.msi_native_contract import NativeContext, PermitBinding, verify_permit

        binding = PermitBinding(
            row.id,
            call.message.claim_id,
            row.machine_id,
            row.device_id,
            row.device_uid,
            row.package_sha256,
            row.policy_revision,
        )
        assert (
            verify_permit(
                frame,
                context=NativeContext("begin", context.product_code, context.nonce, kind),
                binding=binding,
                key=key.public_key(),
                now=int(datetime.now(UTC).timestamp()),
            )["execution_allowed"]
            is False
        )
    with pytest.raises(HTTPException) as error:
        authority.issue(contract[1], call, context)
    assert error.value.status_code == 409


def test_wrong_attested_package_rolls_back_start(contract):
    operation, call, context, authority, _ = prepared(contract, wrong_package=True)
    with pytest.raises(HTTPException):
        authority.issue(contract[1], call, context)
    with contract[1]() as db:
        assert db.get(InstallerStart, operation) is None
        assert db.get(InstallerMsiPermit, operation) is None
        assert db.get(InstallerOperation, operation).state == "approved"


def test_preflight_claim_does_not_survive_current_issuer_revocation(contract):
    operation, call, context, authority, _ = prepared(contract)
    with contract[1]() as db:
        row = service.claim(db, call)
        db.commit()
        db.get(User, row.issuer_id).is_super_admin = False
        db.commit()
    with pytest.raises(HTTPException):
        authority.issue(contract[1], call, context)
    with contract[1]() as db:
        assert db.get(InstallerStart, operation)
        assert db.get(InstallerMsiPermit, operation) is None


def test_signer_failure_is_redacted_and_does_not_commit_authority(contract):
    operation, call, context, authority, _ = prepared(contract)

    def fail(raw):
        raise RuntimeError("DO_NOT_LOG_PRIVATE_SIGNER_DETAILS")

    authority.sign = fail
    with pytest.raises(RuntimeError) as error:
        authority.issue(contract[1], call, context)
    assert "DO_NOT_LOG" not in str(error.value)
    with contract[1]() as db:
        assert db.get(InstallerStart, operation) is None
        assert db.get(InstallerMsiPermit, operation) is None


def test_native_permit_model_and_migration_offline_only():
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    path = (
        Path(__file__).resolve().parents[1]
        / "migrations/versions/a2n2026112301_native_msi_permits.py"
    )
    spec = importlib.util.spec_from_file_location("native_permit_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    buffer = io.StringIO()
    module.op = Operations(
        MigrationContext.configure(
            dialect_name="postgresql", opts={"as_sql": True, "output_buffer": buffer}
        )
    )
    module.upgrade()
    sql = buffer.getvalue()
    assert module.down_revision == "a2m2026112301"
    assert "PRIMARY KEY (operation_id)" in sql and "UNIQUE (nonce)" in sql
    assert "installer_msi_permit_guard" in sql and "INSERT INTO" not in sql


@pytest.mark.parametrize(
    "stage,outcome", [("recovery", "recovery_required"), ("outcome", "completion_pending")]
)
def test_native_observations_reuse_idempotent_outcomes_without_success(contract, stage, outcome):
    operation, call, context, authority, _ = prepared(contract)
    authority.issue(contract[1], call, context)
    observation = signed(
        contract,
        operation,
        action="outcome",
        claim_id=call.message.claim_id,
        receipt_id=uuid.uuid4(),
        outcome=outcome,
    )
    for _ in range(2):
        result = authority.observe(contract[1], observation, context, stage=stage)
        assert result["state"] == outcome
        assert result["installation_success"] is False and result["execution_allowed"] is False


def test_native_observation_error_is_fixed_and_secret_safe(contract):
    operation, call, context, authority, _ = prepared(contract)

    def fail(*args):
        raise RuntimeError("DO_NOT_LOG_ATTESTOR_SECRET")

    authority.attestor = SimpleNamespace(verify=fail)
    observation = signed(
        contract,
        operation,
        action="outcome",
        claim_id=call.message.claim_id,
        receipt_id=uuid.uuid4(),
        outcome="recovery_required",
    )
    with pytest.raises(RuntimeError) as error:
        authority.observe(contract[1], observation, context, stage="recovery")
    assert str(error.value) == "MSI_OUTCOME_RECONCILIATION_REQUIRED"
