"""Pure endpoint policy/accounting foundations. No collector, network, DB or OS access.

Callers must supply authorized, event-time-bound observations. Nothing in this
module grants consent, starts capture, interprets attendance or issues commands.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    @field_validator("*", mode="after")
    @classmethod
    def utc_instants(cls, value):
        return value.astimezone(UTC) if isinstance(value, datetime) and value.tzinfo else value


class Window(Strict):
    device_id: uuid.UUID
    session_id: uuid.UUID
    started_at: AwareDatetime
    ended_at: AwareDatetime

    @model_validator(mode="after")
    def bounded_time(self):
        if not timedelta(0) < self.ended_at - self.started_at <= timedelta(days=1):
            raise ValueError("An ordered window of at most one day is required")
        return self


class StateInterval(Window):
    state: Literal["ACTIVE", "IDLE", "OFFLINE", "UNKNOWN"]


class UsageInterval(Window):
    # Application names only; callers must apply existing domain normalization
    # before using the same accounting for domain-level observations.
    identity: str = Field(min_length=1, max_length=255, pattern=r"^[^/\\:\x00-\x1f]+$")

    @field_validator("identity")
    @classmethod
    def normalized_identity(cls, value):
        value = " ".join(value.split()).casefold()
        if not value or any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise ValueError("A minimized application identity is required")
        return value


class IntervalInput(Strict):
    window: Window
    states: list[StateInterval] = Field(max_length=1000)
    usage: list[UsageInterval] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def same_context(self):
        context = (self.window.device_id, self.window.session_id)
        if any(
            (item.device_id, item.session_id) != context for item in [*self.states, *self.usage]
        ):
            raise ValueError("Only one verified device/session context may be aggregated")
        return self


def account_intervals(value: IntervalInput) -> dict:
    """Union coverage; conflicts/gaps unknown; usage only during observed ACTIVE.

    Half-open intervals [start,end), clipped to the requested window. Duplicate
    state intervals do not multiply time. Ambiguous applications are excluded
    from per-application usage, even if active observation coverage is available.
    Uptime, session duration and attendance are deliberately not inferred.
    """
    window = value.window
    points = {window.started_at, window.ended_at}
    for row in [*value.states, *value.usage]:
        if row.started_at < window.ended_at and row.ended_at > window.started_at:
            points.update(
                (max(row.started_at, window.started_at), min(row.ended_at, window.ended_at))
            )
    points = sorted(points)
    seconds = dict.fromkeys(("ACTIVE", "IDLE", "OFFLINE", "UNKNOWN"), 0.0)
    applications: dict[str, float] = {}
    ambiguous_usage = 0.0
    for start, end in zip(points, points[1:], strict=False):
        duration = (end - start).total_seconds()
        states = {
            row.state for row in value.states if row.started_at <= start and row.ended_at >= end
        }
        state = next(iter(states)) if len(states) == 1 else "UNKNOWN"
        seconds[state] += duration
        if state != "ACTIVE":
            continue
        identities = {
            row.identity.casefold().strip()
            for row in value.usage
            if row.started_at <= start and row.ended_at >= end
        }
        if len(identities) == 1:
            identity = identities.pop()
            applications[identity] = applications.get(identity, 0.0) + duration
        elif len(identities) > 1:
            ambiguous_usage += duration
    return {
        "state_seconds": seconds,
        "observed_seconds": seconds["ACTIVE"] + seconds["IDLE"],
        "active_usage_seconds": applications,
        "ambiguous_usage_seconds": ambiguous_usage,
        "unattributed_active_seconds": seconds["ACTIVE"] - sum(applications.values()),
        "attendance_seconds": None,
        "system_uptime_seconds": None,
        "user_session_duration_seconds": None,
        "productivity_score": None,
        "limitations": [
            "Single verified device/session context only",
            "Missing or conflicting coverage is UNKNOWN",
            "Active time is not proof of productive work",
        ],
    }


class CapturePolicy(Strict):
    collection_enabled: bool = False
    screenshots_enabled: bool = False
    idle_threshold_seconds: int = Field(default=300, ge=60, le=3600)
    observation_freshness_seconds: int = Field(default=30, ge=1, le=120)
    policy_expires_at: AwareDatetime


class CaptureContext(Strict):
    now: AwareDatetime
    observed_at: AwareDatetime
    last_input_at: AwareDatetime
    consent_expires_at: AwareDatetime | None = None
    state: Literal["ACTIVE", "IDLE", "OFFLINE", "UNKNOWN"]
    session_locked: bool = True
    assigned_identity_verified: bool = False


def capture_decision(policy: CapturePolicy, context: CaptureContext) -> dict:
    """Eligibility evaluation only. Never captures, grants consent or schedules work."""
    reason = "eligible"
    observation_age = (context.now - context.observed_at).total_seconds()
    input_age = (context.now - context.last_input_at).total_seconds()
    if not policy.collection_enabled or not policy.screenshots_enabled:
        reason = "collection_disabled"
    elif policy.policy_expires_at <= context.now:
        reason = "policy_expired"
    elif not context.consent_expires_at or context.consent_expires_at <= context.now:
        reason = "consent_required"
    elif not context.assigned_identity_verified or context.session_locked:
        reason = "identity_or_session_unavailable"
    elif (
        not 0 <= observation_age <= policy.observation_freshness_seconds
        or input_age < 0
        or context.last_input_at > context.observed_at
    ):
        reason = "unobserved"
    elif context.state != "ACTIVE" or input_age >= policy.idle_threshold_seconds:
        reason = "inactive"
    return {"eligible": reason == "eligible", "reason": reason, "capture_implemented": False}


class UsageClassification(Strict):
    """Administrative label, independent of employee performance and enforcement."""

    category: Literal["Allowed", "Restricted", "Unwanted"]
    scope_department_id: uuid.UUID | None = None
    enforcement_status: Literal["not_implemented"] = "not_implemented"


class UninstallAuthorizationIntent(Strict):
    """Proposed server-side command record; NOT a token or an issuance endpoint."""

    authorization_id: uuid.UUID
    device_id: uuid.UUID
    administrator_id: uuid.UUID
    reason: str = Field(min_length=5, max_length=200)
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    consumed_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def lifetime(self):
        if not timedelta(0) < self.expires_at - self.issued_at <= timedelta(minutes=15):
            raise ValueError("Authorization intent lifetime must not exceed 15 minutes")
        if self.consumed_at and not self.issued_at <= self.consumed_at < self.expires_at:
            raise ValueError("Consumption must fall within the authorization lifetime")
        return self


def uninstall_intent_eligible(
    intent: UninstallAuthorizationIntent, *, device_id: uuid.UUID, now: AwareDatetime
) -> bool:
    # Advisory pure check only. Future transport MUST authenticate the device,
    # verify command signature, and atomically consume a persistent server record.
    return (
        intent.device_id == device_id
        and intent.consumed_at is None
        and intent.issued_at <= now < intent.expires_at
    )
