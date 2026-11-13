import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    DDL,
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    and_,
    event,
    select,
)
from sqlalchemy.orm import Mapped, mapped_column, object_session, relationship
from sqlalchemy.types import TypeDecorator

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class IdentityMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class User(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "users"
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(320), unique=True, nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_super_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    password_changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    password_change_required: Mapped[bool] = mapped_column(Boolean, default=False)
    password_never_expires: Mapped[bool] = mapped_column(Boolean, default=False)
    password_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    two_factor_required: Mapped[bool] = mapped_column(Boolean, default=False)
    two_factor_method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    security_generation: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    roles: Mapped[list["Role"]] = relationship(secondary="user_roles", back_populates="users")


class Role(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "roles"
    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")
    users: Mapped[list[User]] = relationship(secondary="user_roles", back_populates="roles")
    permissions: Mapped[list["Permission"]] = relationship(
        secondary="role_permissions", back_populates="roles"
    )


class Permission(Base, IdentityMixin):
    __tablename__ = "permissions"
    key: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")
    roles: Mapped[list[Role]] = relationship(
        secondary="role_permissions", back_populates="permissions"
    )


class UserRole(Base):
    __tablename__ = "user_roles"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )


class UserDepartmentAssignment(Base):
    """Explicit organizational read/write boundary for non-root users."""

    __tablename__ = "user_department_assignments"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    department_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), primary_key=True
    )
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    assigned_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    __table_args__ = (Index("ix_user_department_assignments_department", "department_id"),)


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True
    )


class AuthSession(Base, IdentityMixin):
    __tablename__ = "auth_sessions"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    security_generation: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    authentication_strength: Mapped[str] = mapped_column(
        String(20), default="legacy", server_default="legacy"
    )
    verification_attempt_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)


class PendingAuthentication(Base, IdentityMixin):
    __tablename__ = "pending_authentications"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    security_generation: Mapped[int] = mapped_column(Integer, default=0, server_default="-1")
    required_action: Mapped[str] = mapped_column(String(40), index=True)
    method: Mapped[str | None] = mapped_column(String(30), nullable=True)
    otp_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    resend_available_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(500), nullable=True)


class TotpEnrollment(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "totp_enrollments"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    secret_ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    pending_secret_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    pending_authentication_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("pending_authentications.id"), nullable=True
    )
    pending_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("auth_sessions.id"), nullable=True
    )
    pending_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    pending_attempt_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    last_accepted_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecoveryCode(Base, IdentityMixin):
    __tablename__ = "recovery_codes"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    code_hash: Mapped[str] = mapped_column(String(255))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Department(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "departments"
    name: Mapped[str] = mapped_column(String(120), unique=True)
    code: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    description: Mapped[str] = mapped_column(String(500), default="")
    manager_name: Mapped[str] = mapped_column(String(120), default="")
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    employees: Mapped[list["Employee"]] = relationship(back_populates="department")


class Employee(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "employees"
    employee_code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    display_name: Mapped[str | None] = mapped_column(String(160), index=True, nullable=True)
    ec_number: Mapped[str | None] = mapped_column(
        String(80), unique=True, index=True, nullable=True
    )
    category: Mapped[str] = mapped_column(String(80), default="Employee", server_default="Employee")
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    department: Mapped[Department] = relationship(back_populates="employees")
    assignments: Mapped[list["DeviceAssignment"]] = relationship(back_populates="employee")


class Device(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "devices"
    device_uid: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    hostname: Mapped[str] = mapped_column(String(255), index=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    operating_system: Mapped[str | None] = mapped_column(String(160), nullable=True)
    agent_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    agent_credential_hash: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True
    )
    enrollment_status: Mapped[str] = mapped_column(String(30), default="unassigned", index=True)
    connection_status: Mapped[str] = mapped_column(String(30), default="offline", index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assignments: Mapped[list["DeviceAssignment"]] = relationship(back_populates="device")
    observed_sessions: Mapped[list["ObservedUserSession"]] = relationship(back_populates="device")


class DeviceAssignment(Base, IdentityMixin):
    __tablename__ = "device_assignments"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    department_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("departments.id"), index=True)
    assigned_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    unassigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    device: Mapped[Device] = relationship(back_populates="assignments")
    employee: Mapped[Employee] = relationship(back_populates="assignments")
    department: Mapped[Department] = relationship()
    __table_args__ = (
        Index(
            "uq_device_active_assignment",
            "device_id",
            unique=True,
            postgresql_where=(unassigned_at.is_(None)),
            sqlite_where=(unassigned_at.is_(None)),
        ),
    )


class ObservedUserSession(Base, IdentityMixin):
    __tablename__ = "observed_user_sessions"
    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), index=True
    )
    os_username: Mapped[str] = mapped_column(String(255), index=True)
    session_identifier: Mapped[str] = mapped_column(String(255))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_active_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="ended")
    device: Mapped[Device] = relationship(back_populates="observed_sessions")
    __table_args__ = (UniqueConstraint("device_id", "session_identifier"),)


