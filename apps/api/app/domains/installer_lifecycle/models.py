"""Durable lifecycle metadata. Never stores enrollment/removal bearer secrets."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class InstallerPolicy(Base):
    __tablename__ = "installer_lifecycle_policy"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    broker_key_pem: Mapped[str] = mapped_column(Text, nullable=False)
    __table_args__ = (
        CheckConstraint("id = 1 AND revision > 0", name="ck_installer_policy_singleton"),
    )


class InstallerOperation(Base):
    __tablename__ = "installer_operations"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, unique=True)
    machine_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    package_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    issuer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("auth_sessions.id", ondelete="RESTRICT")
    )
    security_generation: Mapped[int] = mapped_column(Integer, nullable=False)
    policy_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("devices.id", ondelete="RESTRICT")
    )
    device_uid: Mapped[str | None] = mapped_column(String(120))
    credential_hash: Mapped[str | None] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(24), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint(
            "kind IN ('install','remove','repair','upgrade','feature')", name="ck_installer_kind"
        ),
        CheckConstraint(
            "state IN ('approved','started','completion_pending','failed','recovery_required','revoked')",
            name="ck_installer_state",
        ),
        CheckConstraint(
            "version >= 0 AND policy_revision > 0 AND expires_at > created_at",
            name="ck_installer_validity",
        ),
        CheckConstraint("length(package_sha256) = 64", name="ck_installer_digest"),
        CheckConstraint(
            "(device_id IS NULL AND device_uid IS NULL AND credential_hash IS NULL AND kind = 'install') OR (device_id IS NOT NULL AND device_uid IS NOT NULL AND credential_hash IS NOT NULL)",
            name="ck_installer_binding",
        ),
        Index(
            "uq_installer_active_machine",
            "machine_id",
            unique=True,
            postgresql_where=text("state <> 'revoked'"),
            sqlite_where=text("state <> 'revoked'"),
        ),
        Index(
            "uq_installer_active_device",
            "device_id",
            unique=True,
            postgresql_where=text("state <> 'revoked'"),
            sqlite_where=text("state <> 'revoked'"),
        ),
    )


class InstallerStart(Base):
    __tablename__ = "installer_start_claims"
    operation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("installer_operations.id", ondelete="RESTRICT"), primary_key=True
    )
    claim_id: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True, nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InstallerReceipt(Base):
    __tablename__ = "installer_operation_receipts"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    operation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("installer_operations.id", ondelete="RESTRICT"), nullable=False
    )
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    __table_args__ = (
        Index("uq_installer_receipt_version", "operation_id", "version", unique=True),
        CheckConstraint(
            "state IN ('completion_pending','failed','recovery_required')",
            name="ck_installer_receipt_state",
        ),
    )
