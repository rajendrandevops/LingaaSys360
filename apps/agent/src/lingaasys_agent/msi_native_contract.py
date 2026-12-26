"""Native CA wire contract. No connection, private key loader or activation.

Binary P-256 permits are independently signed server assertions; a signature
does not supply the missing native transaction/package/peer attestation.
"""

import hashlib
import re
import struct
from dataclasses import dataclass
from uuid import UUID

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import (
    decode_dss_signature,
    encode_dss_signature,
)

KINDS = {"install": b"i", "remove": b"r", "repair": b"p", "feature": b"f"}
STAGES = {"begin": b"b", "recovery": b"r", "outcome": b"c"}
LAYOUT = struct.Struct("<8scc2x32s16s16s16s16s16s32s32sQQQ")
assert LAYOUT.size == 212
NATIVE_PATTERN = re.compile(
    r"([brc])\|N1\|(\{[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\})\|([0-9a-f]{64})\|([irpf])\|"
)


@dataclass(frozen=True)
class NativeContext:
    stage: str
    product_code: str
    nonce: str
    kind: str


def decode_request(frame):
    if not isinstance(frame, bytes) or len(frame) != 222:
        raise ValueError("MSI_NATIVE_FRAME_REJECTED")
    try:
        match = NATIVE_PATTERN.fullmatch(frame.decode("utf-16-le", errors="strict"))
    except UnicodeError:
        raise ValueError("MSI_NATIVE_FRAME_REJECTED") from None
    if not match:
        raise ValueError("MSI_NATIVE_FRAME_REJECTED")
    stage, product, nonce, kind = match.groups()
    return NativeContext(
        next(k for k, v in STAGES.items() if v.decode() == stage),
        product,
        nonce,
        next(k for k, v in KINDS.items() if v.decode() == kind),
    )


@dataclass(frozen=True)
class PermitBinding:
    operation_id: UUID
    claim_id: UUID
    machine_id: UUID
    device_id: UUID | None
    device_uid: str | None
    package_sha256: str
    policy_revision: int


def payload(context, binding, *, issued_at, expires_at):
    if (
        context.stage not in STAGES
        or context.kind not in KINDS
        or not re.fullmatch(r"[0-9a-f]{64}", context.nonce)
        or type(issued_at) is not int
        or type(expires_at) is not int
        or not 0 < expires_at - issued_at <= 30
        or type(binding.policy_revision) is not int
        or not 0 < binding.policy_revision < 2**64
        or not re.fullmatch(r"[0-9a-f]{64}", binding.package_sha256)
    ):
        raise ValueError("MSI_PERMIT_BINDING_REJECTED")
    ids = (binding.operation_id, binding.claim_id, binding.machine_id)
    if (
        any(type(i) is not UUID or i.int == 0 for i in ids)
        or int(binding.package_sha256, 16) == 0
        or (
            context.kind != "install"
            and (binding.device_id is None or not binding.device_uid)
        )
    ):
        raise ValueError("MSI_PERMIT_BINDING_REJECTED")
    return LAYOUT.pack(
        b"LSMSI01\0",
        STAGES[context.stage],
        KINDS[context.kind],
        bytes.fromhex(context.nonce),
        UUID(context.product_code).bytes,
        *(i.bytes for i in ids),
        binding.device_id.bytes if binding.device_id else bytes(16),
        hashlib.sha256(binding.device_uid.encode()).digest()
        if binding.device_uid
        else bytes(32),
        bytes.fromhex(binding.package_sha256),
        binding.policy_revision,
        issued_at,
        expires_at,
    )


def encode_signature(raw_payload, der_signature):
    if len(raw_payload) != LAYOUT.size:
        raise ValueError("MSI_PERMIT_SIZE_REJECTED")
    r, s = decode_dss_signature(der_signature)
    return raw_payload + r.to_bytes(32, "big") + s.to_bytes(32, "big")


def verify_permit(frame, *, context, binding, key, now):
    if (
        not isinstance(frame, bytes)
        or len(frame) != 276
        or type(now) is not int
        or not isinstance(key, ec.EllipticCurvePublicKey)
        or not isinstance(key.curve, ec.SECP256R1)
    ):
        raise ValueError("MSI_PERMIT_REJECTED")
    fields = LAYOUT.unpack(frame[:212])
    issued, expires = fields[-2:]
    if issued > now + 5 or expires <= now:
        raise ValueError("MSI_PERMIT_TIME_REJECTED")
    expected = payload(context, binding, issued_at=issued, expires_at=expires)
    if frame[:212] != expected:
        raise ValueError("MSI_PERMIT_CONTEXT_REJECTED")
    signature = encode_dss_signature(
        int.from_bytes(frame[212:244], "big"), int.from_bytes(frame[244:], "big")
    )
    key.verify(signature, frame[:212], ec.ECDSA(hashes.SHA256()))
    return {"signature_valid": True, "execution_allowed": False}