class AgentEnrollment(Base, IdentityMixin):
    __tablename__ = "agent_enrollments"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id"), nullable=True)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("employees.id"), nullable=True, index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("departments.id"), nullable=True, index=True)
    max_uses: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    used_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        CheckConstraint("max_uses >= 1", name="ck_agent_enrollment_max_uses"),
        CheckConstraint("used_count >= 0 AND used_count <= max_uses", name="ck_agent_enrollment_used_count"),
        CheckConstraint(
            "(employee_id IS NULL AND department_id IS NULL) OR "
            "(employee_id IS NOT NULL AND department_id IS NOT NULL)",
            name="ck_agent_enrollment_employee_scope",
        ),
    )


class AgentUninstallAuthorization(Base, IdentityMixin):
    __tablename__ = "agent_uninstall_authorizations"
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    credential_hash: Mapped[str] = mapped_column(String(64))
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __table_args__ = (
        Index(
            "uq_agent_uninstall_pending_device",
            "device_id",
            unique=True,
            postgresql_where=and_(revoked_at.is_(None), used_at.is_(None)),
            sqlite_where=and_(revoked_at.is_(None), used_at.is_(None)),
        ),
    )


class AgentHeartbeat(Base, IdentityMixin):
    __tablename__ = "agent_heartbeats"
    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), index=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    agent_version: Mapped[str] = mapped_column(String(80))
    health_status: Mapped[str] = mapped_column(String(30), default="unknown")
    safe_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class AttendanceRecord(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "attendance_records"
    employee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    work_date: Mapped[date] = mapped_column(Date, index=True)
    clock_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    clock_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(30), index=True)
    __table_args__ = (UniqueConstraint("employee_id", "work_date"),)


class ActivityEvent(Base, IdentityMixin):
    __tablename__ = "activity_events"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    observed_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("observed_user_sessions.id"), index=True, nullable=True
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    state: Mapped[str] = mapped_column(String(30), index=True)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)


class ApplicationUsage(Base, IdentityMixin):
    __tablename__ = "application_usage"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    observed_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("observed_user_sessions.id"), nullable=True
    )
    application_name: Mapped[str] = mapped_column(String(255), index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)


class DomainUsage(Base, IdentityMixin):
    __tablename__ = "domain_usage"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    observed_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("observed_user_sessions.id"), nullable=True
    )
    application_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    domain: Mapped[str] = mapped_column(String(255), index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)


class UsbEvent(Base, IdentityMixin):
    __tablename__ = "usb_events"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    observed_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("observed_user_sessions.id"), nullable=True
    )
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    event_type: Mapped[str] = mapped_column(String(30))
    device_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    manufacturer: Mapped[str | None] = mapped_column(String(255), nullable=True)
    serial_number: Mapped[str | None] = mapped_column(String(255), nullable=True)
    drive_letter: Mapped[str | None] = mapped_column(String(20), nullable=True)


