"""Verify actual signed service/backend evidence; never accept a success callback.

Sources must be qualified native/verified-HTTPS channels. No production source,
backend signer or native qualification is provisioned by this module.
"""

import base64
import json
import time
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from .installation_evidence import (
    InstallationContext,
    canonical,
    verify_installation_evidence,
)


@dataclass(frozen=True)
class VerifiedServiceEvidence:
    context: InstallationContext
    envelope: bytes


class SignedServiceEvidence:
    def __init__(self, *, source, context_factory, trusted_keys, clock=time.time):
        self.source, self.context_factory = source, context_factory
        self.keys, self.clock = dict(trusted_keys), clock
        self.current = None

    def _check(self, envelope, context, request, identity):
        if (
            type(context) is not InstallationContext
            or context.attempt_id != request.attempt_id
            or context.device_id != identity.device_id
            or context.device_uid != identity.device_uid
            or context.package_sha256 != request.package_sha256
        ):
            raise ValueError("SETUP_SERVICE_PROOF_REJECTED")
        if type(envelope) is not dict or set(envelope) != {
            "receipts",
            "backend_snapshot",
        }:
            raise ValueError("SETUP_SERVICE_PROOF_REJECTED")
        now = int(self.clock())
        verify_installation_evidence(
            envelope["receipts"], context=context, trusted_keys=self.keys, now=now
        )
        snapshot = envelope["backend_snapshot"]
        if type(snapshot) is not dict or set(snapshot) != {"payload", "signature"}:
            raise ValueError("SETUP_SERVICE_PROOF_REJECTED")
        payload = snapshot["payload"]
        expected = {
            "attempt_id": str(request.attempt_id),
            "device_id": str(identity.device_id),
            "device_uid": identity.device_uid,
            "package_sha256": request.package_sha256,
            "api_base": request.api_base,
            "nonce": context.nonce,
            "service_instance_id": str(context.service_instance_id),
            "heartbeat_source": "service",
            "inventory_count": 1,
            "employee_id": None,
        }
        if (
            type(payload) is not dict
            or set(payload) != set(expected) | {"observed_at", "expires_at"}
            or any(payload[k] != v for k, v in expected.items())
            or type(payload["inventory_count"]) is not int
            or type(payload["observed_at"]) is not int
            or type(payload["expires_at"]) is not int
            or not now - 120
            <= payload["observed_at"]
            <= now
            < payload["expires_at"]
            <= payload["observed_at"] + 120
        ):
            raise ValueError("SETUP_SERVICE_PROOF_REJECTED")
        body = canonical(payload)
        signature = snapshot["signature"]
        key = self.keys["backend"]
        if (
            len(body) > 4096
            or type(signature) is not str
            or len(signature) > 256
            or not isinstance(key, ec.EllipticCurvePublicKey)
            or not isinstance(key.curve, ec.SECP256R1)
        ):
            raise ValueError("SETUP_SERVICE_PROOF_REJECTED")
        key.verify(
            base64.b64decode(signature, validate=True), body, ec.ECDSA(hashes.SHA256())
        )

    def verify(self, request, identity):
        try:
            context = self.context_factory(request, identity)
            envelope = self.source.collect(context)
            encoded = canonical(envelope)
            if len(encoded) > 32768:
                raise ValueError
            # Copy incoming structures; later caller mutation cannot change proof.
            copied = json.loads(encoded)
            self._check(copied, context, request, identity)
            self.current = VerifiedServiceEvidence(context, encoded)
            return self.current
        except Exception:  # noqa: BLE001 - sanitize untrusted receipt/transport errors
            self.current = None
            raise RuntimeError("SETUP_SERVICE_PROOF_REJECTED") from None

    def recheck(self, evidence, request, identity):
        try:
            if (
                type(evidence) is not VerifiedServiceEvidence
                or evidence is not self.current
            ):
                raise ValueError
            self._check(
                json.loads(evidence.envelope), evidence.context, request, identity
            )
        except Exception:  # noqa: BLE001 - no receipt/key/error data in diagnostics
            self.current = None
            raise RuntimeError("SETUP_SERVICE_PROOF_REJECTED") from None
