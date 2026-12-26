"""Device submission adapter for the existing monitoring store, not a collector.

Native disclosure, schema and HTTPS qualification remain incomplete. Activation
is restricted to isolated test fixtures, independently of the runtime flag.
"""

import hashlib
import json
import threading
import time
import uuid
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import AwareDatetime, Field, SecretStr, ValidationError, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.domains.devices import service as devices
from app.domains.monitoring import foundation as store
from app.domains.monitoring.foundation_schemas import Strict
from app.domains.monitoring.models import DeviceTelemetryReceipt, Observation, PrivateScreenshot
from app.models.entities import SystemSetting

router = APIRouter(tags=["device monitoring submission"])
POLICY_KEY = "device_monitoring_policy"
_requests: OrderedDict[uuid.UUID, deque] = OrderedDict()
_request_lock = threading.Lock()


class ActivityEvent(Strict):
    event_id: uuid.UUID
    session_ref: uuid.UUID  # Opaque generation reference; never a Windows SID.
    policy_epoch: int = Field(strict=True, ge=1, le=2**31 - 1)
    occurred_at: AwareDatetime
    ended_at: AwareDatetime
    state: Literal["ACTIVE", "IDLE", "LOCKED"]

    @model_validator(mode="after")
    def interval(self):
        self.occurred_at = self.occurred_at.astimezone(UTC)
        self.ended_at = self.ended_at.astimezone(UTC)
        seconds = (self.ended_at - self.occurred_at).total_seconds()
        if not 1 <= seconds <= 60 or seconds != int(seconds):
            raise ValueError("Use an ordered whole-second interval of 1–60 seconds")
        return self


class ActivityBatch(Strict):
    device_uid: str = Field(min_length=3, max_length=120)
    events: list[ActivityEvent] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def unique_events(self):
        if len({e.event_id for e in self.events}) != len(self.events):
            raise ValueError("Each event ID must occur once per batch")
        return self


class DevicePolicy(Strict):
    enabled: bool = Field(strict=True)
    epoch: int = Field(strict=True, ge=1, le=2**31 - 1)
    disclosure_revision: str = Field(min_length=5, max_length=80)
    approved_device_ids: list[uuid.UUID] = Field(min_length=1, max_length=128)
    screenshots: bool = Field(default=False, strict=True)
    screenshot_quota_bytes: int = Field(
        default=64 * 1024 * 1024, strict=True, ge=1024, le=64 * 1024 * 1024
    )


class ScreenshotSubmission(Strict):
    device_uid: str = Field(min_length=3, max_length=120)
    event_id: uuid.UUID
    session_ref: uuid.UUID
    policy_epoch: int = Field(strict=True, ge=1, le=2**31 - 1)
    captured_at: AwareDatetime
    image_type: Literal["image/png", "image/jpeg"]
    image_base64: SecretStr = Field(max_length=2_796_204)


@dataclass(frozen=True)
class BoundObservation:
    device_id: uuid.UUID
    event_id: uuid.UUID
    occurred_at: datetime
    ended_at: datetime
    state: str
    kind: str = "activity"
    identity: None = None
    serial_number: None = None


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


async def submission_checksum(request: Request):
    # Exact canonical request binding, not a client-provided digest or authority.
    return digest(await request.json())


def acknowledgement(device, policy, checksum, accepted, **extra):
    return {
        "data": {
            "accepted_event_ids": accepted,
            "device_id": str(device.id),
            "device_uid": device.device_uid,
            "policy_epoch": policy["epoch"],
            "submission_sha256": checksum,
            "native_collection_qualified": False,
            **extra,
        }
    }


