"""Disclosed foreground-window capture policy and bounded lossless PNG encoding."""

from __future__ import annotations

import hashlib
import re
import struct
import uuid
import zlib
from dataclasses import dataclass
from typing import Protocol

from .telemetry_foundation import Policy, Session, TelemetryRefused
from .windows.session_collection import SessionSample

SENSITIVE_APPS = frozenset(
    {
        "logonui.exe",
        "credentialuibroker.exe",
        "consent.exe",
        "winlogon.exe",
        "lockapp.exe",
        "keepass.exe",
        "keepassxc.exe",
        "1password.exe",
        "bitwarden.exe",
        "msedge.exe",
        "chrome.exe",
        "firefox.exe",  # No browser/authentication pages.
    }
)


@dataclass(frozen=True)
class CapturePolicy:
    activity: Policy
    approved_sids: frozenset[str]
    notice_revision: str
    allowed_applications: frozenset[str]
    enabled: bool = False
    interval_seconds: int = 300
    compression: int = 6
    excluded_applications: frozenset[str] = frozenset()
    max_idle_seconds: int = 300

    def __post_init__(self):
        if (
            type(self.enabled) is not bool
            or type(self.interval_seconds) is not int
            or not 60 <= self.interval_seconds <= 3600
            or type(self.compression) is not int
            or not 1 <= self.compression <= 9
            or type(self.max_idle_seconds) is not int
            or not 30 <= self.max_idle_seconds <= 3600
            or not isinstance(self.notice_revision, str)
            or not 5 <= len(self.notice_revision) <= 80
            or not isinstance(self.approved_sids, frozenset)
            or not 1 <= len(self.approved_sids) <= 32
            or any(
                not isinstance(s, str)
                or not re.fullmatch(r"S-1-5-21-(?:[0-9]+-){3}[0-9]+", s)
                for s in self.approved_sids
            )
        ):
            raise TelemetryRefused("CAPTURE_POLICY_INVALID")
        for apps in (self.allowed_applications, self.excluded_applications):
            if (
                not isinstance(apps, frozenset)
                or len(apps) > 64
                or any(
                    not isinstance(a, str)
                    or not re.fullmatch(r"[a-z0-9_-]{1,100}\.exe", a)
                    for a in apps
                )
            ):
                raise TelemetryRefused("CAPTURE_POLICY_INVALID")


@dataclass(frozen=True)
class WindowTarget:
    hwnd: int
    pid: int
    session_id: int
    user_sid: str
    application: str
    bounds: tuple[int, int, int, int]
    process_started: int


@dataclass(frozen=True)
class CaptureContext:
    sample: SessionSample
    target: WindowTarget
    desktop: str
    window_station: str
    occluded: bool


@dataclass(frozen=True)
class PixelFrame:
    width: int
    height: int
    bgra: bytes


@dataclass(frozen=True)
class CapturedImage:
    event_id: str
    captured_at: int
    png: bytes
    width: int
    height: int
    session: Session


class CaptureApi(Protocol):
    def context(self) -> CaptureContext: ...
    def capture(self, target: WindowTarget) -> PixelFrame: ...


class NoticeProvider(Protocol):
    def require(self, session: Session, policy: CapturePolicy, at: int) -> None: ...


class SessionNotice:
    """An in-memory notice lease, not a wire capability or service authorization.

    show_notice is a trusted host-owned visible UI operation, never a caller flag.
    A real protected helper/bootstrap and native UI still require qualification.
    """

    def __init__(self, show_notice):
        self.show_notice = show_notice
        self.lease = None

    def present(self, context: CaptureContext, policy: CapturePolicy):
        s = context.sample.session
        if (
            not s.connected
            or not s.unlocked
            or context.desktop != "Default"
            or context.window_station != "WinSta0"
        ):
            raise TelemetryRefused("CAPTURE_NOTICE_UNAVAILABLE")
        if self.show_notice(policy) is not True:
            self.lease = None
            raise TelemetryRefused("CAPTURE_NOTICE_DECLINED")
        self.lease = (s, policy, context.sample.at, context.sample.at + 8 * 3600)

    def require(self, session, policy, at):
        if (
            not self.lease
            or self.lease[:2] != (session, policy)
            or not self.lease[2] <= at < self.lease[3]
        ):
            raise TelemetryRefused("CAPTURE_NOTICE_REQUIRED")


