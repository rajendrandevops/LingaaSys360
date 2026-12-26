"""Actual TEMP encrypted-file recovery; injected transport, no installed state."""

import hashlib
import os
import uuid
from dataclasses import replace
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from lingaasys_agent.delivery_queue import (
    AtomicQueueStorage,
    DurableUploadQueue,
    QueueBinding,
    TelemetryUploader,
)
from lingaasys_agent.monitoring_runtime import (
    MonitoringChannel,
    ServiceMonitoringReceiver,
)
from lingaasys_agent.telemetry_foundation import (
    Policy,
    Session,
    TelemetryRefused,
    canonical,
)
from lingaasys_agent.transport import (
    AuthenticationRejected,
    HttpResponse,
    TransportError,
)

NOW = 1_800_000_100
BINDING = QueueBinding(
    "synthetic-device",
    "10000000-0000-4000-8000-000000000001",
    "https://synthetic.invalid/api/v1",
    1,
)
SESSION = Session(1, "S-1-5-21-1-2-3-1001", 1)
POLICY = Policy(1, enabled=True, disclosed=True)


class Protector:
    def __init__(self):
        self.aes = AESGCM(b"s" * 32)

    def seal(self, plain, aad):
        nonce = os.urandom(12)
        return nonce + self.aes.encrypt(nonce, plain, aad)

    def open(self, cipher, aad):
        return self.aes.decrypt(cipher[:12], cipher[12:], aad)


def body():
    return {
        "device_uid": BINDING.device_uid,
        "events": [
            {
                "event_id": str(uuid.uuid4()),
                "session_ref": str(uuid.uuid4()),
                "policy_epoch": 1,
                "occurred_at": "2027-01-15T08:00:00Z",
                "ended_at": "2027-01-15T08:01:00Z",
                "state": "ACTIVE",
            }
        ],
    }


def timestamp(payload):
    from datetime import datetime

    return (
        int(datetime.fromisoformat(payload["events"][0]["ended_at"]).timestamp()) + 10
    )


@pytest.fixture
def disk(tmp_path):
    def verify(path):
        assert path == tmp_path or tmp_path in path.parents
        assert not path.is_symlink() and not path.is_junction()

    with AtomicQueueStorage(tmp_path, verify=verify) as storage:
        yield storage, Protector()


def queue(disk, **changes):
    storage, protector = disk
    return DurableUploadQueue(
        binding=changes.pop("binding", BINDING),
        storage=storage,
        protector=protector,
        now=NOW,
        **changes,
    )


def test_receiver_refuses_channel_and_queue_device_uuid_mismatch(disk):
    q = queue(
        disk, binding=replace(BINDING, device_id="20000000-0000-4000-8000-000000000002")
    )
    channel = MonitoringChannel(
        key=b"k" * 32, binding=BINDING, session=SESSION, policy=POLICY
    )
    with pytest.raises(TelemetryRefused, match="BINDING"):
        ServiceMonitoringReceiver(queue=q, channel=channel)
    assert not q.items and not disk[0].path.exists()


def receipt(payload, **changes):
    data = {
        "accepted_event_ids": [e["event_id"] for e in payload["events"]],
        "device_id": BINDING.device_id,
        "device_uid": BINDING.device_uid,
        "policy_epoch": 1,
        "submission_sha256": hashlib.sha256(canonical(payload)).hexdigest(),
        "native_collection_qualified": False,
        **changes,
    }
    return HttpResponse(200, {"data": data})


def test_persistence_encryption_idempotent_enqueue_and_ack_cleanup(disk):
    q = queue(disk)
    payload = body()
    now = timestamp(payload)
    item = q.enqueue("activity", payload, now=now)
    assert q.enqueue("activity", payload, now=now) == item
    raw = disk[0].path.read_bytes()
    assert b"ACTIVE" not in raw and payload["events"][0]["event_id"].encode() not in raw
    restored = queue(disk)
    assert restored.items == q.items
    restored.acknowledge(item, receipt(payload), now=now)
    assert queue(disk).items == []


@pytest.mark.parametrize(
    "change", ["device", "uid", "digest", "ids", "qualification", "extra"]
)
def test_receipt_tamper_never_deletes_pending(disk, change):
    q = queue(disk)
    payload = body()
    now = timestamp(payload)
    item = q.enqueue("activity", payload, now=now)
    edits = {
        "device": {"device_id": str(uuid.uuid4())},
        "uid": {"device_uid": "another-device"},
        "digest": {"submission_sha256": "0" * 64},
        "ids": {"accepted_event_ids": []},
        "qualification": {"native_collection_qualified": True},
        "extra": {"authority": True},
    }[change]
    with pytest.raises(TelemetryRefused):
        q.acknowledge(item, receipt(payload, **edits), now=now)
    assert len(queue(disk).items) == 1