class ScreenshotMetadata(Base, IdentityMixin):
    __tablename__ = "screenshot_metadata"
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id"), index=True)
    observed_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("observed_user_sessions.id"), nullable=True
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    object_key: Mapped[str] = mapped_column(String(500), unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    content_type: Mapped[str] = mapped_column(String(100))


class ProductivityCategory(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "productivity_categories"
    key: Mapped[str] = mapped_column(String(80), unique=True)
    label: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ProductivityRule(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "productivity_rules"
    category_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("productivity_categories.id"), index=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True, index=True
    )
    classification: Mapped[str] = mapped_column(String(30), index=True)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        Index(
            "uq_productivity_rule_organization",
            "category_id",
            unique=True,
            postgresql_where=(department_id.is_(None)),
            sqlite_where=(department_id.is_(None)),
        ),
        Index(
            "uq_productivity_rule_department",
            "category_id",
            "department_id",
            unique=True,
            postgresql_where=(department_id.is_not(None)),
            sqlite_where=(department_id.is_not(None)),
        ),
    )


class Policy(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "policies"
    name: Mapped[str] = mapped_column(String(160), unique=True)
    description: Mapped[str] = mapped_column(String(1000), default="")
    policy_type: Mapped[str] = mapped_column(String(40), index=True)
    target: Mapped[str | None] = mapped_column(String(500), nullable=True)
    action: Mapped[str] = mapped_column(String(30))
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    alert_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    notification_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    scopes: Mapped[list["PolicyScope"]] = relationship(
        back_populates="policy", cascade="all, delete-orphan"
    )


class PolicyScope(Base, IdentityMixin):
    __tablename__ = "policy_scopes"
    policy_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("policies.id", ondelete="CASCADE"), index=True
    )
    scope_type: Mapped[str] = mapped_column(String(40))
    scope_identifier: Mapped[str | None] = mapped_column(String(120), nullable=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True, index=True
    )
    policy: Mapped[Policy] = relationship(back_populates="scopes")
    department: Mapped[Department | None] = relationship()


class Alert(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "alerts"
    policy_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("policies.id"), nullable=True)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("employees.id"), nullable=True, index=True
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("devices.id"), nullable=True, index=True
    )
    # Set at event time; null legacy alerts are root-only until reviewed.
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True, index=True
    )
    severity: Mapped[str] = mapped_column(String(20), index=True)
    status: Mapped[str] = mapped_column(String(30), default="open", index=True)
    rule_name: Mapped[str] = mapped_column(String(160))
    event_summary: Mapped[str] = mapped_column(String(1000))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class AlertEvent(Base, IdentityMixin):
    __tablename__ = "alert_events"
    alert_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("alerts.id", ondelete="CASCADE"), index=True
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(40))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    safe_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class NotificationConfiguration(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "notification_configurations"
    provider: Mapped[str] = mapped_column(String(40), default="smtp")
    host: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(Integer)
    security_mode: Mapped[str] = mapped_column(String(30))
    sender_address: Mapped[str] = mapped_column(String(320))
    sender_display_name: Mapped[str] = mapped_column(String(160), default="")
    auth_username: Mapped[str | None] = mapped_column(String(320), nullable=True)
    password_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=10)
    test_recipient: Mapped[str | None] = mapped_column(String(320), nullable=True)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    test_status: Mapped[str] = mapped_column(String(30), default="not_tested")
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False)


class NotificationRecipient(Base, IdentityMixin):
    __tablename__ = "notification_recipients"
    configuration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notification_configurations.id", ondelete="CASCADE"), index=True
    )
    recipient_type: Mapped[str] = mapped_column(String(10))
    address: Mapped[str] = mapped_column(String(320))
    __table_args__ = (UniqueConstraint("configuration_id", "recipient_type", "address"),)


