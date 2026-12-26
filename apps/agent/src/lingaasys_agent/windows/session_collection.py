"""Current-user-session Windows observations. Never run input APIs in Session 0.

No import-time native calls and no service/CLI registration. A qualified host must
authorize native access and launch one authenticated helper per approved session.
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes as wt
from dataclasses import dataclass
from typing import Protocol

from ..telemetry_foundation import (
    Policy,
    Session,
    SessionActivityTracker,
    TelemetryRefused,
)


class NativeAuthorization(Protocol):
    def require(self, operation: str) -> None: ...


class UnqualifiedNative:
    def require(self, operation: str) -> None:
        raise TelemetryRefused("MONITORING_NATIVE_QUALIFICATION_REQUIRED")


@dataclass(frozen=True)
class SessionSample:
    session: Session
    at: int
    tick_ms: int
    last_input_tick: int | None

    def idle_ms(self) -> int:
        if (
            type(self.tick_ms) is not int
            or self.tick_ms < 0
            or type(self.last_input_tick) is not int
            or not 0 <= self.last_input_tick <= 0xFFFFFFFF
        ):
            raise TelemetryRefused("MONITORING_INPUT_UNAVAILABLE")
        # LASTINPUTINFO is DWORD even on x64; handle its 49.7-day wrap.
        return ((self.tick_ms & 0xFFFFFFFF) - self.last_input_tick) & 0xFFFFFFFF


class SessionApi(Protocol):
    def sample(self) -> SessionSample: ...


class WindowsActivityCollector:
    """One helper's exact SID/session/logon generation, without employee inference.

    ACTIVE/IDLE are threshold-based classifications of sampled input-idle data,
    not proof of productive work. LOCKED is a sampled WTS flag. Intervals use the
    last valid sample until the next poll; exact transition latency must be
    measured in native tests. Failed/disconnected samples do not extend them.
    """

    def __init__(
        self, *, device_uid: str, policy: Policy, api: SessionApi, idle_seconds=300
    ):
        if type(idle_seconds) is not int or not 30 <= idle_seconds <= 3600:
            raise TelemetryRefused("MONITORING_IDLE_THRESHOLD_INVALID")
        self.device_uid, self.policy, self.api = device_uid, policy, api
        self.idle_seconds = idle_seconds
        self.tracker: SessionActivityTracker | None = None
        self.last_sample: SessionSample | None = None
        self.last_state: str | None = None

    def retire(self):
        if self.tracker is not None:
            self.tracker.closed = True
        self.tracker = None
        self.last_sample = None
        self.last_state = None

    def poll(self):
        if not self.policy.enabled or not self.policy.disclosed:
            self.retire()
            raise TelemetryRefused("TELEMETRY_DISABLED")
        try:
            sample = self.api.sample()
            session = sample.session
            if type(sample.at) is not int or sample.at < 0 or session.session_id == 0:
                raise TelemetryRefused("MONITORING_SESSION_UNAVAILABLE")
            if not session.connected or (session.rdp and not self.policy.allow_rdp):
                self.retire()  # Disconnection/logoff is not invented idle time.
                return []
            if self.last_sample is not None and (
                sample.at < self.last_sample.at
                or sample.tick_ms < self.last_sample.tick_ms
            ):
                raise TelemetryRefused("MONITORING_CLOCK_CHANGED")
            binding = (session.session_id, session.user_sid, session.generation)
            if self.tracker is not None and self.tracker.binding != binding:
                self.retire()  # Switch/logon reuse gets a new opaque session ref.
            if self.tracker is None:
                self.tracker = SessionActivityTracker(
                    device_uid=self.device_uid, session=session, policy=self.policy
                )
            state = (
                "LOCKED"
                if not session.unlocked
                else "IDLE"
                if sample.idle_ms() >= self.idle_seconds * 1000
                else "ACTIVE"
            )
            events = self.tracker.observe(
                state, at=sample.at, session=session, policy=self.policy
            )
            self.last_sample, self.last_state = sample, state
            return events
        except Exception:  # noqa: BLE001 -- retire the session and redact native/provider diagnostics.
            self.retire()  # Missing/failed observations cannot extend a prior interval.
            raise TelemetryRefused("MONITORING_OBSERVATION_UNAVAILABLE") from None


class _InfoLevel1(ctypes.Structure):
    _fields_ = [
        ("session_id", wt.ULONG),
        ("state", ctypes.c_int),
        ("flags", wt.LONG),
        ("station", wt.WCHAR * 33),
        ("user", wt.WCHAR * 21),
        ("domain", wt.WCHAR * 18),
        ("logon", ctypes.c_longlong),
        ("connect", ctypes.c_longlong),
        ("disconnect", ctypes.c_longlong),
        ("last_input", ctypes.c_longlong),
        ("current", ctypes.c_longlong),
        ("counters", wt.DWORD * 6),
    ]


class _InfoData(ctypes.Union):
    _fields_ = [("level1", _InfoLevel1)]


class _InfoEx(ctypes.Structure):
    _fields_ = [("level", wt.DWORD), ("data", _InfoData)]


class _LastInput(ctypes.Structure):
    _fields_ = [("size", wt.UINT), ("tick", wt.DWORD)]


class Win32SessionApi:
    """WTSINFOEX + current process token + session-local GetLastInputInfo.

    Targets Windows 10/11; Win7's reversed lock flags are deliberately unsupported.
    It never uses WTSQueryUserToken, impersonates users, reads input contents, or
    treats the console session as all users. A helper can read only its own input.
    """

    def __init__(self, *, authorization: NativeAuthorization | None = None):
        self.authorization = authorization or UnqualifiedNative()

    def sample(self):
        import sys
        import time

        self.authorization.require("session_observation")
        if os.name != "nt" or sys.getwindowsversion().major < 10:
            raise TelemetryRefused("MONITORING_WINDOWS_VERSION_UNSUPPORTED")
        import win32api
        import win32con
        import win32security

        kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x800)
        user = ctypes.WinDLL("user32", use_last_error=True, winmode=0x800)
        wts = ctypes.WinDLL("wtsapi32", use_last_error=True, winmode=0x800)
        kernel.ProcessIdToSessionId.argtypes = [wt.DWORD, ctypes.POINTER(wt.DWORD)]
        kernel.ProcessIdToSessionId.restype = wt.BOOL
        kernel.GetTickCount64.restype = ctypes.c_ulonglong
        user.GetLastInputInfo.argtypes = [ctypes.POINTER(_LastInput)]
        user.GetLastInputInfo.restype = wt.BOOL
        wts.WTSQuerySessionInformationW.argtypes = [
            wt.HANDLE,
            wt.DWORD,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wt.DWORD),
        ]
        wts.WTSQuerySessionInformationW.restype = wt.BOOL
        wts.WTSFreeMemory.argtypes = [ctypes.c_void_p]
        session_id = wt.DWORD()
        if (
            not kernel.ProcessIdToSessionId(os.getpid(), ctypes.byref(session_id))
            or not session_id.value
        ):
            raise TelemetryRefused("MONITORING_SESSION_ZERO_REFUSED")

        def query(level, structure):
            pointer, size = ctypes.c_void_p(), wt.DWORD()
            if not wts.WTSQuerySessionInformationW(
                None, session_id.value, level, ctypes.byref(pointer), ctypes.byref(size)
            ):
                raise TelemetryRefused("MONITORING_WTS_UNAVAILABLE")
            try:
                if size.value != ctypes.sizeof(structure) or not pointer.value:
                    raise TelemetryRefused("MONITORING_WTS_SHAPE_INVALID")
                return structure.from_buffer_copy(ctypes.string_at(pointer, size.value))
            finally:
                wts.WTSFreeMemory(pointer)

        info = query(25, _InfoEx)  # WTSSessionInfoEx
        protocol = query(16, wt.WORD).value  # WTSClientProtocolType: console=0, RDP=2.
        value = info.data.level1
        if (
            info.level != 1
            or value.session_id != session_id.value
            or value.flags not in (0, 1)
            or value.logon <= 0
            or protocol not in (0, 2)
        ):
            raise TelemetryRefused("MONITORING_WTS_STATE_UNKNOWN")
        token = win32security.OpenProcessToken(
            win32api.GetCurrentProcess(), win32con.TOKEN_QUERY
        )
        try:
            sid = win32security.ConvertSidToStringSid(
                win32security.GetTokenInformation(token, win32security.TokenUser)[0]
            )
            token_session = win32security.GetTokenInformation(
                token, win32security.TokenSessionId
            )
        finally:
            token.Close()
        if token_session != session_id.value:
            raise TelemetryRefused("MONITORING_TOKEN_SESSION_MISMATCH")
        session = Session(
            session_id.value,
            sid,
            value.logon,
            connected=value.state == 0,
            unlocked=value.flags == 1,
            rdp=protocol == 2,
        )
        last = _LastInput(ctypes.sizeof(_LastInput), 0)
        if (
            session.connected
            and session.unlocked
            and not user.GetLastInputInfo(ctypes.byref(last))
        ):
            raise TelemetryRefused("MONITORING_INPUT_UNAVAILABLE")
        return SessionSample(
            session,
            int(time.time()),
            kernel.GetTickCount64(),
            last.tick if session.unlocked else None,
        )