def test_truncation_binding_drift_and_full_disk_preserve_previous_snapshot(
    disk, monkeypatch
):
    q = queue(disk)
    payload = body()
    now = timestamp(payload)
    q.enqueue("activity", payload, now=now)
    original = disk[0].path.read_bytes()
    with pytest.raises(TelemetryRefused):
        queue(disk, binding=replace(BINDING, device_uid="other-device"))
    disk[0].path.write_bytes(original[:-4])
    with pytest.raises(TelemetryRefused):
        queue(disk)
    disk[0].path.write_bytes(original)  # Explicit restoration of synthetic evidence.

    def full(cipher):
        raise OSError(28, "Synthetic disk full; private diagnostics must not escape")

    monkeypatch.setattr(disk[0], "commit", full)
    with pytest.raises(TelemetryRefused, match="RECOVERY_REQUIRED"):
        q.enqueue("activity", body(), now=now)
    assert (
        q.poisoned
        and disk[0].path.read_bytes() == original
        and len(queue(disk).items) == 1
    )


def test_queue_limits_conflicts_and_duplicate_owner(disk):
    q = queue(disk, max_items=1)
    payload = body()
    now = timestamp(payload)
    q.enqueue("activity", payload, now=now)
    with pytest.raises(TelemetryRefused, match="FULL"):
        q.enqueue("activity", body(), now=now)
    payload["events"][0]["state"] = "IDLE"
    with pytest.raises(TelemetryRefused, match="CONFLICT"):
        q.enqueue("activity", payload, now=now)
    from lingaasys_agent.instance import AgentInstanceError

    with (
        pytest.raises(AgentInstanceError),
        AtomicQueueStorage(disk[0].directory, verify=disk[0].verify),
    ):
        pass


class Credentials:
    def __init__(self):
        self.value, self.calls = "SYNTHETIC-private-credential", 0

    def load_device_credential(self):
        self.calls += 1
        return self.value


class Transport:
    base_url = BINDING.server_url

    def __init__(self, *actions):
        self.actions, self.calls = list(actions), 0

    def post_json(self, path, payload, *, credential):
        self.calls += 1
        action = self.actions.pop(0)
        if isinstance(action, Exception):
            raise action
        return action(payload)


def uploader(q, transport, credentials=None):
    state = SimpleNamespace(
        device_uid=BINDING.device_uid,
        device_id=BINDING.device_id,
        server_url=BINDING.server_url,
        allow_loopback_http=False,
    )
    return TelemetryUploader(
        queue=q,
        state_store=SimpleNamespace(load=lambda: state),
        credential_store=credentials or Credentials(),
        transport=transport,
    ), state


def test_outage_restart_and_rotation_without_credential_persistence(disk):
    payload = body()
    now = timestamp(payload)
    q = queue(disk)
    q.enqueue("activity", payload, now=now)
    transport = Transport(
        TransportError("synthetic outage"), AuthenticationRejected(), receipt
    )
    credentials = Credentials()
    up, _ = uploader(q, transport, credentials)
    assert up.run_once(now=now) == "retry_pending" and len(q.items) == 1
    restored = queue(disk)
    up, _ = uploader(restored, transport, credentials)
    assert up.run_once(now=now) == "waiting" and transport.calls == 1
    assert up.run_once(now=now + 1) == "authorization_required"
    assert up.run_once(now=now + 5) == "waiting" and transport.calls == 2
    credentials.value = "SYNTHETIC-rotated-credential"
    assert up.run_once(now=now + 6) == "accepted" and not queue(disk).items
    assert b"credential" not in disk[0].path.read_bytes()


@pytest.mark.parametrize(
    "field,value",
    [
        ("device_uid", "another-device"),
        ("device_id", str(uuid.uuid4())),
        ("server_url", "https://another.invalid/api/v1"),
    ],
)
def test_identity_drift_before_credential_access(disk, field, value):
    payload = body()
    q = queue(disk)
    q.enqueue("activity", payload, now=timestamp(payload))
    credentials = Credentials()
    transport = Transport(receipt)
    up, state = uploader(q, transport, credentials)
    setattr(state, field, value)
    with pytest.raises(TelemetryRefused, match="IDENTITY_CHANGED"):
        up.run_once(now=timestamp(payload))
    assert credentials.calls == transport.calls == 0 and len(q.items) == 1


def test_tls_invalid_receipt_and_expired_events_hold_for_review(disk):
    payload = body()
    now = timestamp(payload)
    q = queue(disk)
    q.enqueue("activity", payload, now=now)
    up, _ = uploader(q, Transport(TransportError("TLS failed", retryable=False)))
    assert up.run_once(now=now) == "review_required" and q.items[0]["held"] == "review"
    assert len(queue(disk).items) == 1


