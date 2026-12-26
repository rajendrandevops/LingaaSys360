"""Signed installation-result contract, not an activated installation collector.

Keys/context come from a separately trusted caller, never the received payload.
No native collectors or durable one-use verifier are qualified yet. Therefore a
valid signature set validates the contract but CANNOT report installation success.
"""

import base64
import json
import re
from dataclasses import dataclass
from uuid import UUID

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from .setup_enrollment import APPROVED_API

STAGES = {
    "msi_completed": "installer",
    "service_registered": "installer",
    "localservice_credential_readable": "service",
    "authenticated_heartbeat": "backend",
    "same_device": "backend",
    "unassigned_inventory": "backend",
}


def canonical(payload):
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("ascii")


@dataclass(frozen=True)
class InstallationContext:
    attempt_id: UUID
    device_id: UUID
    device_uid: str
    nonce: str
    package_sha256: str
    service_instance_id: UUID

    def __post_init__(self):
        if (
            any(
                type(value) is not UUID
                for value in (self.attempt_id, self.device_id, self.service_instance_id)
            )
            or not isinstance(self.device_uid, str)
            or not 0 < len(self.device_uid) <= 256
            or not isinstance(self.nonce, str)
            or not re.fullmatch(r"[0-9a-f]{64}", self.nonce)
            or not isinstance(self.package_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", self.package_sha256)
        ):
            raise ValueError("SETUP_EVIDENCE_CONTEXT_REJECTED")


def verify_installation_evidence(receipts, *, context, trusted_keys, now):
    """Verify all six signed, fresh, attempt/device/package/instance-bound claims.

    trusted_keys maps roles to pinned P-256 public keys from trusted provisioning.
    A key in an incoming receipt is never accepted. Synthetic signatures only
    qualify this verifier, not their assertions or actual LocalService execution.
    """
    try:
        if type(context) is not InstallationContext or type(now) is not int:
            raise ValueError
        if not isinstance(receipts, list) or len(receipts) != len(STAGES):
            raise ValueError
        expected = {
            "protocol": 1,
            "attempt_id": str(context.attempt_id),
            "device_id": str(context.device_id),
            "device_uid": context.device_uid,
            "nonce": context.nonce,
            "package_sha256": context.package_sha256,
            "service_instance_id": str(context.service_instance_id),
            "api_base": APPROVED_API,
        }
        seen = set()
        for receipt in receipts:
            if not isinstance(receipt, dict) or set(receipt) != {
                "payload",
                "signature",
            }:
                raise ValueError
            payload, signature = receipt["payload"], receipt["signature"]
            if not isinstance(payload, dict) or set(payload) != set(expected) | {
                "stage",
                "observed_at",
                "expires_at",
                "result",
            }:
                raise ValueError
            if type(payload["protocol"]) is not int or any(
                payload[k] != v for k, v in expected.items()
            ):
                raise ValueError
            stage = payload["stage"]
            if stage not in STAGES or stage in seen or payload["result"] is not True:
                raise ValueError
            observed, expiry = payload["observed_at"], payload["expires_at"]
            if (
                type(observed) is not int
                or type(expiry) is not int
                or not now - 120 <= observed <= now < expiry <= observed + 120
            ):
                raise ValueError
            body = canonical(payload)
            if (
                len(body) > 4096
                or not isinstance(signature, str)
                or len(signature) > 256
            ):
                raise ValueError
            key = trusted_keys[STAGES[stage]]
            if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(
                key.curve, ec.SECP256R1
            ):
                raise TypeError
            key.verify(
                base64.b64decode(signature, validate=True),
                body,
                ec.ECDSA(hashes.SHA256()),
            )
            seen.add(stage)
        if seen != set(STAGES):
            raise ValueError
    except Exception:  # noqa: BLE001 -- no attacker-controlled text in diagnostics.
        raise ValueError("SETUP_EVIDENCE_REJECTED") from None
    return {
        "contract_valid": True,
        "verified_stages": sorted(seen),
        "installation_succeeded": False,
        "blockers": ["native_collectors_unqualified", "durable_receipt_claim_required"],
    }
