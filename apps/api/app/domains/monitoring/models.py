"""Additive monitoring records; legacy telemetry is never silently backfilled."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.entities import IdentityMixin, utcnow


class AttendanceEntry(Base, IdentityMixin):
    __tablename__ = "monitoring_attendance"
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"), index=True)
    work_date: Mapped[date] = mapped_column(Date, index=True)
    time_zone: Mapped[str] = mapped_column(String(80))
    clock_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clock_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(20), default="manual")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        UniqueConstraint("employee_id", "work_date"),
        CheckConstraint("revision > 0"),
        CheckConstraint("status IN ('present','absent','leave','incomplete')"),
        CheckConstraint("source = 'manual'"),
        CheckConstraint(
            "clock_out_at IS NULL OR (clock_in_at IS NOT NULL AND clock_out_at > clock_in_at)"
        ),
    )


class AttendanceRevision(Base, IdentityMixin):
    __tablename__ = "monitoring_attendance_revisions"
    entry_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("monitoring_attendance.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(String(500))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("entry_id", "revision"),)


class Observation(Base, IdentityMixin):
    __tablename__ = "monitoring_observations"
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    assignment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("device_assignments.id"))
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"), index=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[str | None] = mapped_column(String(20))
    identity: Mapped[str | None] = mapped_column(String(255))
    category_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("productivity_categories.id"))
    classification: Mapped[str] = mapped_column(String(20), default="neutral")
    rule_source: Mapped[str] = mapped_column(String(40), default="system_default")
    classification_version: Mapped[str] = mapped_column(String(40), default="v1")
    serial_present: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(30), default="operator_import")
    __table_args__ = (
        UniqueConstraint("device_id", "event_id"),
        CheckConstraint("kind IN ('activity','application','domain','usb')"),
        CheckConstraint("duration_seconds >= 0 AND duration_seconds <= 86400"),
        CheckConstraint("ended_at IS NULL OR ended_at > occurred_at"),
        CheckConstraint("expires_at > occurred_at"),
        CheckConstraint("classification IN ('productive','neutral','unproductive')"),
        CheckConstraint("source IN ('operator_import','device_agent')"),
        CheckConstraint(
            "(kind = 'usb' AND duration_seconds = 0 AND state IS NOT NULL AND ended_at IS NULL AND state IN ('attached','detached') AND identity IS NULL) OR (kind = 'activity' AND duration_seconds > 0 AND state IS NOT NULL AND ended_at IS NOT NULL AND state IN ('ACTIVE','IDLE','LOCKED','BREAK','OFFLINE','UNKNOWN') AND identity IS NULL) OR (kind IN ('application','domain') AND duration_seconds > 0 AND ended_at IS NOT NULL AND identity IS NOT NULL AND state IS NULL)"
        ),
    )


class ReadAuthorization(Base, IdentityMixin):
    __tablename__ = "monitoring_read_authorizations"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_sessions.id"))
    module: Mapped[str] = mapped_column(String(30))
    action: Mapped[str] = mapped_column(String(20))
    object_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class PrivateScreenshot(Base, IdentityMixin):
    __tablename__ = "monitoring_private_screenshots"
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    assignment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("device_assignments.id"))
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"), index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    content_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    sha256: Mapped[str] = mapped_column(String(64))
    byte_size: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    content_type: Mapped[str] = mapped_column(String(30), default="image/png")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("device_id", "event_id"),
        CheckConstraint("byte_size > 0 AND byte_size <= 2097152"),
    )


class DeviceTelemetryReceipt(Base, IdentityMixin):
    """Delivery binding only; media and observations stay in their existing tables."""

    __tablename__ = "monitoring_device_receipts"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(20))
    session_ref: Mapped[uuid.UUID] = mapped_column(Uuid)
    policy_epoch: Mapped[int] = mapped_column(Integer)
    payload_digest: Mapped[str] = mapped_column(String(64))
    observation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("monitoring_observations.id", ondelete="CASCADE"), unique=True
    )
    screenshot_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("monitoring_private_screenshots.id", ondelete="CASCADE"), unique=True
    )
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    __table_args__ = (
        UniqueConstraint("device_id", "kind", "event_id", name="uq_device_telemetry_event"),
        CheckConstraint(
            "policy_epoch > 0 AND length(payload_digest) = 64", name="ck_telemetry_binding"
        ),
        CheckConstraint("expires_at > received_at", name="ck_telemetry_expiry"),
        CheckConstraint(
            "(kind='activity' AND observation_id IS NOT NULL AND screenshot_id IS NULL) OR (kind='screenshot' AND screenshot_id IS NOT NULL AND observation_id IS NULL)",
            name="ck_telemetry_target",
        ),
    )


class LiveViewSession(Base, IdentityMixin):
    __tablename__ = "monitoring_live_view_sessions"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"), index=True)
    assignment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("device_assignments.id"))
    requester_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    auth_session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("auth_sessions.id"))
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    purpose: Mapped[str] = mapped_column(String(500))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(30), default="pending_consent")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(String(40))
    __table_args__ = (
        UniqueConstraint("requester_id", "request_id"),
        CheckConstraint("state IN ('pending_consent','denied','ended','expired','failed')"),
    )