class AuditLog(Base, IdentityMixin):
    __tablename__ = "audit_logs"
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(120), index=True)
    target_type: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    target_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
    source_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class SystemSetting(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(120), unique=True)
    value_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False)


class OrganizationProfile(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "organization_profiles"
    name: Mapped[str] = mapped_column(String(160), default="LingaaSys360")
    contact_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    timezone: Mapped[str] = mapped_column(String(80), default="Asia/Kolkata")
    logo_content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    logo_content_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    logo_filename: Mapped[str | None] = mapped_column(String(180), nullable=True)
    logo_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    compact_logo_content: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    compact_logo_content_type: Mapped[str | None] = mapped_column(String(80), nullable=True)


class ApplicationIdentity(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "application_identities"
    canonical_name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    executable_name: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    publisher: Mapped[str | None] = mapped_column(String(255), nullable=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("productivity_categories.id"), nullable=True, index=True
    )


class DomainIdentity(Base, IdentityMixin, TimestampMixin):
    __tablename__ = "domain_identities"
    domain: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("productivity_categories.id"), nullable=True, index=True
    )


class UsageObservation(Base, IdentityMixin):
    __tablename__ = "usage_observations"
    employee_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("employees.id"), nullable=True, index=True
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), index=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("departments.id"), nullable=True, index=True
    )
    application_identity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("application_identities.id"), nullable=True, index=True
    )
    domain_identity_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("domain_identities.id"), nullable=True, index=True
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    classification: Mapped[str] = mapped_column(String(30), default="neutral", index=True)
    rule_source: Mapped[str] = mapped_column(String(40), default="system_default")
    classification_reason: Mapped[str] = mapped_column(String(500), default="")
    classification_version: Mapped[str] = mapped_column(String(40), default="v1")
    context_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


# Unused administrative-delegation persistence foundation. No grants are seeded.
ADMINISTRATIVE_CAPABILITIES = (
    "users:view",
    "users:create",
    "users:edit",
    "users:disable",
    "users:assign_roles",
    "users:assign_departments",
)
DELEGATION_REVOCATION_REASONS = (
    "root_revoked",
    "role_changed",
    "grantor_inactive",
    "subject_inactive",
    "policy_changed",
    "replaced",
)


class _DelegationUTC(TypeDecorator):
    """UTC-aware interface, including SQLite's timezone-less test result values."""

    impl = DateTime
    cache_ok = True

    def __init__(self):
        super().__init__(timezone=True)

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Delegation timestamps must be timezone aware")
        return value.astimezone(UTC)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class OrganizationSecurityState(Base):
    __tablename__ = "organization_security_states"
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    deployment_slot: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )
    authorization_version: Mapped[int] = mapped_column(
        BigInteger, default=1, server_default="1", nullable=False
    )
    policy_revision: Mapped[str] = mapped_column(String(80), nullable=False)
    registry_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    __mapper_args__ = {"version_id_col": authorization_version, "version_id_generator": False}
    __table_args__ = (
        UniqueConstraint("deployment_slot", name="uq_org_security_singleton"),
        CheckConstraint("deployment_slot = 1", name="ck_org_security_singleton"),
        CheckConstraint("authorization_version > 0", name="ck_org_security_version"),
        CheckConstraint("length(trim(policy_revision)) > 0", name="ck_org_security_policy"),
        CheckConstraint(
            "length(registry_digest) = 64 AND registry_digest = lower(registry_digest)",
            name="ck_org_security_digest",
        ),
    )


