"""Injected Windows boundaries only; never observes this workstation's sessions/pixels."""

from dataclasses import replace
from io import BytesIO

import pytest
from lingaasys_agent.screenshot_capture import (
    CaptureContext,
    CapturePolicy,
    PixelFrame,
    ScreenshotCollector,
    SessionNotice,
    WindowTarget,
    encode_png,
)
from lingaasys_agent.telemetry_foundation import Policy, Session, TelemetryRefused
from lingaasys_agent.windows.desktop_capture import (
    Win32WindowCapture,
    WindowsNoticeDialog,
)
from lingaasys_agent.windows.session_collection import (
    SessionSample,
    Win32SessionApi,
    WindowsActivityCollector,
)
from PIL import Image

SESSION = Session(1, "S-1-5-21-1-2-3-1001", 10)
POLICY = Policy(1, disclosed=True, enabled=True)


def sample(at=1000, *, idle=0, session=SESSION):
    return SessionSample(session, at, at * 1000, (at * 1000 - idle) & 0xFFFFFFFF)


@pytest.mark.parametrize("change", ["sid", "generation", "time", "policy"])
def test_helper_drops_cross_session_or_policy_capture_without_losing_activity(change):
    import uuid
    from types import SimpleNamespace

    from lingaasys_agent.monitoring_runtime import UserSessionMonitoring

    activity = WindowsActivityCollector(
        device_uid="synthetic-native",
        policy=POLICY,
        api=Sessions(sample(940), sample(1000)),
    )
    assert activity.poll() == []
    cp = CapturePolicy(
        POLICY,
        frozenset({SESSION.user_sid}),
        "synthetic-notice-v1",
        frozenset({"synthetic.exe"}),
        enabled=True,
    )
    image = SimpleNamespace(
        event_id=str(uuid.uuid4()),
        captured_at=1000,
        png=encode_png(PixelFrame(1, 1, bytes([0, 0, 128, 255]))),
        session=SESSION,
    )
    if change == "sid":
        image.session = replace(SESSION, user_sid="S-1-5-21-1-2-3-1002")
    elif change == "generation":
        image.session = replace(SESSION, generation=11)
    elif change == "time":
        image.captured_at = 1006
    else:
        cp = replace(cp, activity=replace(POLICY, epoch=2))
    calls = []

    def capture():
        calls.append(True)
        return image

    helper = UserSessionMonitoring(
        activity=activity, screenshots=SimpleNamespace(policy=cp, poll=capture)
    )
    result = helper.poll()
    assert len(result) == 1 and result[0][0] == "activity"
    if change == "policy":
        assert calls == []


class Sessions:
    def __init__(self, *rows):
        self.rows, self.calls = list(rows), 0

    def sample(self):
        self.calls += 1
        return self.rows.pop(0)


def test_native_activity_transitions_and_unlock_are_exact_intervals():
    api = Sessions(
        sample(),
        sample(1060, idle=600000),
        sample(1120, session=replace(SESSION, unlocked=False)),
        sample(1180),
    )
    collector = WindowsActivityCollector(
        device_uid="synthetic-native", policy=POLICY, api=api
    )
    assert collector.poll() == []
    states = [collector.poll()[0]["identity"] for _ in range(3)]
    assert states == ["ACTIVE", "IDLE", "LOCKED"]
    assert collector.last_state == "ACTIVE" and collector.tracker.binding == (
        1,
        SESSION.user_sid,
        10,
    )


@pytest.mark.parametrize(
    "session", [replace(SESSION, connected=False), replace(SESSION, rdp=True)]
)
def test_disconnected_and_unapproved_rdp_do_not_invent_activity(session):
    collector = WindowsActivityCollector(
        device_uid="synthetic-native",
        policy=POLICY,
        api=Sessions(sample(), sample(1060, session=session)),
    )
    collector.poll()
    assert collector.poll() == [] and collector.tracker is None


def test_generation_switch_and_parallel_sessions_keep_separate_refs():
    one = WindowsActivityCollector(
        device_uid="synthetic-native",
        policy=POLICY,
        api=Sessions(sample(), sample(1060, session=replace(SESSION, generation=11))),
    )
    one.poll()
    original = one.tracker.session_ref
    assert one.poll() == [] and one.tracker.session_ref != original
    other_session = replace(
        SESSION, session_id=2, user_sid="S-1-5-21-1-2-3-1002", rdp=True
    )
    other = WindowsActivityCollector(
        device_uid="synthetic-native",
        policy=replace(POLICY, allow_rdp=True),
        api=Sessions(
            sample(session=other_session), sample(1060, session=other_session)
        ),
    )
    assert other.poll() == []
    event = other.poll()[0]
    assert (
        event["user_sid"] == other_session.user_sid
        and event["session_ref"] != one.tracker.session_ref
    )


def test_clock_failure_or_session_zero_retires_observations():
    api = Sessions(sample(), sample(999))
    collector = WindowsActivityCollector(
        device_uid="synthetic-native", policy=POLICY, api=api
    )
    collector.poll()
    with pytest.raises(TelemetryRefused):
        collector.poll()
    assert collector.tracker is None
    collector.api = Sessions(sample(session=replace(SESSION, session_id=0)))
    with pytest.raises(TelemetryRefused):
        collector.poll()


