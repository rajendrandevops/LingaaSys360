"""GDI client-window capture for an explicitly approved, disclosed user helper.

No full desktop capture, impersonation, input switching or import-time API calls.
All calls remain behind the host's native-qualification authority.
"""

from __future__ import annotations

import ctypes
import os
from contextlib import contextmanager
from ctypes import wintypes as wt
from pathlib import PureWindowsPath

from ..screenshot_capture import CaptureContext, PixelFrame, WindowTarget
from ..telemetry_foundation import TelemetryRefused
from .session_collection import UnqualifiedNative, Win32SessionApi


class _BitmapInfo(ctypes.Structure):
    _fields_ = [
        ("size", wt.DWORD),
        ("width", wt.LONG),
        ("height", wt.LONG),
        ("planes", wt.WORD),
        ("bits", wt.WORD),
        ("compression", wt.DWORD),
        ("image_size", wt.DWORD),
        ("xppm", wt.LONG),
        ("yppm", wt.LONG),
        ("colors", wt.DWORD),
        ("important", wt.DWORD),
    ]


class Win32WindowCapture:
    def __init__(self, *, authorization=None):
        self.authorization = authorization or UnqualifiedNative()
        self.sessions = Win32SessionApi(authorization=self.authorization)

    def _libraries(self):
        self.authorization.require("foreground_window_capture")
        if os.name != "nt":
            raise TelemetryRefused("CAPTURE_WINDOWS_REQUIRED")
        u = ctypes.WinDLL("user32", use_last_error=True, winmode=0x800)
        g = ctypes.WinDLL("gdi32", use_last_error=True, winmode=0x800)
        k = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x800)
        specs = [
            (u, "GetForegroundWindow", [], wt.HWND),
            (u, "OpenInputDesktop", [wt.DWORD, wt.BOOL, wt.DWORD], wt.HANDLE),
            (u, "CloseDesktop", [wt.HANDLE], wt.BOOL),
            (u, "GetThreadDesktop", [wt.DWORD], wt.HANDLE),
            (u, "GetProcessWindowStation", [], wt.HANDLE),
            (
                u,
                "GetUserObjectInformationW",
                [
                    wt.HANDLE,
                    ctypes.c_int,
                    ctypes.c_void_p,
                    wt.DWORD,
                    ctypes.POINTER(wt.DWORD),
                ],
                wt.BOOL,
            ),
            (u, "GetClientRect", [wt.HWND, ctypes.POINTER(wt.RECT)], wt.BOOL),
            (u, "ClientToScreen", [wt.HWND, ctypes.POINTER(wt.POINT)], wt.BOOL),
            (
                u,
                "GetWindowThreadProcessId",
                [wt.HWND, ctypes.POINTER(wt.DWORD)],
                wt.DWORD,
            ),
            (u, "IsWindowVisible", [wt.HWND], wt.BOOL),
            (u, "IsIconic", [wt.HWND], wt.BOOL),
            (u, "GetWindowRect", [wt.HWND, ctypes.POINTER(wt.RECT)], wt.BOOL),
            (u, "GetDC", [wt.HWND], wt.HDC),
            (u, "ReleaseDC", [wt.HWND, wt.HDC], ctypes.c_int),
            (g, "CreateCompatibleDC", [wt.HDC], wt.HDC),
            (
                g,
                "CreateCompatibleBitmap",
                [wt.HDC, ctypes.c_int, ctypes.c_int],
                wt.HBITMAP,
            ),
            (g, "SelectObject", [wt.HDC, wt.HANDLE], wt.HANDLE),
            (g, "DeleteObject", [wt.HANDLE], wt.BOOL),
            (g, "DeleteDC", [wt.HDC], wt.BOOL),
            (
                g,
                "BitBlt",
                [
                    wt.HDC,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_int,
                    wt.HDC,
                    ctypes.c_int,
                    ctypes.c_int,
                    wt.DWORD,
                ],
                wt.BOOL,
            ),
            (
                g,
                "GetDIBits",
                [
                    wt.HDC,
                    wt.HBITMAP,
                    wt.UINT,
                    wt.UINT,
                    ctypes.c_void_p,
                    ctypes.POINTER(_BitmapInfo),
                    wt.UINT,
                ],
                ctypes.c_int,
            ),
            (k, "GetCurrentThreadId", [], wt.DWORD),
        ]
        for lib, name, args, result in specs:
            call = getattr(lib, name)
            call.argtypes, call.restype = args, result
        return u, g, k

    @staticmethod
    def _name(user, handle):
        value, needed = ctypes.create_unicode_buffer(128), wt.DWORD()
        if not handle or not user.GetUserObjectInformationW(
            handle, 2, value, ctypes.sizeof(value), ctypes.byref(needed)
        ):
            raise TelemetryRefused("CAPTURE_DESKTOP_UNAVAILABLE")
        return value.value

    @staticmethod
    @contextmanager
    def _physical_pixels(user):
        call = user.SetThreadDpiAwarenessContext
        call.argtypes, call.restype = [wt.HANDLE], wt.HANDLE
        previous = call(wt.HANDLE(-4))  # PER_MONITOR_AWARE_V2, this thread only.
        if not previous:
            raise TelemetryRefused("CAPTURE_DPI_UNAVAILABLE")
        try:
            yield
        finally:
            if not call(previous):
                raise TelemetryRefused("CAPTURE_DPI_RESTORE_FAILED")

    def context(self):
        user, _, _ = self._libraries()
        with self._physical_pixels(user):
            return self._context()

    def _context(self):
        sample = self.sessions.sample()
        if not sample.session.connected or not sample.session.unlocked:
            raise TelemetryRefused("CAPTURE_SESSION_UNAVAILABLE")
        u, _, k = self._libraries()
        desktop = u.OpenInputDesktop(0, False, 1)  # DESKTOP_READOBJECTS only.
        try:
            name = self._name(u, desktop)
            if (
                name != "Default"
                or self._name(u, u.GetThreadDesktop(k.GetCurrentThreadId())) != name
                or self._name(u, u.GetProcessWindowStation()) != "WinSta0"
            ):
                raise TelemetryRefused("CAPTURE_SECURE_DESKTOP_REFUSED")
        finally:
            if desktop:
                u.CloseDesktop(desktop)
        hwnd = u.GetForegroundWindow()
        if not hwnd or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
            raise TelemetryRefused("CAPTURE_WINDOW_UNAVAILABLE")
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        import win32api
        import win32con
        import win32process
        import win32security

        process = win32api.OpenProcess(
            0x1000, False, pid.value
        )  # QUERY_LIMITED_INFORMATION
        try:
            path = win32process.QueryFullProcessImageName(process, 0)
            created = int(
                win32process.GetProcessTimes(process)["CreationTime"].timestamp()
                * 10_000_000
            )
            token = win32security.OpenProcessToken(process, win32con.TOKEN_QUERY)
            try:
                sid = win32security.ConvertSidToStringSid(
                    win32security.GetTokenInformation(token, win32security.TokenUser)[0]
                )
                session_id = win32security.GetTokenInformation(
                    token, win32security.TokenSessionId
                )
            finally:
                token.Close()
        finally:
            process.Close()
        rect, origin = wt.RECT(), wt.POINT()
        if not u.GetClientRect(hwnd, ctypes.byref(rect)) or not u.ClientToScreen(
            hwnd, ctypes.byref(origin)
        ):
            raise TelemetryRefused("CAPTURE_WINDOW_UNAVAILABLE")
        bounds = (origin.x, origin.y, origin.x + rect.right, origin.y + rect.bottom)
        occluded = False
        # Refuse any other visible top-level window intersecting the target. This
        # conservative check also excludes transient authentication/overlay UI.
        u.GetWindow.argtypes, u.GetWindow.restype = [wt.HWND, wt.UINT], wt.HWND
        other, seen = u.GetWindow(hwnd, 3), set()  # GW_HWNDPREV: above this window.
        while other:
            if other in seen or len(seen) >= 512:
                raise TelemetryRefused("CAPTURE_WINDOW_ENUMERATION_FAILED")
            seen.add(other)
            if u.IsWindowVisible(other) and not u.IsIconic(other):
                r = wt.RECT()
                if not u.GetWindowRect(other, ctypes.byref(r)) or (
                    r.left < bounds[2]
                    and r.right > bounds[0]
                    and r.top < bounds[3]
                    and r.bottom > bounds[1]
                ):
                    occluded = True
            other = u.GetWindow(other, 3)
        # Styles/classes only: never read an edit value, title, password or key.
        # Refuse standard password controls even inside an otherwise allowed app.
        child_callback = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        u.GetClassNameW.argtypes, u.GetClassNameW.restype = (
            [wt.HWND, wt.LPWSTR, ctypes.c_int],
            ctypes.c_int,
        )
        style_call = (
            u.GetWindowLongPtrW
            if ctypes.sizeof(ctypes.c_void_p) == 8
            else u.GetWindowLongW
        )
        style_call.argtypes, style_call.restype = (
            [wt.HWND, ctypes.c_int],
            ctypes.c_ssize_t,
        )

        def inspect_child(child, unused):
            nonlocal occluded
            name = ctypes.create_unicode_buffer(128)
            if not u.IsWindowVisible(child):
                return True
            if not u.GetClassNameW(child, name, len(name)):
                occluded = True
            elif name.value.lower() == "edit":
                ctypes.set_last_error(0)
                style = style_call(child, -16)
                if style & 0x20 or (style == 0 and ctypes.get_last_error()):
                    occluded = True
            return True

        u.EnumChildWindows.argtypes, u.EnumChildWindows.restype = (
            [wt.HWND, child_callback, wt.LPARAM],
            wt.BOOL,
        )
        u.EnumChildWindows(hwnd, child_callback(inspect_child), 0)
        return CaptureContext(
            sample,
            WindowTarget(
                hwnd,
                pid.value,
                session_id,
                sid,
                PureWindowsPath(path).name.lower(),
                bounds,
                created,
            ),
            name,
            "WinSta0",
            occluded,
        )

    def capture(self, target):
        user, _, _ = self._libraries()
        with self._physical_pixels(user):
            return self._capture(target)

    def _capture(self, target):
        context = self.context()
        if context.target != target or context.occluded:
            raise TelemetryRefused("CAPTURE_WINDOW_CHANGED")
        u, g, _ = self._libraries()
        left, top, right, bottom = target.bounds
        w, h = right - left, bottom - top
        if not 1 <= w <= 4096 or not 1 <= h <= 4096 or w * h > 4_194_304:
            raise TelemetryRefused("CAPTURE_IMAGE_BOUNDS_INVALID")
        screen = u.GetDC(None)
        memory = bitmap = previous = None
        try:
            if not screen:
                raise TelemetryRefused("CAPTURE_DC_UNAVAILABLE")
            memory = g.CreateCompatibleDC(screen)
            bitmap = g.CreateCompatibleBitmap(screen, w, h)
            if not memory or not bitmap:
                raise TelemetryRefused("CAPTURE_BITMAP_UNAVAILABLE")
            previous = g.SelectObject(memory, bitmap)
            if not previous or previous == ctypes.c_void_p(-1).value:
                raise TelemetryRefused("CAPTURE_BITMAP_UNAVAILABLE")
            if not g.BitBlt(memory, 0, 0, w, h, screen, left, top, 0x00CC0020):
                raise TelemetryRefused("CAPTURE_COPY_FAILED")
            g.SelectObject(memory, previous)
            previous = None
            info = _BitmapInfo(
                ctypes.sizeof(_BitmapInfo), w, -h, 1, 32, 0, w * h * 4, 0, 0, 0, 0
            )
            pixels = ctypes.create_string_buffer(w * h * 4)
            if g.GetDIBits(memory, bitmap, 0, h, pixels, ctypes.byref(info), 0) != h:
                raise TelemetryRefused("CAPTURE_BITMAP_UNAVAILABLE")
            return PixelFrame(w, h, pixels.raw)
        finally:
            if previous and memory:
                g.SelectObject(memory, previous)
            if bitmap:
                g.DeleteObject(bitmap)
            if memory:
                g.DeleteDC(memory)
            if screen:
                u.ReleaseDC(None, screen)