def request_budget(device_id):
    """Bounded per-process abuse budget; PG deployment/distributed limits unqualified."""
    now = time.monotonic()
    with _request_lock:
        while _requests and next(iter(_requests.values()))[-1] <= now - 60:
            _requests.popitem(last=False)
        if device_id not in _requests and len(_requests) >= 4096:
            store.fail("submission_rate_limited", "Submission temporarily unavailable", 429)
        queue = _requests.setdefault(device_id, deque())
        while queue and queue[0] <= now - 60:
            queue.popleft()
        if len(queue) >= 60:
            store.fail("submission_rate_limited", "Submission rate exceeded; retry later", 429)
        queue.append(now)
        _requests.move_to_end(device_id)


def require_device(request: Request, db: Session = Depends(get_db)):
    cfg = get_settings()
    if not cfg.monitoring_device_ingestion_enabled or not cfg.monitoring_foundation_enabled:
        store.fail("capability_unavailable", "Device monitoring submission is disabled", 503)
    if cfg.environment != "test" or db.get_bind().dialect.name != "sqlite":
        store.fail(
            "qualification_required", "Device monitoring requires native/schema qualification", 503
        )
    store.single_organization_context(request)
    if request.query_params:
        store.fail("query_not_supported", "Device submissions do not accept query parameters", 422)
    device = devices.authenticate_agent_credential(
        db,
        devices.credential_from_authorization(request.headers.get("authorization", "")),
    )
    request_budget(device.id)
    policy = db.scalar(
        select(SystemSetting).where(SystemSetting.key == POLICY_KEY).with_for_update()
    )
    try:
        value = DevicePolicy.model_validate(policy.value_json if policy else {}).model_dump(
            mode="json"
        )
    except ValidationError:
        store.fail("device_policy_denied", "No approved device monitoring policy", 403)
    if value["enabled"] is not True or str(device.id) not in value["approved_device_ids"]:
        store.fail("device_policy_denied", "No approved device monitoring policy", 403)
    return device, value


def bound(device, policy, uid, epoch, occurred_at, *, screenshots=False):
    if device.device_uid != uid:
        store.fail("device_binding_invalid", "Device identity does not match authentication", 403)
    if epoch != policy["epoch"] or (screenshots and policy.get("screenshots") is not True):
        store.fail(
            "device_policy_denied", "Device policy changed or does not permit this operation", 403
        )
    now = datetime.now(UTC)
    if occurred_at < now - timedelta(hours=24) or occurred_at > now:
        store.fail("event_time_invalid", "Submit a recent, non-future event", 422)


def existing_receipt(db, device, event, kind, checksum):
    receipt = db.scalar(
        select(DeviceTelemetryReceipt).where(
            DeviceTelemetryReceipt.device_id == device.id,
            DeviceTelemetryReceipt.event_id == event.event_id,
            DeviceTelemetryReceipt.kind == kind,
        )
    )
    if receipt:
        if receipt.payload_digest != checksum:
            store.fail("event_conflict", "Event already has different content", 409)
        if store.utc_aware(receipt.expires_at) <= datetime.now(UTC):
            store.fail("event_expired", "Event is no longer retained", 410)
        target = db.get(
            Observation if kind == "activity" else PrivateScreenshot,
            receipt.observation_id if kind == "activity" else receipt.screenshot_id,
        )
        if (
            not target
            or store.utc_aware(target.expires_at) <= datetime.now(UTC)
            or (kind == "screenshot" and (target.deleted_at or target.content_ciphertext is None))
        ):
            store.fail("event_expired", "Event is no longer retained", 410)
        return target
    model = Observation if kind == "activity" else PrivateScreenshot
    if db.scalar(
        select(model.id).where(model.device_id == device.id, model.event_id == event.event_id)
    ):
        store.fail("event_conflict", "Event identity is already in use", 409)
    count = db.scalar(
        select(func.count())
        .select_from(DeviceTelemetryReceipt)
        .where(
            DeviceTelemetryReceipt.device_id == device.id,
            DeviceTelemetryReceipt.received_at >= datetime.now(UTC) - timedelta(days=1),
        )
    )
    if count >= 2000:
        store.fail("submission_quota", "Daily device submission limit reached", 429)
    return None


