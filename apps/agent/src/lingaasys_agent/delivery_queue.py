"""Encrypted atomic endpoint outbox and receipt-checked upload using existing transport.

No default path, native activation, credential copy, process or network on import.
The host supplies protected placement/protection; tests use owned synthetic files.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
import uuid
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from typing import Protocol

from .config import validate_server_url
from .credentials import CredentialStore, WindowsDpapiCredentialStore
from .instance import heartbeat_instance
from .telemetry_foundation import TelemetryRefused, canonical
from .transport import (
    AgentTransport,
    AuthenticationRejected,
    HttpResponse,
    TransportError,
)

MAX_FILE = 32 * 1024 * 1024
PATHS = {
    "activity": "/agent/monitoring/activity",
    "screenshot": "/agent/monitoring/screenshots",
}


def strict_json(raw: bytes):
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError()
            value[key] = item
        return value

    def invalid(value):
        raise ValueError()

    return json.loads(
        raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=invalid
    )


@dataclass(frozen=True)
class QueueBinding:
    device_uid: str
    device_id: str
    server_url: str
    policy_epoch: int
    allow_loopback_http: bool = False
    retention_seconds: int = 3600

    def __post_init__(self):
        try:
            uuid.UUID(self.device_id)
            validate_server_url(
                self.server_url, allow_loopback_http=self.allow_loopback_http
            )
            if (
                not self.server_url.endswith("/api/v1")
                or not isinstance(self.device_uid, str)
                or not 3 <= len(self.device_uid) <= 120
                or any(ord(c) < 32 for c in self.device_uid)
                or type(self.policy_epoch) is not int
                or not 1 <= self.policy_epoch <= 2**31 - 1
                or type(self.allow_loopback_http) is not bool
                or type(self.retention_seconds) is not int
                or not 60 <= self.retention_seconds <= 86400
            ):
                raise ValueError()
        except (TypeError, ValueError, AttributeError):
            raise TelemetryRefused("UPLOAD_BINDING_INVALID") from None


class QueueProtector(Protocol):
    def seal(self, plain: bytes, aad: bytes) -> bytes: ...
    def open(self, cipher: bytes, aad: bytes) -> bytes: ...


class WindowsDpapiQueueProtector:
    """Reuse machine-DPAPI primitives, never read/write the device credential file.

    Machine scope relies on the existing SYSTEM/Admin/LocalService-only ACL. It
    is not protection against administrators or rollback of a whole old image.
    """

    def __init__(self, store: WindowsDpapiCredentialStore):
        if not isinstance(store, WindowsDpapiCredentialStore):
            raise TelemetryRefused("UPLOAD_DPAPI_REQUIRED")
        self.store = store

    def seal(self, plain, aad):
        return self.store._protect(
            canonical(
                {
                    "aad": hashlib.sha256(aad).hexdigest(),
                    "data": base64.b64encode(plain).decode("ascii"),
                }
            ).decode("ascii")
        )

    def open(self, cipher, aad):
        value = strict_json(self.store._unprotect(cipher).encode("ascii"))
        if set(value) != {"aad", "data"} or not hmac.compare_digest(
            value["aad"], hashlib.sha256(aad).hexdigest()
        ):
            raise TelemetryRefused("UPLOAD_QUEUE_BINDING_INVALID")
        return base64.b64decode(value["data"], validate=True)


class AtomicQueueStorage:
    """Exclusive-owner protected folder; encrypted snapshots only, fsync + replace.

    Full power-loss/ACL/cross-account qualification is still native lab work.
    The verifier is a trusted host dependency, not wire-supplied authorization.
    """

    def __init__(self, directory: Path, *, verify=None):
        if verify is None:
            from .windows.security import verify_service_directory
            from .windows.setup_operations import verify_provisioning_directory

            def verify(path):
                verify_provisioning_directory(directory)
                if path != directory:
                    verify_service_directory(path)

        self.directory = directory
        self.path = directory / "uploads.sealed"
        self.verify = verify
        self.owner = None
        self.active = False
        self.transaction_lock = threading.RLock()
        self.upload_lock = threading.Lock()

    def __enter__(self):
        self.verify(self.directory)
        self._no_interrupted_stage()
        self.owner = heartbeat_instance(self.directory)
        self.owner.__enter__()
        self.active = True
        return self

    def _no_interrupted_stage(self):
        # Never accumulate another encrypted stage after a previous interrupted
        # write. Preserve it and the last snapshot for explicit reconciliation.
        for index, entry in enumerate(self.directory.iterdir()):
            if index >= 512 or entry.name.endswith(".sealed-stage"):
                raise TelemetryRefused("UPLOAD_QUEUE_RECOVERY_REQUIRED")

    def __exit__(self, *exc):
        if self.active and self.owner:
            self.owner.__exit__(*exc)
        self.owner = None
        self.active = False

    def _check(self):
        if not self.active:
            raise TelemetryRefused("UPLOAD_QUEUE_OWNER_REQUIRED")
        self.verify(self.directory)
        self._no_interrupted_stage()
        for p in (self.path, *self.directory.parents, self.directory):
            if p.is_symlink() or p.is_junction():
                raise TelemetryRefused("UPLOAD_QUEUE_PATH_INVALID")
        if self.path.exists():
            self.verify(self.path)

    def read(self):
        self._check()
        if not self.path.exists():
            return None
        with self.path.open("rb") as handle:
            raw = handle.read(MAX_FILE + 1)
        if not raw or len(raw) > MAX_FILE:
            raise TelemetryRefused("UPLOAD_QUEUE_TOO_LARGE")
        return raw

    def commit(self, cipher):
        self._check()
        if not isinstance(cipher, bytes) or not 1 <= len(cipher) <= MAX_FILE:
            raise TelemetryRefused("UPLOAD_QUEUE_TOO_LARGE")
        temp = self.directory / (uuid.uuid4().hex + ".sealed-stage")
        try:
            fd = os.open(
                temp,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                0o600,
            )
            with os.fdopen(fd, "wb") as handle:
                handle.write(cipher)
                handle.flush()
                os.fsync(handle.fileno())
            self.verify(temp)
            os.replace(temp, self.path)
            if self.read() != cipher:
                raise OSError()
        except Exception:  # noqa: BLE001 -- redact native filesystem/ACL diagnostics at this boundary.
            # An uncertain replacement must be reopened/reconciled, not retried
            # from stale in-memory state. At most one encrypted stage is left.
            raise TelemetryRefused("UPLOAD_QUEUE_PERSISTENCE_UNCERTAIN") from None


def _uuid(value):
    if not isinstance(value, str) or str(uuid.UUID(value)) != value:
        raise ValueError()


def _timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError()
    at = datetime.fromisoformat(value)
    if at.tzinfo is None:
        raise ValueError()
    return at.astimezone(UTC).timestamp()


def validate_submission(kind, body, binding, *, now, check_age=True):
    try:
        if (
            kind not in PATHS
            or not isinstance(body, dict)
            or body.get("device_uid") != binding.device_uid
        ):
            raise ValueError()
        if kind == "activity":
            if (
                set(body) != {"device_uid", "events"}
                or not isinstance(body["events"], list)
                or not 1 <= len(body["events"]) <= 64
            ):
                raise ValueError()
            rows = body["events"]
        else:
            if (
                set(body)
                != {
                    "device_uid",
                    "event_id",
                    "session_ref",
                    "policy_epoch",
                    "captured_at",
                    "image_type",
                    "image_base64",
                }
                or body["image_type"] != "image/png"
                or not isinstance(body["image_base64"], str)
                or len(body["image_base64"]) > 2_666_668
            ):
                raise ValueError()
            raw = base64.b64decode(body["image_base64"], validate=True)
            if not 45 <= len(raw) <= 2_000_000 or not raw.startswith(
                b"\x89PNG\r\n\x1a\n"
            ):
                raise ValueError()
            rows = [body]
        ids = []
        for event in rows:
            if kind == "activity" and set(event) != {
                "event_id",
                "session_ref",
                "policy_epoch",
                "occurred_at",
                "ended_at",
                "state",
            }:
                raise ValueError()
            _uuid(event["event_id"])
            _uuid(event["session_ref"])
            if (
                type(event["policy_epoch"]) is not int
                or event["policy_epoch"] != binding.policy_epoch
            ):
                raise ValueError()
            at = _timestamp(
                event["occurred_at"] if kind == "activity" else event["captured_at"]
            )
            if check_age and not now - binding.retention_seconds <= at <= now:
                raise ValueError()
            if kind == "activity":
                end = _timestamp(event["ended_at"])
                duration = end - at
                if (
                    event["state"] not in {"ACTIVE", "IDLE", "LOCKED"}
                    or not 1 <= duration <= 60
                    or duration != int(duration)
                    or (check_age and end > now)
                ):
                    raise ValueError()
            ids.append(event["event_id"])
        if len(set(ids)) != len(ids):
            raise ValueError()
        return ids
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise TelemetryRefused("UPLOAD_SUBMISSION_INVALID") from None


def _serialized(method):
    @wraps(method)
    def run(self, *args, **kwargs):
        with self.storage.transaction_lock:
            if self.poisoned:
                raise TelemetryRefused("UPLOAD_QUEUE_RECOVERY_REQUIRED")
            return method(self, *args, **kwargs)

    return run


class DurableUploadQueue:
    def __init__(
        self,
        *,
        binding: QueueBinding,
        storage: AtomicQueueStorage,
        protector: QueueProtector,
        now: int,
        max_items=64,
        max_bytes=8 * 1024 * 1024,
    ):
        if (
            type(max_items) is not int
            or not 1 <= max_items <= 256
            or type(max_bytes) is not int
            or not 1024 <= max_bytes <= 8 * 1024 * 1024
        ):
            raise TelemetryRefused("UPLOAD_QUEUE_LIMIT_INVALID")
        self.binding, self.storage, self.protector = binding, storage, protector
        self.max_items, self.max_bytes = max_items, max_bytes
        self.aad = canonical({"schema": 1, "binding": asdict(binding)})
        self._items = []
        self.poisoned = False
        try:
            raw = storage.read()
            self._disk_digest = (
                hashlib.sha256(raw).digest() if raw is not None else None
            )
            if raw is not None:
                plain = protector.open(raw, self.aad)
                if len(plain) > max_bytes + 262144:
                    raise ValueError()
                data = strict_json(plain)
                if (
                    set(data) != {"schema", "binding", "items"}
                    or data["schema"] != 1
                    or data["binding"] != asdict(binding)
                ):
                    raise ValueError()
                self._validate_items(data["items"], now)
                self._items = data["items"]
        except Exception:  # noqa: BLE001 -- injected DPAPI/protection failures must not reveal plaintext.
            raise TelemetryRefused("UPLOAD_QUEUE_RECOVERY_REQUIRED") from None

    @property
    def items(self):
        with self.storage.transaction_lock:
            return strict_json(canonical(self._items))

    def _validate_items(self, items, now):
        if (
            not isinstance(items, list)
            or len(items) > self.max_items
            or sum(len(canonical(i.get("body", {}))) for i in items) > self.max_bytes
        ):
            raise ValueError()
        ids = []
        for item in items:
            if (
                set(item)
                != {
                    "id",
                    "kind",
                    "body",
                    "attempt",
                    "not_before",
                    "held",
                    "auth_digest",
                }
                or type(item["attempt"]) is not int
                or not 0 <= item["attempt"] <= 16
                or type(item["not_before"]) is not int
                or not 0 <= item["not_before"] <= 2**53
                or item["held"] not in {"", "authorization", "review"}
                or not isinstance(item["auth_digest"], str)
                or (
                    item["auth_digest"]
                    and (
                        len(item["auth_digest"]) != 64
                        or any(c not in "0123456789abcdef" for c in item["auth_digest"])
                    )
                )
            ):
                raise ValueError()
            _uuid(item["id"])
            ids.extend(
                validate_submission(
                    item["kind"], item["body"], self.binding, now=now, check_age=False
                )
            )
        if len(set(ids)) != len(ids):
            raise ValueError()

    def _commit(self, items, now):
        if self.poisoned:
            raise TelemetryRefused("UPLOAD_QUEUE_RECOVERY_REQUIRED")
        self._validate_items(items, now)
        self.poisoned = True
        try:
            current = self.storage.read()
            current_digest = (
                hashlib.sha256(current).digest() if current is not None else None
            )
            if current_digest != self._disk_digest:
                raise TelemetryRefused("UPLOAD_QUEUE_STALE_WRITER")
            raw = canonical(
                {"schema": 1, "binding": asdict(self.binding), "items": items}
            )
            cipher = self.protector.seal(raw, self.aad)
            self.storage.commit(cipher)
            self._disk_digest = hashlib.sha256(cipher).digest()
            self._items = items
            self.poisoned = False
        except Exception:  # noqa: BLE001 -- uncertain persistence poisons the instance; redact provider errors.
            raise TelemetryRefused("UPLOAD_QUEUE_RECOVERY_REQUIRED") from None

    @_serialized
    def enqueue(self, kind, body, *, now):
        ids = set(validate_submission(kind, body, self.binding, now=now))
        for item in self.items:
            old = set(
                validate_submission(
                    item["kind"], item["body"], self.binding, now=now, check_age=False
                )
            )
            if old & ids:
                if item["kind"] == kind and canonical(item["body"]) == canonical(body):
                    return item["id"]
                raise TelemetryRefused("UPLOAD_EVENT_CONFLICT")
        if (
            len(self.items) >= self.max_items
            or sum(len(canonical(i["body"])) for i in self.items) + len(canonical(body))
            > self.max_bytes
        ):
            raise TelemetryRefused("UPLOAD_QUEUE_FULL")
        item = {
            "id": str(uuid.uuid4()),
            "kind": kind,
            "body": strict_json(canonical(body)),
            "attempt": 0,
            "not_before": 0,
            "held": "",
            "auth_digest": "",
        }
        self._commit([*self.items, item], now)
        return item["id"]

    @_serialized
    def defer(self, item_id, *, now, held="", auth_digest=""):
        items = strict_json(canonical(self.items))
        item = next(i for i in items if i["id"] == item_id)
        item["attempt"] = min(16, item["attempt"] + 1)
        item["not_before"] = now + min(60, 2 ** (item["attempt"] - 1))
        item["held"], item["auth_digest"] = held, auth_digest
        self._commit(items, now)

    @_serialized
    def acknowledge(self, item_id, response: HttpResponse, *, now):
        try:
            item = next(i for i in self.items if i["id"] == item_id)
            if response.status_code != 200 or set(response.data) != {"data"}:
                raise ValueError()
            data = response.data["data"]
            expected = {
                "accepted_event_ids",
                "device_uid",
                "device_id",
                "policy_epoch",
                "submission_sha256",
                "native_collection_qualified",
            }
            if item["kind"] == "screenshot":
                expected.add("screenshot_id")
            ids = validate_submission(
                item["kind"], item["body"], self.binding, now=now, check_age=False
            )
            if (
                not isinstance(data, dict)
                or set(data) != expected
                or data["accepted_event_ids"] != ids
                or data["device_id"] != self.binding.device_id
                or data["device_uid"] != self.binding.device_uid
                or type(data["policy_epoch"]) is not int
                or data["policy_epoch"] != self.binding.policy_epoch
                or data["submission_sha256"]
                != hashlib.sha256(canonical(item["body"])).hexdigest()
                or data["native_collection_qualified"] is not False
            ):
                raise ValueError()
            if item["kind"] == "screenshot":
                _uuid(data["screenshot_id"])
        except (ValueError, TypeError, KeyError, StopIteration):
            raise TelemetryRefused("UPLOAD_RECEIPT_INVALID") from None
        self._commit([i for i in self.items if i["id"] != item_id], now)


class TelemetryUploader:
    def __init__(
        self,
        *,
        queue: DurableUploadQueue,
        state_store,
        credential_store: CredentialStore,
        transport: AgentTransport,
    ):
        self.queue, self.state_store, self.credential_store, self.transport = (
            queue,
            state_store,
            credential_store,
            transport,
        )

    def run_once(self, *, now: int):
        lock = self.queue.storage.upload_lock
        if not lock.acquire(blocking=False):
            return "upload_busy"
        try:
            return self._run_once(now=now)
        finally:
            lock.release()

    def _run_once(self, *, now: int):
        q = self.queue
        if q.poisoned:
            raise TelemetryRefused("UPLOAD_QUEUE_RECOVERY_REQUIRED")
        try:
            state = self.state_store.load()
            b = q.binding
            if (
                state.device_uid,
                state.device_id,
                state.server_url,
                state.allow_loopback_http,
            ) != (
                b.device_uid,
                b.device_id,
                b.server_url,
                b.allow_loopback_http,
            ) or getattr(self.transport, "base_url", None) != b.server_url:
                raise ValueError()
        except (OSError, ValueError, RuntimeError, AttributeError):
            raise TelemetryRefused("UPLOAD_IDENTITY_CHANGED") from None
        for item in q.items:
            if item["held"] == "review" or now < item["not_before"]:
                continue
            # Expired evidence is retained for explicit policy/recovery handling.
            try:
                validate_submission(item["kind"], item["body"], b, now=now)
            except TelemetryRefused:
                q.defer(item["id"], now=now, held="review")
                return "review_required"
            try:
                credential = self.credential_store.load_device_credential()
                if not credential or not isinstance(credential, str):
                    raise ValueError()
            except (OSError, ValueError, RuntimeError):
                return "credential_unavailable"
            credential_digest = hashlib.sha256(credential.encode()).hexdigest()
            if (
                item["held"] == "authorization"
                and item["auth_digest"] == credential_digest
            ):
                continue
            try:
                response = self.transport.post_json(
                    PATHS[item["kind"]], item["body"], credential=credential
                )
                q.acknowledge(item["id"], response, now=now)
                return "accepted"
            except AuthenticationRejected:
                q.defer(
                    item["id"],
                    now=now,
                    held="authorization",
                    auth_digest=credential_digest,
                )
                return "authorization_required"
            except TransportError as exc:
                q.defer(item["id"], now=now, held="" if exc.retryable else "review")
                return "retry_pending" if exc.retryable else "review_required"
            except Exception:
                if q.poisoned:
                    raise
                q.defer(item["id"], now=now, held="review")
                return "review_required"
            finally:
                credential = None
        return "waiting" if q.items else "empty"
