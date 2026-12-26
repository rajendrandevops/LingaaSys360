from __future__ import annotations

import threading

try:
    import servicemanager  # type: ignore[import-not-found]
    import win32service  # type: ignore[import-not-found]
    import win32serviceutil  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - imported only on Windows with pywin32
    servicemanager = None
    win32service = None
    win32serviceutil = object

from lingaasys_agent.paths import (
    SERVICE_DESCRIPTION,
    SERVICE_DISPLAY_NAME,
    SERVICE_NAME,
)
from lingaasys_agent.windows.service import run_service_runtime


class LingaaSys360AgentService(win32serviceutil.ServiceFramework):  # type: ignore[misc]
    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = SERVICE_DISPLAY_NAME
    _svc_description_ = SERVICE_DESCRIPTION

    def __init__(self, args):
        super().__init__(args)
        self.stop_event = threading.Event()
        self._runtime_ready = False

    def SvcStop(self):
        self.stop_event.set()
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)

    def SvcRun(self):
        # Override the base class's early RUNNING report. Ready means local
        # preflight passed, not that the network/remote device is live.
        self.ReportServiceStatus(win32service.SERVICE_START_PENDING, waitHint=20000)
        try:
            self.SvcDoRun()
        except Exception as exc:  # noqa: BLE001 -- SCM boundary reports sanitized failure, never success.
            from lingaasys_agent.instance import AgentInstanceError
            from lingaasys_agent.windows.service import ServiceStartupError

            message = "[AGENT_SERVICE_RUNTIME_FAILED] Service failed; inspect protected diagnostics; identity was retained."
            if isinstance(exc, (ServiceStartupError, AgentInstanceError)):
                for code in (
                    "AGENT_SERVICE_ACL_UNSAFE",
                    "AGENT_SERVICE_CONFIG_UNAVAILABLE",
                    "AGENT_SERVICE_CREDENTIAL_UNAVAILABLE",
                    "AGENT_ALREADY_RUNNING",
                    "AGENT_LOCK_UNAVAILABLE",
                ):
                    if str(exc).startswith(f"[{code}]"):
                        message = f"[{code}] Service startup failed; identity was retained; review approved configuration, account access and protected diagnostics."
                        break
            try:
                servicemanager.LogErrorMsg(message)
            except Exception:  # noqa: BLE001, S110 -- logging failure must not convert a service failure to success.
                pass
            # pywin32's native host sets the final STOPPED status. It sees a
            # nonzero failure only if SvcRun raises; returning here would let
            # the host overwrite our error with a successful stop.
            raise RuntimeError(
                "[AGENT_SERVICE_FAILED] Service startup/runtime failed; review sanitized diagnostics."
            ) from None
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)

    def _ready(self):
        if not self.stop_event.is_set():
            self._runtime_ready = True
            self.ReportServiceStatus(win32service.SERVICE_RUNNING)

    def SvcInterrogate(self):
        if self.stop_event.is_set():
            status = win32service.SERVICE_STOP_PENDING
        elif self._runtime_ready:
            status = win32service.SERVICE_RUNNING
        else:
            status = win32service.SERVICE_START_PENDING
        self.ReportServiceStatus(status)

    def SvcDoRun(self):
        servicemanager.LogInfoMsg(f"{SERVICE_NAME} starting")
        run_service_runtime(stop_event=self.stop_event, on_ready=self._ready)
        if not self.stop_event.is_set():
            raise RuntimeError("Unexpected runtime termination")
        servicemanager.LogInfoMsg(f"{SERVICE_NAME} stopped")

    def SvcShutdown(self):
        self.SvcStop()
