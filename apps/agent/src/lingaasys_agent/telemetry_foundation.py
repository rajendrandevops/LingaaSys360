"""Disabled session-helper contracts, never a native collector or transport.

Native WTS lifecycle, protected key handoff, disclosure provisioning, encrypted
storage and authenticated ingestion must be qualified before service integration.
No Windows input/desktop/process/browser API, screenshot or endpoint I/O here.
"""

import hashlib
import hmac
import json
import re
import uuid
from dataclasses import dataclass, field


class TelemetryRefused(ValueError):
    pass


@dataclass(frozen=True)
class Session:
    session_id: int
    user_sid: str
    generation: int
    connected: bool = True
    unlocked: bool = True
    rdp: bool = False

    def __post_init__(self):
        if (
            type(self.session_id) is not int
            or self.session_id < 0
            or type(self.generation) is not int
            or self.generation < 0
            or not isinstance(self.user_sid, str)
            or not re.fullmatch(r"S-1-5-21-(?:[0-9]+-){3}[0-9]+", self.user_sid)
            or any(
                type(v) is not bool for v in (self.connected, self.unlocked, self.rdp)
            )
        ):
            raise TelemetryRefused("TELEMETRY_SESSION_INVALID")


@dataclass(frozen=True)
class Policy:
    epoch: int
    disclosed: bool = False
    enabled: bool = False
    allow_rdp: bool = False
    retention_seconds: int = 3600
    applications: frozenset[str] = field(default_factory=frozenset)
    domains: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self):
        if (
            type(self.epoch) is not int
            or self.epoch < 1
            or type(self.retention_seconds) is not int
            or not 60 <= self.retention_seconds <= 86400
        ):
            raise TelemetryRefused("TELEMETRY_POLICY_INVALID")
        if any(
            type(v) is not bool for v in (self.enabled, self.disclosed, self.allow_rdp)
        ):
            raise TelemetryRefused("TELEMETRY_POLICY_INVALID")
        for collection, pattern in (
            (self.applications, r"[A-Za-z0-9_-]{1,100}\.exe"),
            (self.domains, r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?"),
        ):
            if (
                not isinstance(collection, frozenset)
                or len(collection) > 64
                or any(
                    not isinstance(v, str) or not re.fullmatch(pattern, v)
                    for v in collection
                )
            ):
                raise TelemetryRefused("TELEMETRY_POLICY_INVALID")


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode()


class HelperChannel:
    """Per-session ephemeral capability; native authenticated IPC is still required.

    The future service must supply the binding from trusted WTS metadata, never
    from this frame, and retire channels at lock/disconnect/logoff/policy changes.
    Do not reuse the device credential as the channel key.
    """

    def __init__(self, *, key, device_uid, session, policy):
        if (
            not isinstance(key, bytes)
            or len(key) != 32
            or not isinstance(device_uid, str)
            or not 3 <= len(device_uid) <= 120
        ):
            raise TelemetryRefused("TELEMETRY_BINDING_INVALID")
        self._key = key
        self.device_uid = device_uid
        self.binding = (session.session_id, session.user_sid, session.generation)
        self.policy = policy
        self.sequence = 0
        self.closed = False

    def invalidate(self):
        self.closed = True
        self._key = b""

    def accept(self, frame, mac, *, session, now):
        def refuse():
            raise TelemetryRefused("TELEMETRY_FRAME_REFUSED")

        if self.closed:
            refuse()
        p = self.policy
        if (
            not p.enabled
            or not p.disclosed
            or session.session_id <= 0
            or not session.connected
            or not session.unlocked
            or session.rdp
            and not p.allow_rdp
            or self.binding
            != (session.session_id, session.user_sid, session.generation)
        ):
            self.invalidate()
            refuse()
        if not isinstance(frame, dict) or set(frame) != {
            "device_uid",
            "session_id",
            "user_sid",
            "generation",
            "policy_epoch",
            "sequence",
            "captured_at",
            "kind",
            "seconds",
            "identity",
        }:
            refuse()
        if (
            any(
                not isinstance(frame[k], str) or len(frame[k]) > 253
                for k in ("device_uid", "user_sid", "kind", "identity")
            )
            or not isinstance(mac, str)
            or not re.fullmatch("[a-f0-9]{64}", mac)
        ):
            refuse()
        for name in (
            "session_id",
            "generation",
            "policy_epoch",
            "sequence",
            "captured_at",
            "seconds",
        ):
            if type(frame[name]) is not int or not 0 <= frame[name] <= 2**63 - 1:
                refuse()
        encoded = canonical(frame)
        if (
            len(encoded) > 2048
            or not isinstance(mac, str)
            or not hmac.compare_digest(
                hmac.new(self._key, encoded, hashlib.sha256).hexdigest(), mac
            )
        ):
            refuse()
        if (
            frame["device_uid"],
            frame["session_id"],
            frame["user_sid"],
            frame["generation"],
            frame["policy_epoch"],
        ) != (self.device_uid, *self.binding, p.epoch):
            refuse()
        for k in (
            "session_id",
            "generation",
            "policy_epoch",
            "sequence",
            "captured_at",
            "seconds",
        ):
            if type(frame[k]) is not int:
                refuse()
        if (
            frame["sequence"] != self.sequence + 1
            or not now - 60 <= frame["captured_at"] <= now
            or not 1 <= frame["seconds"] <= 60
        ):
            refuse()
        kind, identity = frame["kind"], frame["identity"]
        if kind == "activity":
            if identity not in ("ACTIVE", "IDLE"):
                refuse()
        elif kind == "application":
            if (
                identity not in p.applications
                or not isinstance(identity, str)
                or any(c in identity for c in "/\\:@?# ")
            ):
                refuse()
        elif kind == "domain":
            if (
                identity not in p.domains
                or not isinstance(identity, str)
                or identity != identity.lower()
                or any(c in identity for c in "/\\:@?# ")
            ):
                refuse()
        else:
            refuse()
        self.sequence = frame["sequence"]
        return {
            "event_id": str(uuid.uuid4()),
            "device_uid": self.device_uid,
            "session_id": session.session_id,
            "user_sid": session.user_sid,
            "policy_epoch": p.epoch,
            "captured_at": frame["captured_at"],
            "kind": kind,
            "seconds": frame["seconds"],
            "identity": identity,
        }


class SessionActivityTracker:
    """Synthetic trusted-session state adapter; no WTS/collector activation.

    LOCKED comes from a future trusted service session provider, never a user
    helper frame (HelperChannel still rejects frames while locked). Gaps above
    five minutes are omitted rather than invented as work/idle time.
    """

    def __init__(self, *, device_uid, session, policy):
        if (
            not isinstance(device_uid, str)
            or not 3 <= len(device_uid) <= 120
            or any(ord(c) < 32 for c in device_uid)
        ):
            raise TelemetryRefused("TELEMETRY_BINDING_INVALID")
        self.device_uid = device_uid
        self.binding = (session.session_id, session.user_sid, session.generation)
        self.policy = policy
        self.session_ref = str(uuid.uuid4())
        self.state = None
        self.since = None
        self.closed = False
        self.omitted_gap_seconds = 0

    def observe(self, state, *, at, session, policy):
        if (
            self.closed
            or policy != self.policy
            or not policy.enabled
            or not policy.disclosed
            or session.session_id <= 0
            or not session.connected
            or (session.rdp and not policy.allow_rdp)
            or self.binding
            != (session.session_id, session.user_sid, session.generation)
        ):
            self.closed = True
            raise TelemetryRefused("TELEMETRY_SESSION_CHANGED")
        if (
            type(at) is not int
            or not 0 <= at <= 2**53
            or state not in {"ACTIVE", "IDLE", "LOCKED"}
            or ((state == "LOCKED") == session.unlocked)
            or (self.since is not None and at < self.since)
        ):
            raise TelemetryRefused("TELEMETRY_STATE_INVALID")
        result = []
        if self.since is not None:
            gap = at - self.since
            if gap > 300:
                self.omitted_gap_seconds += gap
            else:
                start = self.since
                while start < at:
                    end = min(start + 60, at)
                    result.append(
                        {
                            "event_id": str(uuid.uuid4()),
                            "device_uid": self.device_uid,
                            "session_id": session.session_id,
                            "user_sid": session.user_sid,
                            "session_ref": self.session_ref,
                            "policy_epoch": policy.epoch,
                            "captured_at": end,
                            "kind": "activity",
                            "seconds": end - start,
                            "identity": self.state,
                        }
                    )
                    start = end
        self.state, self.since = state, at
        return result


def activity_submission(events, *, device_uid, session_ref, session, policy, now):
    """Map an existing outbox batch to the device API without SID/user contents."""
    from datetime import UTC, datetime

    try:
        uuid.UUID(session_ref)
    except (ValueError, TypeError, AttributeError):
        raise TelemetryRefused("TELEMETRY_SESSION_REF_INVALID") from None
    if not policy.enabled or not policy.disclosed:
        raise TelemetryRefused("TELEMETRY_DISABLED")
    if not isinstance(events, list) or not 1 <= len(events) <= 64:
        raise TelemetryRefused("TELEMETRY_BATCH_INVALID")
    validator = BoundedOutbox(device_uid=device_uid, policy=policy)
    rows = []
    for event in events:
        validator._check(event, now)
        if (
            event.get("session_ref") != session_ref
            or event["kind"] != "activity"
            or (event["session_id"], event["user_sid"])
            != (
                session.session_id,
                session.user_sid,
            )
        ):
            raise TelemetryRefused("TELEMETRY_BINDING_INVALID")
        rows.append(
            {
                "event_id": event["event_id"],
                "session_ref": session_ref,
                "policy_epoch": policy.epoch,
                "state": event["identity"],
                "occurred_at": datetime.fromtimestamp(
                    event["captured_at"] - event["seconds"], UTC
                ).isoformat(),
                "ended_at": datetime.fromtimestamp(
                    event["captured_at"], UTC
                ).isoformat(),
            }
        )
    return {"device_uid": device_uid, "events": rows}


class BoundedOutbox:
    """Caller-owned synthetic queue; no disk/network by default.

    seal/open callbacks must be independently qualified authenticated protection
    with the supplied binding AAD. This class does not provision DPAPI or keys.
    """

    def __init__(self, *, device_uid, policy, max_events=64, max_bytes=131072):
        if (
            type(max_events) is not int
            or not 1 <= max_events <= 1024
            or type(max_bytes) is not int
            or not 1024 <= max_bytes <= 1048576
        ):
            raise TelemetryRefused("TELEMETRY_QUEUE_LIMIT_INVALID")
        self.device_uid = device_uid
        self.policy = policy
        self.max_events = max_events
        self.max_bytes = max_bytes
        self.events = []
        self.expired = 0
        self.attempt = 0
        self._inflight = set()

    def _check(self, event, now):
        expected = {
            "event_id",
            "device_uid",
            "session_id",
            "user_sid",
            "policy_epoch",
            "captured_at",
            "kind",
            "seconds",
            "identity",
        }
        if (
            not isinstance(event, dict)
            or set(event) not in (expected, expected | {"session_ref"})
            or event["device_uid"] != self.device_uid
            or event["policy_epoch"] != self.policy.epoch
            or type(event["captured_at"]) is not int
            or not now - self.policy.retention_seconds <= event["captured_at"] <= now
        ):
            raise TelemetryRefused("TELEMETRY_QUEUE_EVENT_INVALID")
        uuid.UUID(event["event_id"])
        if "session_ref" in event:
            try:
                uuid.UUID(event["session_ref"])
            except (ValueError, TypeError, AttributeError):
                raise TelemetryRefused("TELEMETRY_QUEUE_EVENT_INVALID") from None
        if (
            type(event["session_id"]) is not int
            or event["session_id"] <= 0
            or type(event["seconds"]) is not int
            or not 1 <= event["seconds"] <= 60
            or not isinstance(event["user_sid"], str)
            or len(event["user_sid"]) > 184
        ):
            raise TelemetryRefused("TELEMETRY_QUEUE_EVENT_INVALID")
        if event["kind"] == "activity":
            valid = event["identity"] in ("ACTIVE", "IDLE", "LOCKED")
        elif event["kind"] == "application":
            valid = event["identity"] in self.policy.applications
        elif event["kind"] == "domain":
            valid = event["identity"] in self.policy.domains
        else:
            valid = False
        if not valid:
            raise TelemetryRefused("TELEMETRY_QUEUE_EVENT_INVALID")

    def prune(self, now):
        expired = [
            e
            for e in self.events
            if e["captured_at"] < now - self.policy.retention_seconds
        ]
        self.expired += len(expired)
        self.events = [e for e in self.events if e not in expired]
        self._inflight.difference_update(e["event_id"] for e in expired)

    def enqueue(self, event, *, now):
        if not self.policy.enabled or not self.policy.disclosed:
            raise TelemetryRefused("TELEMETRY_DISABLED")
        self._check(event, now)
        self.prune(now)
        if any(e["event_id"] == event["event_id"] for e in self.events):
            raise TelemetryRefused("TELEMETRY_DUPLICATE_EVENT")
        copied = json.loads(canonical(event))
        if (
            len(self.events) >= self.max_events
            or len(canonical([*self.events, copied])) > self.max_bytes
        ):
            raise TelemetryRefused("TELEMETRY_QUEUE_FULL")
        self.events.append(copied)

    def batch(self, *, now, limit=16):
        if type(limit) is not int or not 1 <= limit <= 64:
            raise TelemetryRefused("TELEMETRY_BATCH_INVALID")
        self.prune(now)
        result = json.loads(canonical(self.events[:limit]))
        self._inflight = {e["event_id"] for e in result}
        return result

    def acknowledge(self, ids):
        if (
            not isinstance(ids, list)
            or not ids
            or not all(isinstance(i, str) for i in ids)
            or len(set(ids)) != len(ids)
            or not set(ids) <= self._inflight
        ):
            raise TelemetryRefused("TELEMETRY_ACK_INVALID")
        self.events = [e for e in self.events if e["event_id"] not in ids]
        self._inflight.difference_update(ids)
        self.attempt = 0

    def retry_delay(self):
        self.attempt = min(self.attempt + 1, 7)
        return min(60, 2 ** (self.attempt - 1))

    def checkpoint(self, seal):
        aad = canonical(
            {
                "device_uid": self.device_uid,
                "policy_epoch": self.policy.epoch,
                "schema": 1,
            }
        )
        return seal(canonical(self.events), aad)

    def restore(self, ciphertext, open_sealed, *, now):
        if (
            self.events
            or not isinstance(ciphertext, bytes)
            or len(ciphertext) > self.max_bytes + 4096
        ):
            raise TelemetryRefused("TELEMETRY_RESTORE_INVALID")
        aad = canonical(
            {
                "device_uid": self.device_uid,
                "policy_epoch": self.policy.epoch,
                "schema": 1,
            }
        )
        try:
            raw = open_sealed(ciphertext, aad)
            if len(raw) > self.max_bytes:
                raise ValueError
            items = json.loads(raw)
            if not isinstance(items, list) or len(items) > self.max_events:
                raise ValueError
            staged = BoundedOutbox(
                device_uid=self.device_uid,
                policy=self.policy,
                max_events=self.max_events,
                max_bytes=self.max_bytes,
            )
            for item in items:
                staged.enqueue(item, now=now)
        except Exception:  # noqa: BLE001 -- protection callbacks must never leak raw secret diagnostics.
            raise TelemetryRefused("TELEMETRY_RESTORE_INVALID") from None
        self.events = staged.events
