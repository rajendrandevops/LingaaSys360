"""Explicitly composed per-session collection -> authenticated frame -> durable queue.

Not registered in service.py, CLI or Setup. The future qualified helper host
owns native authorization, protected ephemeral key handoff and actual IPC peers.
Device credentials remain solely in the service-side uploader.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
from contextlib import contextmanager
from datetime import UTC, datetime

from .delivery_queue import QueueBinding, strict_json, validate_submission
from .telemetry_foundation import TelemetryRefused, activity_submission, canonical


class MonitoringChannel:
    """Reuse the existing ephemeral per-session HMAC design for bounded uploads.

    Native pipe/token authentication is still required; possession of this
    in-process object or a caller-supplied Session is not OS authorization.
    """

    def __init__(self, *, key: bytes, binding: QueueBinding, session, policy):
        if (
            not isinstance(key, bytes)
            or len(key) != 32
            or policy.epoch != binding.policy_epoch
            or policy.retention_seconds != binding.retention_seconds
            or not policy.enabled
            or not policy.disclosed
            or session.session_id <= 0
            or not session.connected
            or (session.rdp and not policy.allow_rdp)
        ):
            raise TelemetryRefused("MONITORING_CHANNEL_DENIED")
        self.key, self.binding, self.session, self.policy = (
            key,
            binding,
            session,
            policy,
        )
        self.sent = self.received = 0
        self.closed = False

    def close(self):
        self.closed, self.key = True, b""

    def encode(self, kind, body, *, now):
        if self.closed:
            raise TelemetryRefused("MONITORING_CHANNEL_CLOSED")
        validate_submission(kind, body, self.binding, now=now)
        self.sent += 1
        frame = {
            "device_id": self.binding.device_id,
            "session_id": self.session.session_id,
            "user_sid": self.session.user_sid,
            "generation": self.session.generation,
            "policy_epoch": self.policy.epoch,
            "sequence": self.sent,
            "at": now,
            "kind": kind,
            "body": body,
        }
        data = canonical(frame)
        if len(data) > 3 * 1024 * 1024:
            raise TelemetryRefused("MONITORING_FRAME_TOO_LARGE")
        return data, hmac.new(self.key, data, hashlib.sha256).hexdigest()

    def accept(self, data, mac, *, session, policy, now):
        if (
            self.closed
            or policy != self.policy
            or (session.session_id, session.user_sid, session.generation)
            != (self.session.session_id, self.session.user_sid, self.session.generation)
            or not session.connected
            or (session.rdp and not policy.allow_rdp)
        ):
            self.close()
            raise TelemetryRefused("MONITORING_CHANNEL_CHANGED")
        try:
            if (
                not isinstance(data, bytes)
                or len(data) > 3 * 1024 * 1024
                or not isinstance(mac, str)
                or not hmac.compare_digest(
                    mac, hmac.new(self.key, data, hashlib.sha256).hexdigest()
                )
            ):
                raise ValueError()
            frame = strict_json(data)
            if (
                set(frame)
                != {
                    "device_id",
                    "session_id",
                    "user_sid",
                    "generation",
                    "policy_epoch",
                    "sequence",
                    "at",
                    "kind",
                    "body",
                }
                or (
                    frame["device_id"],
                    frame["session_id"],
                    frame["user_sid"],
                    frame["generation"],
                    frame["policy_epoch"],
                )
                != (
                    self.binding.device_id,
                    session.session_id,
                    session.user_sid,
                    session.generation,
                    policy.epoch,
                )
                or any(
                    type(frame[k]) is not int
                    for k in (
                        "session_id",
                        "generation",
                        "policy_epoch",
                        "sequence",
                        "at",
                    )
                )
                or frame["sequence"] != self.received + 1
                or not now - 30 <= frame["at"] <= now
                or (frame["kind"] == "screenshot" and not session.unlocked)
            ):
                raise ValueError()
            validate_submission(frame["kind"], frame["body"], self.binding, now=now)
        except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
            raise TelemetryRefused("MONITORING_FRAME_REFUSED") from None
        self.received = frame["sequence"]
        return frame["kind"], frame["body"]


class UserSessionMonitoring:
    """No device credential or persistent file is available to this helper object."""

    def __init__(self, *, activity, screenshots=None):
        self.activity, self.screenshots = activity, screenshots

    def poll(self):
        events = self.activity.poll()
        sample, tracker = self.activity.last_sample, self.activity.tracker
        if sample is None or tracker is None:
            return []
        result = []
        if events:
            result.append(
                (
                    "activity",
                    activity_submission(
                        events,
                        device_uid=self.activity.device_uid,
                        session_ref=tracker.session_ref,
                        session=sample.session,
                        policy=self.activity.policy,
                        now=sample.at,
                    ),
                )
            )
        if (
            self.screenshots is not None
            and sample.session.unlocked
            and self.activity.last_state == "ACTIVE"
        ):
            try:
                if self.screenshots.policy.activity != self.activity.policy:
                    raise TelemetryRefused("MONITORING_CAPTURE_POLICY_CHANGED")
                image = self.screenshots.poll()
                if image is not None and (
                    image.session != sample.session
                    or type(image.captured_at) is not int
                    or not sample.at <= image.captured_at <= sample.at + 5
                ):
                    raise TelemetryRefused("MONITORING_CAPTURE_BINDING_CHANGED")
            except TelemetryRefused:
                image = None  # Denied capture must not lose activity.
            if image is not None:
                result.append(
                    (
                        "screenshot",
                        {
                            "device_uid": self.activity.device_uid,
                            "event_id": image.event_id,
                            "session_ref": tracker.session_ref,
                            "policy_epoch": self.activity.policy.epoch,
                            "captured_at": datetime.fromtimestamp(
                                image.captured_at, UTC
                            ).isoformat(),
                            "image_type": "image/png",
                            "image_base64": base64.b64encode(image.png).decode("ascii"),
                        },
                    )
                )
        return result


class ServiceMonitoringReceiver:
    def __init__(self, *, queue, channel):
        if queue.binding != channel.binding:
            raise TelemetryRefused("MONITORING_RECEIVER_BINDING_CHANGED")
        self.queue, self.channel = queue, channel
        self.pending = None

    def accept(self, data, mac, *, session, policy, now):
        if self.pending is not None:
            raise TelemetryRefused("MONITORING_PERSISTENCE_PENDING")
        kind, body = self.channel.accept(
            data, mac, session=session, policy=policy, now=now
        )
        self.pending = (kind, body)
        return self.retry_pending(now=now)

    def retry_pending(self, *, now):
        if self.pending is None:
            return None
        item_id = self.queue.enqueue(*self.pending, now=now)
        self.pending = (
            None  # Only after encrypted persistence; never after pipe receipt alone.
        )
        return item_id


@contextmanager
def native_delivery(
    *, directory, state_store, credential_store, policy, now, authorization=None
):
    """Concrete service-side composition, disabled before state/credential access.

    No paths or authority are supplied by a helper frame. A qualified protected
    host must own these arguments and lifecycle; the installed service is untouched.
    """
    from . import __version__
    from .credentials import WindowsDpapiCredentialStore
    from .delivery_queue import (
        AtomicQueueStorage,
        DurableUploadQueue,
        TelemetryUploader,
        WindowsDpapiQueueProtector,
    )
    from .transport import UrlLibTransport
    from .windows.session_collection import UnqualifiedNative

    (authorization or UnqualifiedNative()).require("protected_telemetry_delivery")
    if (
        not policy.enabled
        or not policy.disclosed
        or not isinstance(credential_store, WindowsDpapiCredentialStore)
    ):
        raise TelemetryRefused("MONITORING_DELIVERY_DENIED")
    state = state_store.load()
    if not state.enrolled or state.allow_loopback_http:
        raise TelemetryRefused("MONITORING_VERIFIED_HTTPS_REQUIRED")
    binding = QueueBinding(
        state.device_uid,
        state.device_id,
        state.server_url,
        policy.epoch,
        retention_seconds=policy.retention_seconds,
    )
    with AtomicQueueStorage(directory) as storage:
        queue = DurableUploadQueue(
            binding=binding,
            storage=storage,
            protector=WindowsDpapiQueueProtector(credential_store),
            now=now,
        )
        transport = UrlLibTransport(
            base_url=binding.server_url, agent_version=__version__
        )
        yield (
            queue,
            TelemetryUploader(
                queue=queue,
                state_store=state_store,
                credential_store=credential_store,
                transport=transport,
            ),
        )
