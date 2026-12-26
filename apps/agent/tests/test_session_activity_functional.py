"""Pure session transitions/outbox adapter, no Windows collector or installed state."""

import uuid
from dataclasses import replace

import pytest
from lingaasys_agent.telemetry_foundation import (
    BoundedOutbox,
    Policy,
    Session,
    SessionActivityTracker,
    TelemetryRefused,
    activity_submission,
)

SESSION = Session(1, "S-1-5-21-1-2-3-1001", 1)
POLICY = Policy(1, enabled=True, disclosed=True)


def test_active_idle_locked_queue_and_minimized_wire_contract():
    tracker = SessionActivityTracker(
        device_uid="synthetic-device", session=SESSION, policy=POLICY
    )
    assert tracker.observe("ACTIVE", at=1000, session=SESSION, policy=POLICY) == []
    emitted = tracker.observe("IDLE", at=1060, session=SESSION, policy=POLICY)
    locked = replace(SESSION, unlocked=False)
    emitted += tracker.observe("LOCKED", at=1120, session=locked, policy=POLICY)
    emitted += tracker.observe("ACTIVE", at=1180, session=SESSION, policy=POLICY)
    assert [e["identity"] for e in emitted] == ["ACTIVE", "IDLE", "LOCKED"]
    box = BoundedOutbox(device_uid="synthetic-device", policy=POLICY)
    for item in emitted:
        box.enqueue(item, now=1180)
    batch = box.batch(now=1180)
    body = activity_submission(
        batch,
        device_uid="synthetic-device",
        session_ref=tracker.session_ref,
        session=SESSION,
        policy=POLICY,
        now=1180,
    )
    assert [e["state"] for e in body["events"]] == ["ACTIVE", "IDLE", "LOCKED"]
    assert "user_sid" not in str(body) and "S-1-5" not in str(body)
    assert box.retry_delay() == 1 and box.retry_delay() == 2
    assert box.batch(now=1180) == batch  # Stable IDs survive ambiguous delivery.
    box.acknowledge([e["event_id"] for e in body["events"]])
    assert box.events == []


@pytest.mark.parametrize(
    "change",
    [
        {"generation": 2},
        {"user_sid": "S-1-5-21-1-2-3-1002"},
        {"session_id": 0},
        {"connected": False},
        {"rdp": True},
    ],
)
def test_session_changes_cannot_be_rebound_silently(change):
    tracker = SessionActivityTracker(
        device_uid="synthetic-device", session=SESSION, policy=POLICY
    )
    tracker.observe("ACTIVE", at=1000, session=SESSION, policy=POLICY)
    with pytest.raises(TelemetryRefused):
        tracker.observe(
            "IDLE", at=1060, session=replace(SESSION, **change), policy=POLICY
        )
    assert tracker.closed


def test_lock_state_policy_and_unobserved_gaps_are_not_invented():
    tracker = SessionActivityTracker(
        device_uid="synthetic-device", session=SESSION, policy=POLICY
    )
    tracker.observe("ACTIVE", at=1000, session=SESSION, policy=POLICY)
    with pytest.raises(TelemetryRefused):
        tracker.observe("LOCKED", at=1060, session=SESSION, policy=POLICY)
    assert tracker.observe("IDLE", at=2000, session=SESSION, policy=POLICY) == []
    assert tracker.omitted_gap_seconds == 1000
    with pytest.raises(TelemetryRefused):
        tracker.observe(
            "ACTIVE", at=2001, session=SESSION, policy=replace(POLICY, epoch=2)
        )


def test_queued_intervals_cannot_be_relabelled_as_another_session_generation():
    tracker = SessionActivityTracker(
        device_uid="synthetic-device", session=SESSION, policy=POLICY
    )
    tracker.observe("ACTIVE", at=1000, session=SESSION, policy=POLICY)
    events = tracker.observe("IDLE", at=1060, session=SESSION, policy=POLICY)
    with pytest.raises(TelemetryRefused):
        activity_submission(
            events,
            device_uid="synthetic-device",
            session_ref=str(uuid.uuid4()),
            session=replace(SESSION, generation=2),
            policy=POLICY,
            now=1060,
        )