def test_idle_dword_wrap_and_disabled_policy_before_input_access():
    assert SessionSample(SESSION, 1000, 0x100000100, 0xFFFFFFF0).idle_ms() == 272
    api = Sessions(sample())
    collector = WindowsActivityCollector(
        device_uid="synthetic-native", policy=replace(POLICY, enabled=False), api=api
    )
    with pytest.raises(TelemetryRefused):
        collector.poll()
    assert api.calls == 0


def test_all_native_entrypoints_refuse_without_host_qualification(monkeypatch):
    import ctypes

    monkeypatch.setattr(
        ctypes, "WinDLL", lambda *a, **k: pytest.fail("Native API loaded")
    )
    for call in (
        Win32SessionApi().sample,
        Win32WindowCapture().context,
        lambda: WindowsNoticeDialog()(None),
    ):
        with pytest.raises(TelemetryRefused, match="QUALIFICATION_REQUIRED"):
            call()


class Capture:
    def __init__(self):
        self.value = CaptureContext(
            sample(),
            WindowTarget(
                1, 2, 1, SESSION.user_sid, "synthetic.exe", (0, 0, 32, 24), 100
            ),
            "Default",
            "WinSta0",
            False,
        )
        self.after = None
        self.calls = 0

    def context(self):
        return self.after if self.calls and self.after else self.value

    def capture(self, target):
        self.calls += 1
        return PixelFrame(32, 24, bytes([128, 0, 0, 255]) * (32 * 24))


def capture_setup(**changes):
    policy = CapturePolicy(
        POLICY,
        frozenset({SESSION.user_sid}),
        "synthetic-notice-v1",
        frozenset({"synthetic.exe"}),
        enabled=True,
        interval_seconds=60,
        **changes,
    )
    api = Capture()
    notice = SessionNotice(lambda p: True)
    notice.present(api.value, policy)
    return ScreenshotCollector(policy=policy, api=api, notice=notice), api, notice


def test_real_png_encoder_interval_and_duplicate_capture_suppression():
    collector, api, _ = capture_setup()
    image = collector.poll()
    with Image.open(BytesIO(image.png)) as decoded:
        assert decoded.format == "PNG" and decoded.size == (32, 24)
        assert decoded.getpixel((0, 0)) == (0, 0, 128)
        assert not decoded.info
    assert collector.poll() is None and api.calls == 1
    api.value = replace(api.value, sample=sample(1060))
    assert (
        collector.poll() is None and api.calls == 2
    )  # Unchanged pixels not queued again.


@pytest.mark.parametrize(
    "change",
    [
        "locked",
        "disconnected",
        "other_user",
        "secure_desktop",
        "occluded",
        "sensitive_app",
        "wrong_owner",
    ],
)
def test_capture_refusals_do_not_read_pixels(change):
    collector, api, _ = capture_setup()
    ctx = api.value
    if change == "locked":
        ctx = replace(ctx, sample=sample(session=replace(SESSION, unlocked=False)))
    elif change == "disconnected":
        ctx = replace(ctx, sample=sample(session=replace(SESSION, connected=False)))
    elif change == "other_user":
        ctx = replace(
            ctx, sample=sample(session=replace(SESSION, user_sid="S-1-5-21-1-2-3-1002"))
        )
    elif change == "secure_desktop":
        ctx = replace(ctx, desktop="Winlogon")
    elif change == "occluded":
        ctx = replace(ctx, occluded=True)
    elif change == "sensitive_app":
        ctx = replace(ctx, target=replace(ctx.target, application="chrome.exe"))
        collector.policy = replace(
            collector.policy, allowed_applications=frozenset({"chrome.exe"})
        )
    else:
        ctx = replace(ctx, target=replace(ctx.target, user_sid="S-1-5-21-1-2-3-1002"))
    api.value = ctx
    with pytest.raises(TelemetryRefused):
        collector.poll()
    assert api.calls == 0


def test_policy_disabled_notice_expiry_and_mid_capture_lock_discard_pixels():
    collector, api, notice = capture_setup()
    collector.policy = replace(collector.policy, enabled=False)
    with pytest.raises(TelemetryRefused):
        collector.poll()
    assert api.calls == 0
    collector, api, notice = capture_setup()
    notice.lease = None
    with pytest.raises(TelemetryRefused):
        collector.poll()
    assert api.calls == 0
    collector, api, _ = capture_setup()
    api.after = replace(
        api.value, sample=sample(session=replace(SESSION, unlocked=False))
    )
    with pytest.raises(TelemetryRefused):
        collector.poll()
    assert api.calls == 1 and collector.last_digest is None


def test_notice_is_generation_policy_and_time_bound():
    collector, api, notice = capture_setup()
    for session, policy, at in [
        (replace(SESSION, generation=11), collector.policy, 1000),
        (SESSION, replace(collector.policy, notice_revision="different-notice"), 1000),
        (SESSION, collector.policy, 1000 + 8 * 3600),
    ]:
        with pytest.raises(TelemetryRefused):
            notice.require(session, policy, at)
    refused = SessionNotice(lambda p: False)
    with pytest.raises(TelemetryRefused):
        refused.present(api.value, collector.policy)