class AdministrativeDelegation(Base, IdentityMixin):
    __tablename__ = "administrative_delegations"
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organization_security_states.organization_id", ondelete="RESTRICT"),
        nullable=False,
    )
    subject_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    capability: Mapped[str] = mapped_column(
        String(120), ForeignKey("permissions.key", ondelete="RESTRICT"), nullable=False
    )
    granted_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(_DelegationUTC(), default=utcnow, nullable=False)
    valid_from: Mapped[datetime] = mapped_column(_DelegationUTC(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(_DelegationUTC(), nullable=False)
    version: Mapped[int] = mapped_column(BigInteger, default=1, server_default="1", nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(_DelegationUTC(), nullable=True)
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    revocation_reason_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    departments: Mapped[list["AdministrativeDelegationDepartment"]] = relationship(
        back_populates="delegation", cascade="save-update, merge", passive_deletes="all"
    )
    __mapper_args__ = {"version_id_col": version, "version_id_generator": False}
    __table_args__ = (
        UniqueConstraint("organization_id", "id", name="uq_admin_delegation_org_id"),
        UniqueConstraint("organization_id", "request_id", name="uq_admin_delegation_request"),
        CheckConstraint("version > 0", name="ck_admin_delegation_version"),
        CheckConstraint(
            "capability IN ('users:view','users:create','users:edit','users:disable','users:assign_roles','users:assign_departments')",
            name="ck_admin_delegation_capability",
        ),
        CheckConstraint(
            "granted_by_user_id <> subject_user_id", name="ck_admin_delegation_no_self_grant"
        ),
        CheckConstraint(
            "expires_at > valid_from AND valid_from >= created_at",
            name="ck_admin_delegation_validity",
        ),
        CheckConstraint(
            "(revoked_at IS NULL AND revoked_by_user_id IS NULL AND revocation_reason_code IS NULL AND version = 1) OR (revoked_at IS NOT NULL AND revoked_by_user_id IS NOT NULL AND revocation_reason_code IS NOT NULL AND revoked_at >= created_at AND version > 1 AND revocation_reason_code IN ('root_revoked','role_changed','grantor_inactive','subject_inactive','policy_changed','replaced'))",
            name="ck_admin_delegation_revocation",
        ),
        Index(
            "ix_admin_delegation_subject_cap", "organization_id", "subject_user_id", "capability"
        ),
        Index("ix_admin_delegation_expiry", "organization_id", "expires_at"),
    )


class AdministrativeDelegationDepartment(Base):
    __tablename__ = "administrative_delegation_departments"
    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    delegation_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    department_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), primary_key=True
    )
    delegation: Mapped["AdministrativeDelegation"] = relationship(back_populates="departments")
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "delegation_id"],
            ["administrative_delegations.organization_id", "administrative_delegations.id"],
            ondelete="RESTRICT",
            name="fk_admin_delegation_scope_parent",
        ),
        Index(
            "ix_admin_delegation_scope_department",
            "organization_id",
            "department_id",
            "delegation_id",
        ),
    )


def _delegation_invariant(condition):
    if not condition:
        raise ValueError("Invalid administrative delegation transition")


