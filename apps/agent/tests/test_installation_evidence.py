"""Cryptographic contract tests with synthetic keys, never native-install proof."""

import base64
from copy import deepcopy
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from lingaasys_agent.installation_evidence import (
    STAGES,
    InstallationContext,
    canonical,
    verify_installation_evidence,
)
from lingaasys_agent.setup_enrollment import APPROVED_API


@pytest.fixture
def evidence():
    context = InstallationContext(
        uuid4(), uuid4(), "synthetic-device", "a" * 64, "b" * 64, uuid4()
    )
    keys = {
        role: ec.generate_private_key(ec.SECP256R1()) for role in set(STAGES.values())
    }
    receipts = []
    for stage, role in STAGES.items():
        payload = {
            "protocol": 1,
            "attempt_id": str(context.attempt_id),
            "device_id": str(context.device_id),
            "device_uid": context.device_uid,
            "nonce": context.nonce,
            "package_sha256": context.package_sha256,
            "service_instance_id": str(context.service_instance_id),
            "api_base": APPROVED_API,
            "stage": stage,
            "result": True,
            "observed_at": 1000,
            "expires_at": 1120,
        }
        signature = keys[role].sign(canonical(payload), ec.ECDSA(hashes.SHA256()))
        receipts.append(
            {"payload": payload, "signature": base64.b64encode(signature).decode()}
        )
    return context, keys, receipts


def verify(evidence, *, receipts=None, now=1010):
    context, keys, original = evidence
    return verify_installation_evidence(
        original if receipts is None else receipts,
        context=context,
        trusted_keys={role: key.public_key() for role, key in keys.items()},
        now=now,
    )


def test_six_synthetic_signed_results_never_claim_native_success(evidence):
    result = verify(evidence)
    assert len(result["verified_stages"]) == 6 and result["contract_valid"]
    assert result["installation_succeeded"] is False
    assert "durable_receipt_claim_required" in result["blockers"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("nonce", "0" * 64),
        ("attempt_id", str(uuid4())),
        ("device_id", str(uuid4())),
        ("service_instance_id", str(uuid4())),
        ("api_base", "http://172.16.49.59/api/v1"),
        ("package_sha256", "c" * 64),
        ("result", False),
        ("result", 1),
        ("protocol", True),
        ("observed_at", 2000),
        ("expires_at", 5000),
    ],
)
def test_tampered_context_identity_time_or_result_rejected(evidence, field, value):
    receipts = deepcopy(evidence[2])
    receipts[0]["payload"][field] = value
    # Re-sign with trusted role to ensure semantic checks also fail, not just signature.
    receipts[0]["signature"] = base64.b64encode(
        evidence[1]["installer"].sign(
            canonical(receipts[0]["payload"]), ec.ECDSA(hashes.SHA256())
        )
    ).decode()
    with pytest.raises(ValueError, match="SETUP_EVIDENCE_REJECTED"):
        verify(evidence, receipts=receipts)


@pytest.mark.parametrize(
    "mutation", ["missing", "duplicate", "wrong_key", "invalid_signature", "extra_key"]
)
def test_partial_spliced_or_untrusted_evidence_rejected(evidence, mutation):
    receipts = deepcopy(evidence[2])
    if mutation == "missing":
        receipts.pop()
    elif mutation == "duplicate":
        receipts[-1] = receipts[0]
    elif mutation == "extra_key":
        receipts[0]["public_key"] = "untrusted"
    elif mutation == "invalid_signature":
        receipts[0]["signature"] = "invalid"
    else:
        receipts[0]["signature"] = base64.b64encode(
            evidence[1]["backend"].sign(
                canonical(receipts[0]["payload"]), ec.ECDSA(hashes.SHA256())
            )
        ).decode()
    with pytest.raises(ValueError, match="SETUP_EVIDENCE_REJECTED"):
        verify(evidence, receipts=receipts)


@pytest.mark.parametrize("now", [999, 1120, 5000])
def test_expired_or_future_results_rejected(evidence, now):
    with pytest.raises(ValueError, match="SETUP_EVIDENCE_REJECTED"):
        verify(evidence, now=now)