def receipt(db, device, event, kind, checksum, row):
    db.add(
        DeviceTelemetryReceipt(
            device_id=device.id,
            event_id=event.event_id,
            kind=kind,
            session_ref=event.session_ref,
            policy_epoch=event.policy_epoch,
            payload_digest=checksum,
            expires_at=row.expires_at,
            observation_id=row.id if kind == "activity" else None,
            screenshot_id=row.id if kind == "screenshot" else None,
        )
    )
    record_audit(
        db,
        action="monitoring.device_submitted",
        actor=None,
        target_type="monitoring",
        target_id=str(row.id),
        department_id=row.department_id,
        metadata={"kind": kind, "device_id": str(device.id)},
    )
    db.flush()


@router.post("/agent/monitoring/activity")
def activity(
    payload: ActivityBatch,
    db: Session = Depends(get_db),
    context=Depends(require_device),
    request_checksum=Depends(submission_checksum),
):
    device, policy = context
    accepted = []
    for event in payload.events:
        bound(device, policy, payload.device_uid, event.policy_epoch, event.occurred_at)
        if event.ended_at > datetime.now(UTC):
            store.fail("event_time_invalid", "Intervals cannot end in the future", 422)
        checksum = digest(event.model_dump(mode="json"))
        old = existing_receipt(db, device, event, "activity", checksum)
        if not old:
            overlap = db.scalar(
                select(Observation.id)
                .outerjoin(
                    DeviceTelemetryReceipt, DeviceTelemetryReceipt.observation_id == Observation.id
                )
                .where(
                    Observation.device_id == device.id,
                    Observation.source == "device_agent",
                    Observation.occurred_at < event.ended_at,
                    Observation.ended_at > event.occurred_at,
                    or_(
                        DeviceTelemetryReceipt.session_ref == event.session_ref,
                        DeviceTelemetryReceipt.id.is_(None),
                    ),
                )
                .limit(1)
            )
            if overlap:
                store.fail(
                    "interval_overlap", "Split or reconcile overlapping device intervals", 409
                )
            row, _ = store.import_observation(
                db,
                BoundObservation(
                    device.id,
                    event.event_id,
                    event.occurred_at,
                    event.ended_at,
                    event.state,
                ),
                source="device_agent",
            )
            receipt(db, device, event, "activity", checksum, row)
        accepted.append(str(event.event_id))
    store.commit(db)
    return acknowledgement(device, policy, request_checksum, accepted)


@router.post("/agent/monitoring/screenshots")
def screenshot(
    payload: ScreenshotSubmission,
    db: Session = Depends(get_db),
    context=Depends(require_device),
    request_checksum=Depends(submission_checksum),
):
    from app.domains.monitoring.foundation_schemas import ScreenshotWrite

    device, policy = context
    captured_at = payload.captured_at.astimezone(UTC)
    bound(device, policy, payload.device_uid, payload.policy_epoch, captured_at, screenshots=True)
    raw_digest = hashlib.sha256(payload.image_base64.get_secret_value().encode()).hexdigest()
    checksum = digest(
        {
            **payload.model_dump(mode="json", exclude={"image_base64"}),
            "captured_at": captured_at.isoformat(),
            "image_sha256": raw_digest,
        }
    )
    row = existing_receipt(db, device, payload, "screenshot", checksum)
    if not row:
        item = ScreenshotWrite(
            event_id=payload.event_id,
            device_id=device.id,
            captured_at=captured_at,
            image_base64=payload.image_base64,
            authorization_reason="Server-provisioned device policy",
        )
        row, _ = store.store_screenshot(
            db,
            item,
            expected_type=payload.image_type,
            quota_bytes=policy["screenshot_quota_bytes"],
            device_submission=True,
        )
        receipt(db, device, payload, "screenshot", checksum, row)
    store.commit(db)
    return acknowledgement(
        device, policy, request_checksum, [str(payload.event_id)], screenshot_id=str(row.id)
    )
