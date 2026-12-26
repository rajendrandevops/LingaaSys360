"""Detached release approval, not independent native/Authenticode qualification.

The pinned public key belongs to a separately approved release authority. No key
is inferred from an artifact/manifest. Absent trust/evidence fails closed.
"""

import base64
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.core.config import get_settings

GATES = {
    "native_installation",
    "broker_trust",
    "service_identity_proof",
    "msi_removal_paths",
    "release_review",
}


def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def approved_release(record, artifact, *, now=None):
    try:
        approval = record.get("release_approval")
        if not isinstance(approval, dict) or set(approval) != {"payload", "signature"}:
            return False
        p = approval["payload"]
        expected = {
            "schema",
            "approval_id",
            "artifact_id",
            "platform",
            "architecture",
            "version",
            "filename",
            "size",
            "sha256",
            "format",
            "signer_certificate_sha256",
            "evidence_sha256",
            "gates",
            "issued_at",
            "expires_at",
        }
        if not isinstance(p, dict) or set(p) != expected or len(canonical(p)) > 8192:
            return False
        if type(p["schema"]) is not int or p["schema"] != 1:
            return False
        uuid.UUID(p["approval_id"])
        for key in ("platform", "architecture", "version", "filename", "size", "sha256"):
            if p[key] != getattr(artifact, key):
                return False
        if p["artifact_id"] != artifact.id or type(p["size"]) is not int:
            return False
        if p["format"] not in ("msi", "setup-exe") or not p["filename"].lower().endswith(
            ".msi" if p["format"] == "msi" else ".exe"
        ):
            return False
        if (
            not isinstance(p["gates"], dict)
            or set(p["gates"]) != GATES
            or any(p["gates"][k] is not True for k in GATES)
        ):
            return False
        for key in ("signer_certificate_sha256", "evidence_sha256"):
            value = p[key]
            if (
                not isinstance(value, str)
                or len(value) != 64
                or any(c not in "0123456789abcdef" for c in value)
                or value == "0" * 64
            ):
                return False
        issued = datetime.fromisoformat(p["issued_at"])
        expiry = datetime.fromisoformat(p["expires_at"])
        if (
            issued.tzinfo is None
            or expiry.tzinfo is None
            or not issued <= (now or datetime.now(UTC)) < expiry
            or not timedelta(0) < expiry - issued <= timedelta(days=90)
        ):
            return False
        settings = get_settings()
        if (
            not settings.agent_release_approver_key_file
            or not settings.agent_release_approver_key_sha256
        ):
            return False
        with Path(settings.agent_release_approver_key_file).open("rb") as source:
            key_bytes = source.read(8193)
        if (
            len(key_bytes) > 8192
            or hashlib.sha256(key_bytes).hexdigest() != settings.agent_release_approver_key_sha256
        ):
            return False
        public = serialization.load_pem_public_key(key_bytes)
        if not isinstance(public, ec.EllipticCurvePublicKey) or not isinstance(
            public.curve, ec.SECP256R1
        ):
            return False
        if not isinstance(approval["signature"], str) or len(approval["signature"]) > 256:
            return False
        public.verify(
            base64.b64decode(approval["signature"], validate=True),
            canonical(p),
            ec.ECDSA(hashes.SHA256()),
        )
        return True
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        OSError,
        InvalidSignature,
        UnsupportedAlgorithm,
    ):
        return False
