"""Synthetic sessions/keys/AEAD callbacks; no telemetry or native desktop I/O."""

import hashlib
import hmac
from dataclasses import replace

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from lingaasys_agent.telemetry_foundation import (
    BoundedOutbox,
    HelperChannel,
    Policy,
    Session,
    TelemetryRefused,
    canonical,
)

SESSION = Session(1, "S-1-5-21-1-2-3-1001", 1)
KEY = b"k" * 32
POLICY = Policy(
    1,
    enabled=True,
    disclosed=True,
    applications=frozenset({"editor.exe"}),
    domains=frozenset({"example.test"}),
)


def channel(policy=POLICY):
    return HelperChannel(
        key=KEY, device_uid="synthetic-uid", session=SESSION, policy=policy
    )


def frame(**kw):
    return dict(
        device_uid="synthetic-uid",
        session_id=1,
        user_sid=SESSION.user_sid,
        generation=1,
        policy_epoch=1,
        sequence=1,
        captured_at=1000,
        kind="activity",
        seconds=30,
        identity="ACTIVE",
        **kw,
    )


def mac(f):
    return hmac.new(KEY, canonical(f), hashlib.sha256).hexdigest()


def event():
    f = frame()
    return channel().accept(f, mac(f), session=SESSION, now=1000)


@pytest.mark.parametrize(
    "session",
    [
        replace(SESSION, session_id=0),
        replace(SESSION, connected=False),
        replace(SESSION, unlocked=False),
        replace(SESSION, rdp=True),
        replace(SESSION, generation=2),
        replace(SESSION, user_sid="S-1-5-21-1-2-3-1002"),
    ],
)
def test_session_boundaries_close_channel(session):
    c = channel()
    f = frame()
    with pytest.raises(TelemetryRefused):
        c.accept(f, mac(f), session=session, now=1000)
    with pytest.raises(TelemetryRefused):
        c.accept(f, mac(f), session=SESSION, now=1000)


@pytest.mark.parametrize(
    "policy",
    [Policy(1), replace(POLICY, enabled=False), replace(POLICY, disclosed=False)],
)
def test_disabled_or_undisclosed_never_accepts(policy):
    f = frame()
    with pytest.raises(TelemetryRefused):
        channel(policy).accept(f, mac(f), session=SESSION, now=1000)


@pytest.mark.parametrize(
    "change",
    [
        {"sequence": 2},
        {"captured_at": 900},
        {"captured_at": 1001},
        {"seconds": 61},
        {"seconds": True},
        {"kind": "screenshot"},
        {"kind": "keystroke"},
        {"identity": "password"},
        {"kind": "application", "identity": "C:/secret.exe"},
        {"kind": "domain", "identity": "https://example.test/?secret=1"},
    ],
)
def test_bad_samples_refused(change):
    f = frame()
    f.update(change)
    with pytest.raises(TelemetryRefused):
        channel().accept(f, mac(f), session=SESSION, now=1000)


def test_auth_replay_and_explicit_native_rdp_policy():
    f = frame()
    c = channel()
    with pytest.raises(TelemetryRefused):
        c.accept(f, "0" * 64, session=SESSION, now=1000)
    assert c.accept(f, mac(f), session=SESSION, now=1000)["identity"] == "ACTIVE"
    with pytest.raises(TelemetryRefused):
        c.accept(f, mac(f), session=SESSION, now=1000)
    rdp = replace(SESSION, rdp=True)
    c = HelperChannel(
        key=KEY,
        device_uid="synthetic-uid",
        session=rdp,
        policy=replace(POLICY, allow_rdp=True),
    )
    assert c.accept(f, mac(f), session=rdp, now=1000)


def test_minimized_application_domain_and_idle():
    for kind, identity in [
        ("activity", "IDLE"),
        ("application", "editor.exe"),
        ("domain", "example.test"),
    ]:
        f = frame()
        f.update(kind=kind, identity=identity)
        result = channel().accept(f, mac(f), session=SESSION, now=1000)
        assert result["identity"] == identity and "window_title" not in result


def test_unknown_field_refused_without_secret_echo():
    f = frame()
    f["password"] = "SYNTHETIC-SECRET"
    with pytest.raises(TelemetryRefused) as e:
        channel().accept(f, mac(f), session=SESSION, now=1000)
    assert "SYNTHETIC-SECRET" not in str(e.value)


def test_queue_full_ack_copy_retention_and_retry():
    q = BoundedOutbox(device_uid="synthetic-uid", policy=POLICY, max_events=1)
    e = event()
    q.enqueue(e, now=1000)
    e["identity"] = "tampered"
    with pytest.raises(TelemetryRefused):
        q.enqueue(event(), now=1000)
    batch = q.batch(now=1000)
    assert batch[0]["identity"] == "ACTIVE"
    with pytest.raises(TelemetryRefused):
        q.acknowledge(["unknown"])
    assert q.events
    assert [q.retry_delay() for _ in range(9)] == [1, 2, 4, 8, 16, 32, 60, 60, 60]
    q.acknowledge([batch[0]["event_id"]])
    assert not q.events
    q.enqueue(event(), now=1000)
    q.prune(5000)
    assert not q.events and q.expired == 1


def test_protected_checkpoint_recovery_and_wrong_binding_refusal():
    key = AESGCM.generate_key(128)
    aead = AESGCM(key)

    def seal(data, aad):
        return b"0" * 12 + aead.encrypt(b"0" * 12, data, aad)

    def open_sealed(data, aad):
        return aead.decrypt(data[:12], data[12:], aad)

    q = BoundedOutbox(device_uid="synthetic-uid", policy=POLICY)
    q.enqueue(event(), now=1000)
    snapshot = q.checkpoint(seal)
    assert b"synthetic-uid" not in snapshot
    restored = BoundedOutbox(device_uid="synthetic-uid", policy=POLICY)
    restored.restore(snapshot, open_sealed, now=1001)
    assert restored.batch(now=1001) == q.batch(now=1001)
    wrong = BoundedOutbox(device_uid="different-uid", policy=POLICY)
    with pytest.raises(TelemetryRefused):
        wrong.restore(snapshot, open_sealed, now=1001)
    assert not wrong.events


def test_queue_rejects_wrong_device_epoch_extra_content_and_disabled_policy():
    q = BoundedOutbox(device_uid="synthetic-uid", policy=POLICY)
    for update in [
        {"device_uid": "other"},
        {"policy_epoch": 2},
        {"password": "SYNTHETIC"},
        {"kind": "screenshot"},
    ]:
        e = event()
        e.update(update)
        with pytest.raises(TelemetryRefused):
            q.enqueue(e, now=1000)
    q = BoundedOutbox(device_uid="synthetic-uid", policy=Policy(1))
    with pytest.raises(TelemetryRefused):
        q.enqueue(event(), now=1000)
