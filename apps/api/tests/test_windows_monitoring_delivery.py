"""Real ASGI device auth/storage with the actual encrypted endpoint uploader.

All identities and images are synthetic. No Windows capture or external network.
"""

import hashlib
import os
import time
import uuid
from types import SimpleNamespace

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from lingaasys_agent.delivery_queue import (
    AtomicQueueStorage,
    DurableUploadQueue,
    QueueBinding,
    TelemetryUploader,
)
from lingaasys_agent.telemetry_foundation import canonical
from lingaasys_agent.transport import HttpResponse, TransportError
from sqlalchemy import func, select
from test_device_monitoring_functional import event, image_payload, send
from test_device_monitoring_functional import telemetry as telemetry
from test_phase4b_monitoring import grant

from app.domains.monitoring.models import DeviceTelemetryReceipt, Observation, PrivateScreenshot


class Protection:
    def __init__(self):
        self.aes = AESGCM(b"t" * 32)

    def seal(self, plain, aad):
        nonce = os.urandom(12)
        return nonce + self.aes.encrypt(nonce, plain, aad)

    def open(self, raw, aad):
        return self.aes.decrypt(raw[:12], raw[12:], aad)


def test_persisted_upload_restart_after_server_commit_and_private_screenshot(telemetry, tmp_path):
    t = telemetry
    binding = QueueBinding(t["uid"], t["device_id"], "https://synthetic.invalid/api/v1", 1)

    def verify(path):
        assert path == tmp_path or tmp_path in path.parents

    with AtomicQueueStorage(tmp_path, verify=verify) as storage:
        protector = Protection()
        q = DurableUploadQueue(
            binding=binding, storage=storage, protector=protector, now=int(time.time())
        )
        activity = {"device_uid": t["uid"], "events": [event()]}
        shot = image_payload(t)
        q.enqueue("activity", activity, now=int(time.time()))
        q.enqueue("screenshot", shot, now=int(time.time()))

        class Bridge:
            base_url = binding.server_url
            interrupted = True

            def post_json(self, path, payload, *, credential):
                response = t["client"].post(
                    "/api/v1" + path,
                    json=payload,
                    headers={"Authorization": "LingaaSys360-Agent " + credential},
                )
                assert response.status_code == 200, response.text
                if self.interrupted:
                    self.interrupted = False
                    raise TransportError("Synthetic connection lost after server commit")
                return HttpResponse(response.status_code, response.json())

        transport = Bridge()
        credentials = SimpleNamespace(
            load_device_credential=lambda: t["headers"]["Authorization"].split(" ", 1)[1]
        )
        state = SimpleNamespace(
            load=lambda: SimpleNamespace(
                device_uid=binding.device_uid,
                device_id=binding.device_id,
                server_url=binding.server_url,
                allow_loopback_http=False,
            )
        )
        uploader = TelemetryUploader(
            queue=q, state_store=state, credential_store=credentials, transport=transport
        )
        now = int(time.time())
        assert uploader.run_once(now=now) == "retry_pending" and len(q.items) == 2
        # New queue/uploader object reopens the actual encrypted file after loss.
        restored = DurableUploadQueue(
            binding=binding, storage=storage, protector=protector, now=now
        )
        uploader = TelemetryUploader(
            queue=restored, state_store=state, credential_store=credentials, transport=transport
        )
        assert uploader.run_once(now=now + 2) == "accepted"
        assert uploader.run_once(now=now + 2) == "accepted" and restored.items == []
        with t["sessions"]() as db:
            assert db.scalar(select(func.count()).select_from(Observation)) == 1
            assert db.scalar(select(func.count()).select_from(PrivateScreenshot)) == 1
            assert db.scalar(select(func.count()).select_from(DeviceTelemetryReceipt)) == 2
        assert b"image_base64" not in storage.path.read_bytes()
    listing = t["client"].get(
        "/api/v1/monitoring/screenshots", headers=grant(t["client"], t["root"], "screenshots")
    )
    row = listing.json()["data"]["items"][0]
    assert (
        str(row["employee_id"]) == t["employee"]["id"] and str(row["device_id"]) == t["device_id"]
    )
    private = t["client"].get(
        f"/api/v1/monitoring/screenshots/{row['id']}/content",
        headers=grant(t["client"], t["root"], "screenshots", "content", row["id"]),
    )
    assert private.status_code == 200 and private.content.startswith(b"\x89PNG")


def test_parallel_session_overlap_is_preserved_but_same_session_conflicts(telemetry):
    t = telemetry
    original = event("ACTIVE")
    assert send(t, original).status_code == 200
    assert send(t, {**original, "event_id": str(uuid.uuid4()), "state": "IDLE"}).status_code == 409
    other = {
        **original,
        "event_id": str(uuid.uuid4()),
        "session_ref": str(uuid.uuid4()),
        "state": "LOCKED",
    }
    assert send(t, other).status_code == 200
    response = t["client"].get(
        "/api/v1/monitoring/activity/daily", headers=grant(t["client"], t["root"], "activity")
    )
    data = response.json()["data"]["items"]
    assert (
        len(data) == 1
        and data[0]["state_seconds"]["UNKNOWN"] == 60
        and data[0]["observed_seconds"] == 0
    )
    # Same device assignment, no invented SID -> Employee UUID mapping.
    assert data[0]["employee_id"] == t["employee"]["id"]


def test_receipts_bind_exact_canonical_request_device_and_policy(telemetry):
    t = telemetry
    payload = {"device_uid": t["uid"], "events": [event()]}
    response = t["client"].post(
        "/api/v1/agent/monitoring/activity", headers=t["headers"], json=payload
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["submission_sha256"] == hashlib.sha256(canonical(payload)).hexdigest()
    assert (data["device_uid"], data["device_id"], data["policy_epoch"]) == (
        t["uid"],
        t["device_id"],
        1,
    )
    assert data["native_collection_qualified"] is False and "credential" not in response.text
