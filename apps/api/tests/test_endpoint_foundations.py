"""Synthetic policy/accounting only; no Windows APIs, collectors or live data."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.domains.monitoring.endpoint_foundations import (
    CaptureContext,
    CapturePolicy,
    IntervalInput,
    StateInterval,
    UninstallAuthorizationIntent,
    UsageClassification,
    UsageInterval,
    Window,
    account_intervals,
    capture_decision,
    uninstall_intent_eligible,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
DEVICE = uuid.uuid4()
SESSION = uuid.uuid4()


def interval(start, end, **extra):
    return dict(
        device_id=DEVICE,
        session_id=SESSION,
        started_at=NOW + timedelta(seconds=start),
        ended_at=NOW + timedelta(seconds=end),
        **extra,
    )


def account(states, usage=()):
    return account_intervals(
        IntervalInput(
            window=Window(**interval(0, 600)),
            states=[StateInterval(**interval(a, b, state=s)) for a, b, s in states],
            usage=[UsageInterval(**interval(a, b, identity=i)) for a, b, i in usage],
        )
    )


def test_idle_is_excluded_from_usage_and_attendance_is_unknown():
    result = account([(0, 300, "ACTIVE"), (300, 600, "IDLE")], [(0, 600, "Editor")])
    assert result["active_usage_seconds"] == {"editor": 300}
    assert result["state_seconds"] == {"ACTIVE": 300, "IDLE": 300, "OFFLINE": 0, "UNKNOWN": 0}
    assert result["observed_seconds"] == 600
    assert (
        result["attendance_seconds"]
        is result["system_uptime_seconds"]
        is result["productivity_score"]
        is None
    )


def test_duplicate_conflict_and_unobserved_coverage_are_not_double_counted():
    result = account(
        [(0, 120, "ACTIVE"), (0, 120, "ACTIVE"), (60, 180, "IDLE"), (300, 400, "OFFLINE")]
    )
    assert result["state_seconds"] == {"ACTIVE": 60, "IDLE": 60, "OFFLINE": 100, "UNKNOWN": 380}
    assert sum(result["state_seconds"].values()) == 600


def test_overlapping_apps_are_not_attributed_and_intervals_clip():
    result = account(
        [(-100, 700, "ACTIVE")], [(0, 300, "Editor"), (0, 300, "EDITOR"), (200, 400, "Browser")]
    )
    assert result["active_usage_seconds"] == {"editor": 200, "browser": 100}
    assert result["ambiguous_usage_seconds"] == 100


@pytest.mark.parametrize("change", [{"session_id": uuid.uuid4()}, {"device_id": uuid.uuid4()}])
def test_mixed_identity_context_rejected(change):
    with pytest.raises(ValidationError):
        IntervalInput(
            window=Window(**interval(0, 600)),
            states=[StateInterval(**{**interval(0, 60, state="ACTIVE"), **change})],
        )


@pytest.mark.parametrize(
    "change",
    [
        {"started_at": NOW.replace(tzinfo=None)},
        {"ended_at": NOW},
        {"ended_at": NOW + timedelta(days=2)},
    ],
)
def test_invalid_windows_rejected(change):
    with pytest.raises(ValidationError):
        Window(**{**interval(0, 600), **change})


def test_bounded_inputs_and_minimized_app_identity():
    state = StateInterval(**interval(0, 60, state="ACTIVE"))
    with pytest.raises(ValidationError):
        IntervalInput(window=Window(**interval(0, 600)), states=[state] * 1001)
    with pytest.raises(ValidationError):
        UsageInterval(**interval(0, 60, identity="https://private.invalid/path?token=x"))


def context(**changes):
    return CaptureContext(
        **{
            **dict(
                now=NOW,
                observed_at=NOW,
                last_input_at=NOW,
                consent_expires_at=NOW + timedelta(minutes=1),
                state="ACTIVE",
                session_locked=False,
                assigned_identity_verified=True,
            ),
            **changes,
        }
    )


def policy(**changes):
    return CapturePolicy(
        **{
            **dict(
                collection_enabled=True,
                screenshots_enabled=True,
                policy_expires_at=NOW + timedelta(minutes=5),
            ),
            **changes,
        }
    )


def test_capture_default_off_and_resume_requires_every_gate():
    assert not capture_decision(
        CapturePolicy(policy_expires_at=NOW + timedelta(minutes=1)), context()
    )["eligible"]
    assert capture_decision(policy(), context()) == {
        "eligible": True,
        "reason": "eligible",
        "capture_implemented": False,
    }
    assert not capture_decision(policy(), context(last_input_at=NOW - timedelta(seconds=300)))[
        "eligible"
    ]
    assert capture_decision(policy(), context(last_input_at=NOW - timedelta(seconds=299)))[
        "eligible"
    ]
    assert not capture_decision(policy(), context(consent_expires_at=NOW))["eligible"]


@pytest.mark.parametrize(
    "changes",
    [
        {"state": "IDLE"},
        {"state": "OFFLINE"},
        {"state": "UNKNOWN"},
        {"session_locked": True},
        {"assigned_identity_verified": False},
        {"observed_at": NOW - timedelta(seconds=31)},
        {"observed_at": NOW + timedelta(seconds=1)},
        {"last_input_at": NOW + timedelta(seconds=1)},
        {"consent_expires_at": None},
    ],
)
def test_capture_fails_closed(changes):
    assert not capture_decision(policy(), context(**changes))["eligible"]


@pytest.mark.parametrize("value", [0, 59, 3601])
def test_idle_threshold_validation(value):
    with pytest.raises(ValidationError):
        policy(idle_threshold_seconds=value)


def test_classifications_are_not_enforcement_or_productivity_scores():
    assert UsageClassification(category="Restricted").enforcement_status == "not_implemented"
    with pytest.raises(ValidationError):
        UsageClassification(category="Productive")


def test_uninstall_intent_is_device_bound_expiring_and_never_a_command():
    intent = UninstallAuthorizationIntent(
        authorization_id=uuid.uuid4(),
        device_id=DEVICE,
        administrator_id=uuid.uuid4(),
        reason="Approved lab removal",
        issued_at=NOW,
        expires_at=NOW + timedelta(minutes=10),
    )
    assert uninstall_intent_eligible(intent, device_id=DEVICE, now=NOW)
    assert not uninstall_intent_eligible(intent, device_id=uuid.uuid4(), now=NOW)
    assert not uninstall_intent_eligible(intent, device_id=DEVICE, now=intent.expires_at)
    assert not uninstall_intent_eligible(
        intent.model_copy(update={"consumed_at": NOW}), device_id=DEVICE, now=NOW
    )
    with pytest.raises(ValidationError):
        UninstallAuthorizationIntent(
            **{**intent.model_dump(), "expires_at": NOW + timedelta(minutes=16)}
        )


def test_utc_normalization_handles_dst_and_empty_identity():
    from zoneinfo import ZoneInfo

    start = datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/Los_Angeles"), fold=0)
    end = datetime(2026, 11, 1, 1, 30, tzinfo=ZoneInfo("America/Los_Angeles"), fold=1)
    value = Window(device_id=DEVICE, session_id=SESSION, started_at=start, ended_at=end)
    assert (value.ended_at - value.started_at).total_seconds() == 3600
    with pytest.raises(ValidationError):
        UsageInterval(**interval(0, 60, identity="   "))
    assert not capture_decision(policy(), context(observed_at=NOW - timedelta(seconds=5)))[
        "eligible"
    ]