def _active_root(connection, user_id):
    return (
        connection.execute(
            select(User.id).where(
                User.id == user_id,
                User.is_super_admin.is_(True),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        ).first()
        is not None
    )


@event.listens_for(OrganizationSecurityState, "before_update")
def _protect_organization_security(mapper, connection, target):
    old = (
        connection.execute(
            select(OrganizationSecurityState.__table__).where(
                OrganizationSecurityState.organization_id == target.organization_id
            )
        )
        .mappings()
        .one()
    )
    _delegation_invariant(
        target.deployment_slot == old["deployment_slot"]
        and type(target.authorization_version) is int
        and target.authorization_version >= old["authorization_version"]
    )
    if (
        target.policy_revision != old["policy_revision"]
        or target.registry_digest != old["registry_digest"]
    ):
        _delegation_invariant(target.authorization_version > old["authorization_version"])


@event.listens_for(AdministrativeDelegation, "before_insert")
def _validate_new_delegation(mapper, connection, target):
    _delegation_invariant(_active_root(connection, target.granted_by_user_id))
    subject = connection.execute(
        select(User.id).where(
            User.id == target.subject_user_id,
            User.is_super_admin.is_(False),
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    ).first()
    _delegation_invariant(subject is not None and bool(target.departments))
    ids = [scope.department_id for scope in target.departments]
    _delegation_invariant(
        len(ids) == len(set(ids))
        and all(scope.organization_id == target.organization_id for scope in target.departments)
    )
    active = set(
        connection.scalars(
            select(Department.id).where(Department.id.in_(ids), Department.status == "active")
        )
    )
    _delegation_invariant(active == set(ids))


@event.listens_for(AdministrativeDelegation, "before_update")
def _protect_delegation(mapper, connection, target):
    old = (
        connection.execute(
            select(AdministrativeDelegation.__table__).where(
                AdministrativeDelegation.id == target.id
            )
        )
        .mappings()
        .one()
    )
    immutable = (
        "organization_id",
        "subject_user_id",
        "capability",
        "granted_by_user_id",
        "created_at",
        "valid_from",
        "expires_at",
        "request_id",
    )
    _delegation_invariant(all(getattr(target, name) == old[name] for name in immutable))
    _delegation_invariant(
        old["revoked_at"] is None
        and target.revoked_at is not None
        and type(target.version) is int
        and target.version == old["version"] + 1
    )
    _delegation_invariant(_active_root(connection, target.revoked_by_user_id))


@event.listens_for(AdministrativeDelegationDepartment, "before_insert")
def _new_delegation_scope_only(mapper, connection, target):
    session = object_session(target)
    _delegation_invariant(session is not None and target.delegation in session.new)


@event.listens_for(AdministrativeDelegationDepartment, "before_update")
@event.listens_for(AdministrativeDelegationDepartment, "before_delete")
@event.listens_for(AdministrativeDelegation, "before_delete")
@event.listens_for(OrganizationSecurityState, "before_delete")
def _immutable_delegation_history(mapper, connection, target):
    raise ValueError("Administrative delegation history is immutable")


# SQLite-only counterparts for isolated metadata-created fixtures. The draft
# migration defines the PostgreSQL trigger; it has not been executed.
event.listen(
    AdministrativeDelegation.__table__,
    "after_create",
    DDL("""
CREATE TRIGGER administrative_delegation_terminal_update
BEFORE UPDATE ON administrative_delegations
WHEN OLD.revoked_at IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'Administrative delegation history is terminal'); END
""").execute_if(dialect="sqlite"),
)
event.listen(
    AdministrativeDelegation.__table__,
    "after_create",
    DDL("""
CREATE TRIGGER administrative_delegation_terminal_delete
BEFORE DELETE ON administrative_delegations
BEGIN SELECT RAISE(ABORT, 'Administrative delegation history is immutable'); END
""").execute_if(dialect="sqlite"),
)


event.listen(
    OrganizationSecurityState.__table__,
    "after_create",
    DDL("""
CREATE TRIGGER organization_security_transition_guard
BEFORE UPDATE ON organization_security_states
WHEN NEW.organization_id <> OLD.organization_id OR NEW.deployment_slot <> OLD.deployment_slot
 OR NEW.authorization_version < OLD.authorization_version
 OR ((NEW.policy_revision <> OLD.policy_revision OR NEW.registry_digest <> OLD.registry_digest)
     AND NEW.authorization_version <= OLD.authorization_version)
BEGIN SELECT RAISE(ABORT, 'Invalid organization security transition'); END
""").execute_if(dialect="sqlite"),
)
event.listen(
    OrganizationSecurityState.__table__,
    "after_create",
    DDL("""
CREATE TRIGGER organization_security_delete_guard
BEFORE DELETE ON organization_security_states
BEGIN SELECT RAISE(ABORT, 'Organization security history is immutable'); END
""").execute_if(dialect="sqlite"),
)
