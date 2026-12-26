"""Synthetic signer/source; cryptographic evidence verification, not native proof."""

import base64
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from lingaasys_agent.installation_evidence import STAGES, InstallationContext, canonical
from lingaasys_agent.service_installation_proof import SignedServiceEvidence
from lingaasys_agent.setup_enrollment import APPROVED_API
from lingaasys_agent.setup_installation import EnrollmentIdentity, InstallRequest


def make_proof(request, identity):
    context = InstallationContext(
        request.attempt_id,
        identity.device_id,
        identity.device_uid,
        "a" * 64,
        request.package_sha256,
        uuid4(),
    )
    keys = {
        role: ec.generate_private_key(ec.SECP256R1()) for role in set(STAGES.values())
    }

    def sign(payload, role):
        return {
            "payload": payload,
            "signature": base64.b64encode(
                keys[role].sign(canonical(payload), ec.ECDSA(hashes.SHA256()))
            ).decode(),
        }

    binding = {
        "attempt_id": str(request.attempt_id),
        "device_id": str(identity.device_id),
        "device_uid": identity.device_uid,
        "nonce": context.nonce,
        "package_sha256": request.package_sha256,
        "api_base": request.api_base,
        "service_instance_id": str(context.service_instance_id),
        "observed_at": 1000,
        "expires_at": 1120,
    }
    envelope = {
        "receipts": [
            sign(dict(binding, protocol=1, stage=stage, result=True), role)
            for stage, role in STAGES.items()
        ],
        "backend_snapshot": sign(
            dict(
                binding, heartbeat_source="service", inventory_count=1, employee_id=None
            ),
            "backend",
        ),
    }
    verifier = SignedServiceEvidence(
        source=SimpleNamespace(collect=lambda c: deepcopy(envelope)),
        context_factory=lambda r, i: context,
        trusted_keys={r: k.public_key() for r, k in keys.items()},
        clock=lambda: 1010,
    )
    return verifier, envelope, sign


@pytest.fixture
def proof_data():
    request = InstallRequest(uuid4(), uuid4(), "b" * 64, APPROVED_API)
    identity = EnrollmentIdentity(uuid4(), uuid4().hex)
    return request, identity, *make_proof(request, identity)


def test_six_roles_and_signed_same_device_single_unassigned_snapshot(proof_data):
    request, identity, proof, envelope, _ = proof_data
    snapshot = proof.verify(request, identity)
    proof.recheck(snapshot, request, identity)
    envelope["backend_snapshot"]["payload"]["inventory_count"] = 200
    proof.recheck(
        snapshot, request, identity
    )  # incoming mutation cannot change accepted bytes


@pytest.mark.parametrize(
    "field,value",
    [
        ("inventory_count", 0),
        ("inventory_count", 2),
        ("inventory_count", True),
        ("heartbeat_source", "console"),
        ("heartbeat_source", "broker"),
        ("employee_id", str(uuid4())),
        ("device_id", str(uuid4())),
        ("device_uid", "other"),
        ("expires_at", 1000),
        ("observed_at", 1020),
        ("api_base", "https://attacker.invalid/api/v1"),
        ("nonce", "c" * 64),
    ],
)
def test_even_signed_wrong_claims_are_rejected(proof_data, field, value):
    request, identity, proof, envelope, sign = proof_data
    payload = dict(envelope["backend_snapshot"]["payload"])
    payload[field] = value
    envelope["backend_snapshot"] = sign(payload, "backend")
    with pytest.raises(RuntimeError, match="PROOF_REJECTED"):
        proof.verify(request, identity)


def test_unsigned_or_boolean_evidence_rejected(proof_data):
    request, identity, proof, envelope, _ = proof_data
    proof.source.collect = lambda c: True
    with pytest.raises(RuntimeError):
        proof.verify(request, identity)
    proof.source.collect = lambda c: envelope
    envelope["backend_snapshot"]["signature"] = "bad"
    with pytest.raises(RuntimeError):
        proof.verify(request, identity)


def test_expired_and_foreign_receipt_cannot_enable_auto(proof_data):
    request, identity, proof, _, _ = proof_data
    snapshot = proof.verify(request, identity)
    with pytest.raises(RuntimeError):
        proof.recheck(True, request, identity)
    # Refusal retires the cached verification handle.
    with pytest.raises(RuntimeError):
        proof.recheck(snapshot, request, identity)
    snapshot = proof.verify(request, identity)
    proof.clock = lambda: 1120
    with pytest.raises(RuntimeError):
        proof.recheck(snapshot, request, identity)