def test_authenticated_helper_replay_switch_and_persist_before_ack(disk):
    payload = body()
    now = timestamp(payload)
    q = queue(disk)
    channel = MonitoringChannel(
        key=b"k" * 32, binding=BINDING, session=SESSION, policy=POLICY
    )
    receiver = ServiceMonitoringReceiver(queue=q, channel=channel)
    data, mac = channel.encode("activity", payload, now=now)
    receiver.accept(data, mac, session=SESSION, policy=POLICY, now=now)
    assert len(queue(disk).items) == 1
    with pytest.raises(TelemetryRefused):
        receiver.accept(data, mac, session=SESSION, policy=POLICY, now=now)
    data, mac = channel.encode("activity", body(), now=now)
    with pytest.raises(TelemetryRefused):
        channel.accept(
            data, mac, session=replace(SESSION, generation=2), policy=POLICY, now=now
        )
    assert channel.closed


def test_native_composition_denies_before_state_or_credential_access(tmp_path):
    from lingaasys_agent.monitoring_runtime import native_delivery

    class RefuseRead:
        def load(self):
            pytest.fail("State accessed before native gate")

    with (
        pytest.raises(TelemetryRefused, match="QUALIFICATION_REQUIRED"),
        native_delivery(
            directory=tmp_path,
            state_store=RefuseRead(),
            credential_store=None,
            policy=POLICY,
            now=NOW,
        ),
    ):
        pass


@pytest.mark.skipif(
    os.name != "nt", reason="Narrow synthetic Windows DPAPI primitive only"
)
def test_dpapi_queue_primitive_binding_without_credential_file_access(tmp_path):
    from lingaasys_agent.credentials import WindowsDpapiCredentialStore
    from lingaasys_agent.delivery_queue import WindowsDpapiQueueProtector

    store = WindowsDpapiCredentialStore(tmp_path)
    protector = WindowsDpapiQueueProtector(store)
    sealed = protector.seal(b"synthetic queue data", b"synthetic aad")
    assert protector.open(sealed, b"synthetic aad") == b"synthetic queue data"
    assert not store.path.exists()
    with pytest.raises(TelemetryRefused):
        protector.open(sealed, b"other aad")


def test_concurrent_writes_and_stale_queue_cannot_overwrite_newer_state(disk):
    from concurrent.futures import ThreadPoolExecutor

    q = queue(disk)
    payloads = [body() for _ in range(12)]
    now = timestamp(payloads[0])
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda p: q.enqueue("activity", p, now=now), payloads))
    assert len(queue(disk).items) == 12
    newer = queue(disk)
    newer.enqueue("activity", body(), now=now)
    with pytest.raises(TelemetryRefused, match="RECOVERY_REQUIRED"):
        q.enqueue("activity", body(), now=now)
    assert len(queue(disk).items) == 13 and q.poisoned


def test_only_one_uploader_uses_transport_at_a_time(disk):
    import threading

    q = queue(disk)
    payload = body()
    now = timestamp(payload)
    q.enqueue("activity", payload, now=now)
    entered, release = threading.Event(), threading.Event()

    class BlockingTransport:
        base_url = BINDING.server_url

        def post_json(self, path, payload, *, credential):
            entered.set()
            assert release.wait(5)
            return receipt(payload)

    up, _ = uploader(q, BlockingTransport())
    results = []
    thread = threading.Thread(target=lambda: results.append(up.run_once(now=now)))
    thread.start()
    try:
        assert entered.wait(5)
        assert up.run_once(now=now) == "upload_busy"
    finally:
        release.set()
        thread.join(5)
    assert results == ["accepted"] and not q.items


def test_actual_staged_write_failure_preserves_last_snapshot_and_blocks_restart(
    disk, monkeypatch
):
    q = queue(disk)
    payload = body()
    now = timestamp(payload)
    q.enqueue("activity", payload, now=now)
    original = disk[0].path.read_bytes()

    def disk_full(fd):
        raise OSError(28, "Synthetic full disk")

    monkeypatch.setattr(os, "fsync", disk_full)
    with pytest.raises(TelemetryRefused):
        q.enqueue("activity", body(), now=now)
    assert disk[0].path.read_bytes() == original
    assert len(list(disk[0].directory.glob("*.sealed-stage"))) == 1
    with pytest.raises(TelemetryRefused):
        queue(disk)
    with (
        pytest.raises(TelemetryRefused),
        AtomicQueueStorage(disk[0].directory, verify=disk[0].verify),
    ):
        pass