def encode_png(frame: PixelFrame, compression=6) -> bytes:
    w, h = frame.width, frame.height
    if (
        type(w) is not int
        or type(h) is not int
        or not 1 <= w <= 4096
        or not 1 <= h <= 4096
        or w * h > 4_194_304
        or not isinstance(frame.bgra, bytes)
        or len(frame.bgra) != w * h * 4
        or type(compression) is not int
        or not 1 <= compression <= 9
    ):
        raise TelemetryRefused("CAPTURE_IMAGE_BOUNDS_INVALID")
    # Top-down BGRA -> RGB scanlines; no metadata, paths, titles or alpha channel.
    compressor = zlib.compressobj(compression)
    packed = bytearray()
    for y in range(h):
        raw = frame.bgra[y * w * 4 : (y + 1) * w * 4]
        scan = bytearray(1 + w * 3)
        scan[1::3], scan[2::3], scan[3::3] = raw[2::4], raw[1::4], raw[0::4]
        packed.extend(compressor.compress(scan))
        if len(packed) > 2_000_000:
            raise TelemetryRefused("CAPTURE_IMAGE_TOO_LARGE")
    packed.extend(compressor.flush())

    def chunk(kind, value):
        return (
            struct.pack(">I", len(value))
            + kind
            + value
            + struct.pack(">I", zlib.crc32(kind + value))
        )

    result = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", packed)
        + chunk(b"IEND", b"")
    )
    if len(result) > 2_000_000:
        raise TelemetryRefused("CAPTURE_IMAGE_TOO_LARGE")
    return result


class ScreenshotCollector:
    """Capture bytes stay in memory until handed to the encrypted service queue."""

    def __init__(
        self, *, policy: CapturePolicy, api: CaptureApi, notice: NoticeProvider
    ):
        self.policy, self.api, self.notice = policy, api, notice
        self.last_attempt: int | None = None
        self.last_digest: bytes | None = None

    def _require(self, ctx):
        p, s, target = self.policy, ctx.sample.session, ctx.target
        if not p.enabled or not p.activity.enabled or not p.activity.disclosed:
            raise TelemetryRefused("CAPTURE_DISABLED")
        if (
            s.session_id <= 0
            or not s.connected
            or not s.unlocked
            or (s.rdp and not p.activity.allow_rdp)
            or s.user_sid not in p.approved_sids
            or ctx.desktop != "Default"
            or ctx.window_station != "WinSta0"
            or ctx.occluded is not False
            or (target.session_id, target.user_sid) != (s.session_id, s.user_sid)
            or target.application not in p.allowed_applications
            or target.application in (SENSITIVE_APPS | p.excluded_applications)
            or ctx.sample.idle_ms() >= p.max_idle_seconds * 1000
        ):
            raise TelemetryRefused("CAPTURE_SESSION_OR_APPLICATION_DENIED")
        self.notice.require(s, p, ctx.sample.at)

    def poll(self):
        if (
            not self.policy.enabled
            or not self.policy.activity.enabled
            or not self.policy.activity.disclosed
        ):
            raise TelemetryRefused("CAPTURE_DISABLED")
        try:
            before = self.api.context()
            self._require(before)
            tick = before.sample.tick_ms
            if self.last_attempt is not None:
                if tick < self.last_attempt:
                    raise TelemetryRefused("CAPTURE_CLOCK_CHANGED")
                if tick - self.last_attempt < self.policy.interval_seconds * 1000:
                    return None
            self.last_attempt = tick  # Failed captures do not spin/retry continuously.
            frame = self.api.capture(before.target)
            after = self.api.context()
            self._require(after)
            if (
                before.target != after.target
                or before.sample.session != after.sample.session
                or not before.sample.at <= after.sample.at <= before.sample.at + 5
            ):
                raise TelemetryRefused("CAPTURE_CONTEXT_CHANGED")
            png = encode_png(frame, self.policy.compression)
            digest = hashlib.sha256(png).digest()
            if digest == self.last_digest:
                return None
            self.last_digest = digest
            return CapturedImage(
                str(uuid.uuid4()),
                before.sample.at,
                png,
                frame.width,
                frame.height,
                before.sample.session,
            )
        except Exception:  # noqa: BLE001 -- native providers may include sensitive paths in errors.
            raise TelemetryRefused("CAPTURE_UNAVAILABLE") from None