@pytest.mark.parametrize(
    "frame",
    [
        PixelFrame(0, 10, b""),
        PixelFrame(4097, 1, b""),
        PixelFrame(4096, 4096, b""),
        PixelFrame(1, 1, b"short"),
    ],
)
def test_image_resource_limits_before_compression(frame):
    with pytest.raises(TelemetryRefused):
        encode_png(frame)


def test_idle_capture_and_native_error_are_refused_without_private_diagnostics():
    collector, api, _ = capture_setup()
    api.value = replace(api.value, sample=sample(idle=600000))
    with pytest.raises(TelemetryRefused):
        collector.poll()
    assert api.calls == 0
    collector, api, _ = capture_setup()

    def failed():
        raise RuntimeError("SYNTHETIC-private-window-title")

    api.context = failed
    with pytest.raises(TelemetryRefused) as result:
        collector.poll()
    assert "private-window-title" not in str(result.value)


@pytest.mark.skipif(
    __import__("os").name != "nt", reason="Windows ABI with fake DLL boundaries only"
)
def test_wts_token_and_input_adapter_with_fake_native_functions(monkeypatch):
    import ctypes
    from ctypes import wintypes as wt
    from types import SimpleNamespace

    import win32api
    import win32security
    from lingaasys_agent.windows.session_collection import _InfoEx

    info = _InfoEx()
    info.level = 1
    info.data.level1.session_id = 1
    info.data.level1.state = 0
    info.data.level1.flags = 1
    info.data.level1.logon = 77
    protocol = wt.WORD(2)
    freed = []

    def session_id(pid, pointer):
        ctypes.cast(pointer, ctypes.POINTER(wt.DWORD))[0] = 1
        return 1

    def query(server, sid, level, pointer, size):
        value = info if level == 25 else protocol
        ctypes.cast(pointer, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(
            value
        )
        ctypes.cast(size, ctypes.POINTER(wt.DWORD))[0] = ctypes.sizeof(value)
        return 1

    def last_input(pointer):
        pointer._obj.tick = 900
        return 1

    kernel = SimpleNamespace(
        ProcessIdToSessionId=session_id, GetTickCount64=lambda: 1000
    )
    user = SimpleNamespace(GetLastInputInfo=last_input)
    wts = SimpleNamespace(
        WTSQuerySessionInformationW=query, WTSFreeMemory=lambda p: freed.append(p.value)
    )

    def load(name, **kwargs):
        assert kwargs["winmode"] == 0x800
        return {"kernel32": kernel, "user32": user, "wtsapi32": wts}[name]

    monkeypatch.setattr(ctypes, "WinDLL", load)
    monkeypatch.setattr(win32api, "GetCurrentProcess", lambda: 0)
    monkeypatch.setattr(
        win32security,
        "OpenProcessToken",
        lambda *a: SimpleNamespace(Close=lambda: None),
    )
    monkeypatch.setattr(
        win32security,
        "GetTokenInformation",
        lambda token, kind: (
            (SESSION.user_sid, 0) if kind == win32security.TokenUser else 1
        ),
    )
    monkeypatch.setattr(win32security, "ConvertSidToStringSid", lambda sid: sid)
    authority = SimpleNamespace(
        require=lambda op: None
    )  # Explicit synthetic injected authority.
    api = Win32SessionApi(authorization=authority)
    result = api.sample()
    assert (
        result.session.rdp
        and result.session.generation == 77
        and result.idle_ms() == 100
        and len(freed) == 2
    )
    info.data.level1.flags = -1
    with pytest.raises(TelemetryRefused):
        api.sample()
    assert len(freed) == 4


def test_gdi_failure_cleans_owned_handles_without_real_capture(monkeypatch):
    from types import SimpleNamespace

    _, api, _ = capture_setup()
    ctx = api.value
    closed = []
    native = Win32WindowCapture()
    monkeypatch.setattr(native, "context", lambda: ctx)
    dpi = []

    def set_dpi(value):
        dpi.append(value)
        return 100

    user = SimpleNamespace(
        GetDC=lambda h: 1,
        ReleaseDC=lambda h, dc: closed.append(("screen", dc)),
        SetThreadDpiAwarenessContext=set_dpi,
    )
    gdi = SimpleNamespace(
        CreateCompatibleDC=lambda dc: 2,
        CreateCompatibleBitmap=lambda *a: 3,
        SelectObject=lambda *a: 4,
        BitBlt=lambda *a: False,
        DeleteObject=lambda h: closed.append(("bitmap", h)),
        DeleteDC=lambda h: closed.append(("memory", h)),
    )
    monkeypatch.setattr(native, "_libraries", lambda: (user, gdi, None))
    with pytest.raises(TelemetryRefused):
        native.capture(ctx.target)
    assert closed == [("bitmap", 3), ("memory", 2), ("screen", 1)]
    assert len(dpi) == 2 and dpi[-1] == 100
