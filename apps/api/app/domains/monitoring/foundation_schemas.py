"""Strict minimized operator input; these schemas do not authorize collection."""

import uuid
from datetime import date, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    model_validator,
)

Module = Literal["attendance", "activity", "usage", "productivity", "usb", "screenshots"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AccessWrite(Strict):
    module: Module
    action: Literal["read", "export", "content"] = "read"
    object_id: uuid.UUID | None = None
    reason: str = Field(min_length=5, max_length=200)

    @model_validator(mode="after")
    def content_object(self):
        if (self.action == "content") != (self.object_id is not None):
            raise ValueError("Content authorization requires exactly one object")
        if self.action == "content" and self.module != "screenshots":
            raise ValueError("Content is supported only for screenshots")
        if self.action == "export" and self.module not in {
            "attendance",
            "activity",
            "usage",
            "usb",
        }:
            raise ValueError("Export unavailable for this module")
        return self


class AttendanceWrite(Strict):
    employee_id: uuid.UUID
    work_date: date
    time_zone: str = Field(max_length=80)
    clock_in_at: AwareDatetime | None = None
    clock_out_at: AwareDatetime | None = None
    status: Literal["present", "absent", "leave", "incomplete"]
    correction_reason: str = Field(min_length=5, max_length=500)

    @model_validator(mode="after")
    def times(self):
        try:
            zone = ZoneInfo(self.time_zone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("Choose an IANA timezone") from None
        if self.status == "present" and not (self.clock_in_at and self.clock_out_at):
            raise ValueError("Present requires clock in and out")
        if self.status == "incomplete" and (not self.clock_in_at or self.clock_out_at):
            raise ValueError("Incomplete requires clock in only")
        if self.status in {"absent", "leave"} and (self.clock_in_at or self.clock_out_at):
            raise ValueError("This status cannot have clock times")
        if self.clock_in_at and self.clock_in_at.astimezone(zone).date() != self.work_date:
            raise ValueError("Clock in must match local work date")
        if self.clock_out_at and (
            not self.clock_in_at
            or not timedelta(0) < self.clock_out_at - self.clock_in_at <= timedelta(hours=36)
        ):
            raise ValueError("Ordered shift must not exceed 36 hours")
        return self


class AttendanceCorrection(AttendanceWrite):
    expected_revision: int = Field(ge=1)


class ObservationWrite(Strict):
    event_id: uuid.UUID
    device_id: uuid.UUID
    kind: Literal["activity", "application", "domain", "usb"]
    occurred_at: AwareDatetime
    ended_at: AwareDatetime | None = None
    state: (
        Literal["ACTIVE", "IDLE", "BREAK", "OFFLINE", "UNKNOWN", "attached", "detached"] | None
    ) = None
    identity: str | None = Field(default=None, max_length=255)
    serial_number: SecretStr | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def minimized(self):
        if self.kind == "usb":
            if self.state not in {"attached", "detached"} or self.ended_at or self.identity:
                raise ValueError(
                    "USB accepts normalized type and optional redacted identifier only"
                )
        else:
            if (
                not self.ended_at
                or not timedelta(0) < self.ended_at - self.occurred_at <= timedelta(days=1)
                or self.serial_number
            ):
                raise ValueError("Ordered interval up to one day required")
            if self.kind == "activity":
                if (
                    self.state not in {"ACTIVE", "IDLE", "BREAK", "OFFLINE", "UNKNOWN"}
                    or self.identity
                ):
                    raise ValueError("Activity requires a supported state without content")
            else:
                if not self.identity or self.state or any(ord(char) < 32 for char in self.identity):
                    raise ValueError("A normalized identity is required")
                if self.kind == "domain":
                    value = self.identity.lower().rstrip(".")
                    if any(char in value for char in "/:@?#\\ "):
                        raise ValueError("Only a domain name is accepted, never a URL")
                    try:
                        value = value.encode("idna").decode("ascii")
                    except UnicodeError:
                        raise ValueError("Invalid domain") from None
                    labels = value.split(".")
                    if len(labels) < 2 or any(
                        not label
                        or len(label) > 63
                        or label.startswith("-")
                        or label.endswith("-")
                        or not all(c.isalnum() or c == "-" for c in label)
                        for label in labels
                    ):
                        raise ValueError("Invalid domain")
                    self.identity = value
                elif any(char in self.identity for char in "/\\:"):
                    raise ValueError("Application identity cannot contain paths or URLs")
                else:
                    self.identity = " ".join(self.identity.split()).casefold()
        return self


class ObservationBatch(Strict):
    observations: list[ObservationWrite] = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=5, max_length=200)


class ScreenshotWrite(Strict):
    event_id: uuid.UUID
    device_id: uuid.UUID
    captured_at: AwareDatetime
    image_base64: SecretStr = Field(max_length=2_796_204)
    authorization_reason: str = Field(min_length=5, max_length=200)


class LiveRequest(Strict):
    request_id: uuid.UUID
    device_id: uuid.UUID
    purpose: str = Field(min_length=5, max_length=500)


class ConsentWrite(Strict):
    consent: Literal["approve", "deny"]
    # Positive endpoint consent is deliberately not accepted from a viewer.


class Envelope[T](BaseModel):
    data: T


class AppliedRange(BaseModel):
    date_from: date
    date_to: date


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int
    as_of: AwareDatetime
    time_zone: str
    collection_status: Literal["not_implemented"]
    data_status: Literal["available", "none"]
    applied_range: AppliedRange
    limitations: list[str]


class AttendanceRead(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    department_id: uuid.UUID
    work_date: date
    time_zone: str
    clock_in_at: AwareDatetime | None
    clock_out_at: AwareDatetime | None
    status: Literal["present", "absent", "leave", "incomplete"]
    source: Literal["manual"]
    revision: int
    updated_at: AwareDatetime


class ObservationRead(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    kind: Literal["activity", "application", "domain", "usb"]
    device_id: uuid.UUID
    employee_id: uuid.UUID
    department_id: uuid.UUID
    occurred_at: AwareDatetime
    ended_at: AwareDatetime | None
    duration_seconds: int
    state: str | None
    identity: str | None
    classification: Literal["productive", "neutral", "unproductive"]
    rule_source: str
    classification_version: str
    serial_display: Literal["[redacted]"] | None
    source: Literal["operator_import", "device_agent"]
    expires_at: AwareDatetime


class ScreenshotRead(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    employee_id: uuid.UUID
    department_id: uuid.UUID
    captured_at: AwareDatetime
    expires_at: AwareDatetime
    byte_size: int
    width: int
    height: int
    content_type: Literal["image/png"]
    availability: Literal["available", "expired", "deleted"]


class AccessRead(BaseModel):
    id: uuid.UUID
    expires_at: AwareDatetime
    module: Module
    action: Literal["read", "export", "content"]
    object_id: uuid.UUID | None
    notice: str


class LiveRead(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    department_id: uuid.UUID
    requester_id: uuid.UUID
    purpose: str
    state: Literal["pending_consent", "denied", "ended", "expired", "failed"]
    operator_approved: bool
    endpoint_consent: Literal["not_implemented"]
    streaming_status: Literal["not_implemented"]
    expires_at: AwareDatetime
    ended_at: AwareDatetime | None
    end_reason: str | None


class AggregateItem(BaseModel):
    kind: Literal["application", "domain"]
    identity: str
    observed_seconds: float


class AnalyticsRead(BaseModel):
    items: list[AggregateItem]
    total: int
    page: int
    page_size: int
    applied_range: AppliedRange
    as_of: AwareDatetime
    time_zone: Literal["UTC"]
    collection_status: Literal["not_implemented"]
    data_status: Literal["available", "none"]
    matched_observations: int
    observed_seconds: float
    classification_seconds: dict[Literal["productive", "neutral", "unproductive"], float]
    overlap_seconds: float
    coverage_percent: None
    employee_productivity_score: None
    classification_basis: Literal["recorded_operator_observations"]
    limitations: list[str]


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: list[dict] | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorInfo


class AttendanceRevisionRead(BaseModel):
    revision: int
    reason: str
    snapshot: AttendanceRead
    created_at: AwareDatetime


class ModuleCapabilityRead(BaseModel):
    read_status: Literal["available", "disabled"]
    collection_status: Literal["not_implemented"]
    retention_status: Literal[
        "business_policy_pending", "read_expiry_enforced_purge_manual", "not_enforced"
    ]
    reason: Literal["no_agent_collection"]
    requires_access_authorization: bool
    data_status: Literal["available", "none"] | None


class LiveCapabilityRead(BaseModel):
    control_status: Literal["available", "disabled"]
    endpoint_consent: Literal["not_implemented"]
    streaming: Literal["not_implemented"]
    can_request: bool


class CapabilitiesRead(BaseModel):
    modules: dict[Module, ModuleCapabilityRead]
    live_view: LiveCapabilityRead
    schema_revision_required: Literal["4b7e91a0c2d3"]


class ImportRead(BaseModel):
    ids: list[uuid.UUID]
    created: int
    duplicate_count: int
    source: Literal["operator_import"]
    collection_status: Literal["not_implemented"]


class RetentionRead(BaseModel):
    observations_purged: int
    media_purged: int
    access_authorizations_purged: int
    live_sessions_ended: int
    execution: Literal["bounded_manual_only"]
    attendance: str