class WindowsNoticeDialog:
    """Explicit visible notice; never called by imports or the existing service."""

    def __init__(self, *, authorization=None):
        self.authorization = authorization or UnqualifiedNative()

    def __call__(self, policy):
        self.authorization.require("visible_monitoring_notice")
        api = Win32WindowCapture(authorization=self.authorization)
        before = api.context()
        s = before.sample.session
        if (
            not s.connected
            or not s.unlocked
            or s.user_sid not in policy.approved_sids
            or (s.rdp and not policy.activity.allow_rdp)
        ):
            raise TelemetryRefused("CAPTURE_NOTICE_UNAVAILABLE")
        user, _, _ = api._libraries()
        user.MessageBoxW.argtypes, user.MessageBoxW.restype = (
            [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT],
            ctypes.c_int,
        )
        text = (
            "Your organization requests disclosed activity monitoring (input-idle and lock state; no keystrokes). "
            f"Screenshots are limited to approved foreground application windows, at least {policy.interval_seconds} seconds apart. "
            "Locked sessions, browsers, authentication desktops and excluded applications are refused. "
            "Stored images are encrypted and access-controlled. Cancel declines this session's screenshot notice. "
            f"Notice revision: {policy.notice_revision}."
        )
        accepted = (
            user.MessageBoxW(
                None, text, "LingaaSys∞ monitoring notice", 0x1 | 0x40 | 0x10000
            )
            == 1
        )
        after = api.context()
        return accepted and before.sample.session == after.sample.session
