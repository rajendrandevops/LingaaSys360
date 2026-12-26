"""One-use native permit producer, NOT mounted or production-composed.

Gate, real native transaction attestor and signing provider must be independently
provisioned. Python injection/type conformance is not a trust boundary. No request
field, MSI property or unsigned bridge can instantiate a qualified deployment.
"""

import hashlib
import re
import struct
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from fastapi import HTTPException
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

from . import service

LAYOUT = struct.Struct("<8scc2x32s16s16s16s16s16s32s32sQQQ")
KINDS = {"install": b"i", "remove": b"r", "repair": b"p", "feature": b"f"}


class InstallerMsiPermit(Base):
    __tablename__ = "installer_msi_permits"
    operation_id: Mapped[UUID] = mapped_column(
        ForeignKey("installer_start_claims.operation_id", ondelete="RESTRICT"), primary_key=True
    )
    nonce: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    product_code: Mapped[str] = mapped_column(String(38), nullable=False)
    payload_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        CheckConstraint(
            "length(nonce) = 64 AND length(product_code) = 38 AND length(payload_digest) = 64 AND expires_at > issued_at",
            name="ck_installer_msi_permit",
        ),
    )


@dataclass(frozen=True)
class NativeMsiContext:
    product_code: str
    nonce: str
    kind: str

    def __post_init__(self):
        if (
            self.kind not in KINDS
            or not re.fullmatch(r"[0-9a-f]{64}", self.nonce)
            or self.product_code != "{" + str(UUID(self.product_code)) + "}"
        ):
            raise ValueError("MSI_NATIVE_CONTEXT_REJECTED")


@dataclass(frozen=True)
class AttestedMsiTransaction:
    """Returned by trusted native attestor, never deserialized from wire JSON."""

    operation_id: UUID
    product_code: str
    nonce: str
    kind: str
    package_sha256: str
    machine_id: UUID
    device_id: UUID | None
    device_uid: str | None


class UnqualifiedMsiDeployment:
    def require(self):
        raise RuntimeError("MSI_SIGNING_NATIVE_PG_QUALIFICATION_REQUIRED")


class NativeMsiAuthority:
    def __init__(self, *, gate=None, attestor=None, sign=None):
        self.gate = gate or UnqualifiedMsiDeployment()
        self.attestor, self.sign = attestor, sign

    def issue(self, sessions, call, context):
        # Refuse BEFORE database, signer, private worker or attestor access.
        self.gate.require()
        try:
            return self._issue(sessions, call, context)
        except HTTPException:
            raise
        except Exception:  # noqa: BLE001 - never expose signer/DB diagnostics
            raise RuntimeError("MSI_AUTHORIZATION_RECONCILIATION_REQUIRED") from None

    def _issue(self, sessions, call, context):
        if type(context) is not NativeMsiContext or self.attestor is None or self.sign is None:
            service.deny()
        attested = self.attestor.verify(call, context)
        if type(attested) is not AttestedMsiTransaction:
            service.deny()
        with sessions() as db:
            row = service.claim(db, call)
            row, user, session, policy, device = service.context(db, row.id)
            now = service.clock(db)
            # A prior preflight claim is not fresh authority at the actual MSI
            # boundary. Repeat every current authority/device/policy check.
            service.validate_issuer(db, user, session, now)
            service.validate_device(call, row, device)
            if (
                row.state != "started"
                or row.revoked_at
                or service.utc_aware(row.expires_at) <= now
                or row.policy_revision != policy.revision
                or row.security_generation != user.security_generation
            ):
                service.deny()
            if (
                attested.operation_id,
                attested.product_code,
                attested.nonce,
                attested.kind,
                attested.package_sha256,
                attested.machine_id,
                attested.device_id,
                attested.device_uid,
            ) != (
                row.id,
                context.product_code,
                context.nonce,
                context.kind,
                row.package_sha256,
                row.machine_id,
                row.device_id,
                row.device_uid,
            ) or context.kind != row.kind:
                service.deny()
            if db.get(InstallerMsiPermit, row.id) is not None:
                service.deny("msi_permit_already_consumed", 409)
            expires = now + timedelta(seconds=30)
            uid = (
                hashlib.sha256(row.device_uid.encode("utf-8")).digest()
                if row.device_uid
                else bytes(32)
            )
            raw = LAYOUT.pack(
                b"LSMSI01\0",
                b"b",
                KINDS[row.kind],
                bytes.fromhex(context.nonce),
                UUID(context.product_code).bytes,
                row.id.bytes,
                call.message.claim_id.bytes,
                row.machine_id.bytes,
                row.device_id.bytes if row.device_id else bytes(16),
                uid,
                bytes.fromhex(row.package_sha256),
                row.policy_revision,
                int(now.timestamp()),
                int(expires.timestamp()),
            )
            signature = self.sign(raw)
            r, s = decode_dss_signature(signature)
            signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
            db.add(
                InstallerMsiPermit(
                    operation_id=row.id,
                    nonce=context.nonce,
                    product_code=context.product_code,
                    payload_digest=hashlib.sha256(raw).hexdigest(),
                    issued_at=now,
                    expires_at=expires,
                )
            )
            service.audit(db, row, "msi_permit", user)
            # No return/dispatch until claim, permit uniqueness and audit commit.
            # If this fails, callers must reconcile; do not resubmit destructively.
            db.commit()
        return raw + signature

    def observe(self, sessions, call, context, *, stage):
        self.gate.require()
        try:
            return self._observe(sessions, call, context, stage=stage)
        except HTTPException:
            raise
        except Exception:  # noqa: BLE001 - no private attestor/DB diagnostics
            raise RuntimeError("MSI_OUTCOME_RECONCILIATION_REQUIRED") from None

    def _observe(self, sessions, call, context, *, stage):
        expected = {"recovery": "recovery_required", "outcome": "completion_pending"}.get(stage)
        if (
            not expected
            or type(context) is not NativeMsiContext
            or call.message.outcome != expected
            or self.attestor is None
        ):
            service.deny()
        attested = self.attestor.verify(call, context)
        if type(attested) is not AttestedMsiTransaction:
            service.deny()
        with sessions() as db:
            row, user, session, policy, device = service.context(db, call.message.operation_id)
            permit = db.get(InstallerMsiPermit, row.id)
            if (
                not permit
                or permit.nonce != context.nonce
                or permit.product_code != context.product_code
                or (
                    attested.operation_id,
                    attested.product_code,
                    attested.nonce,
                    attested.kind,
                    attested.package_sha256,
                    attested.machine_id,
                    attested.device_id,
                    attested.device_uid,
                )
                != (
                    row.id,
                    context.product_code,
                    context.nonce,
                    row.kind,
                    row.package_sha256,
                    row.machine_id,
                    row.device_id,
                    row.device_uid,
                )
            ):
                service.deny()
            row = service.outcome(db, call)
            result = service.describe(row)
            db.commit()
        return result
