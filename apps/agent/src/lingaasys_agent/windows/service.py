from __future__ import annotations

import ctypes
import json
import platform
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import default_credential_store
from lingaasys_agent.instance import heartbeat_instance
from lingaasys_agent.logging_config import configure_service_logger
from lingaasys_agent.paths import (
    SERVICE_DESCRIPTION,
    SERVICE_DISPLAY_NAME,
    SERVICE_NAME,
    ensure_windows_state_layout,
)
from lingaasys_agent.service_runtime import AgentServiceRuntime
from lingaasys_agent.state import StateStore
from lingaasys_agent.transport import UrlLibTransport
from lingaasys_agent.windows.security import verify_service_directory


class ServiceNotInstalled(RuntimeError):
    """No automatic installation, removal success or local-state cleanup implied."""


def _service_call(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except Exception as exc:
        # pywintypes.error is not OSError. Translate only numeric Win32 errors;
        # unrelated exceptions retain their original semantics.
        code = getattr(exc, "winerror", None)
        if code is None and exc.args and type(exc.args[0]) is int:
            code = exc.args[0]
        if code == 1060:
            raise ServiceNotInstalled(
                "[AGENT_SERVICE_NOT_INSTALLED WIN32 1060] Service is not installed. Review approved installation; no automatic repair or state cleanup was performed."
            ) from None
        if type(code) is int and 0 <= code <= 65535:
            raise RuntimeError(
                f"[AGENT_SERVICE_ERROR WIN32 {code}] Service operation failed; administrator review required."
            ) from None
        raise


def require_windows() -> None:
    if platform.system().lower() != "windows":
        raise RuntimeError("Windows service commands are available only on Windows.")


def require_administrator() -> None:
    require_windows()
    try:
        elevated = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        elevated = False
    if not elevated:
        raise RuntimeError(
            "Run the authorized removal from an elevated administrator terminal."
        )


class ServiceStartupError(RuntimeError):
    pass


def service_config() -> AgentConfig:
    layout = ensure_windows_state_layout()
    try:
        state = StateStore(layout.state_dir).load()
        interval = 60
        settings_path = layout.state_dir / "service-config.json"
        if settings_path.exists():
            verify_service_directory(settings_path)
            settings = json.loads(settings_path.read_text(encoding="utf-8"))
            if not isinstance(settings, dict) or set(settings) != {
                "heartbeat_interval_seconds"
            }:
                raise ValueError("Invalid service configuration")
            interval = settings["heartbeat_interval_seconds"]
            if type(interval) is not int or not 5 <= interval <= 3600:
                raise ValueError("Invalid heartbeat interval")
        config = AgentConfig(
            server_url=state.server_url or AgentConfig().server_url,
            state_dir=layout.state_dir,
            allow_loopback_http=state.allow_loopback_http,
            heartbeat_interval_seconds=interval,
        )
        # An unenrolled service waits for administrator enrollment without using
        # the development default URL. An enrolled service validates its server.
        if state.enrolled:
            config.validate()
        return config
    except (OSError, ValueError, RuntimeError):
        raise ServiceStartupError(
            "[AGENT_SERVICE_CONFIG_UNAVAILABLE] State/configuration cannot be read or validated; no identity was changed."
        ) from None


def run_service_runtime(
    stop_event: threading.Event | None = None,
    on_ready: Callable[[], None] | None = None,
) -> None:
    layout = ensure_windows_state_layout()
    try:
        verify_service_directory(layout.state_dir)
        verify_service_directory(layout.log_dir)
        for protected_file in (
            layout.state_dir / "state.json",
            layout.state_dir / "device.credential.dpapi",
        ):
            if protected_file.exists():
                verify_service_directory(protected_file)
    except Exception:  # noqa: BLE001 -- native ACL boundary must fail closed without raw diagnostics.
        raise ServiceStartupError(
            "[AGENT_SERVICE_ACL_UNSAFE] State/log permissions cannot be verified; use the approved installer repair procedure."
        ) from None
    with heartbeat_instance(layout.state_dir):
        config = service_config()
        state_store = StateStore(config.state_dir)
        try:
            state = state_store.load()
            credential_store = default_credential_store(config.state_dir)
            if state.enrolled and not credential_store.load_device_credential():
                raise ValueError("Missing credential")
        except (OSError, ValueError, RuntimeError):
            raise ServiceStartupError(
                "[AGENT_SERVICE_CREDENTIAL_UNAVAILABLE] Enrolled state/DPAPI credential cannot be read by the service account; identity was retained."
            ) from None
        logger = configure_service_logger(
            layout.log_dir, agent_version=config.agent_version
        )
        runtime = AgentServiceRuntime(
            config=config,
            state=state,
            state_store=state_store,
            credential_store=credential_store,
            transport_factory=lambda: UrlLibTransport(
                # Payload and destination share the checked iteration snapshot.
                base_url=runtime.state.server_url or config.normalized_server_url(),
                agent_version=config.agent_version,
                timeout_seconds=config.request_timeout_seconds,
                allow_loopback_http=runtime.state.allow_loopback_http,
            ),
            logger=logger.info,
            stop_event=stop_event,
        )
        if stop_event is not None and stop_event.is_set():
            return
        if on_ready is not None:
            on_ready()
        runtime.run()


def configure_failure_recovery() -> None:
    """Only called by explicit installation; never by status/start/heartbeat."""
    import win32service

    manager = handle = None
    try:
        manager = _service_call(
            win32service.OpenSCManager, None, None, win32service.SC_MANAGER_CONNECT
        )
        handle = _service_call(
            win32service.OpenService,
            manager,
            SERVICE_NAME,
            win32service.SERVICE_CHANGE_CONFIG
            | win32service.SERVICE_QUERY_CONFIG
            | win32service.SERVICE_START,
        )
        actions = [
            (win32service.SC_ACTION_RESTART, delay) for delay in (60000, 120000, 300000)
        ]
        _service_call(
            win32service.ChangeServiceConfig2,
            handle,
            win32service.SERVICE_CONFIG_FAILURE_ACTIONS,
            {"ResetPeriod": 3600, "RebootMsg": "", "Command": "", "Actions": actions},
        )
        _service_call(
            win32service.ChangeServiceConfig2,
            handle,
            win32service.SERVICE_CONFIG_FAILURE_ACTIONS_FLAG,
            True,
        )
        actual = _service_call(
            win32service.QueryServiceConfig2,
            handle,
            win32service.SERVICE_CONFIG_FAILURE_ACTIONS,
        )
        flag = _service_call(
            win32service.QueryServiceConfig2,
            handle,
            win32service.SERVICE_CONFIG_FAILURE_ACTIONS_FLAG,
        )
        if (
            actual["ResetPeriod"] != 3600
            or list(actual["Actions"]) != actions
            or not flag
            or actual.get("Command")
        ):
            raise RuntimeError(
                "[AGENT_SERVICE_RECOVERY_UNVERIFIED] Recovery configuration readback failed; registration may be partial. Do not start until reviewed."
            )
    finally:
        try:
            if handle is not None:
                _service_call(win32service.CloseServiceHandle, handle)
        finally:
            if manager is not None:
                _service_call(win32service.CloseServiceHandle, manager)


def install_service() -> int:
    require_windows()
    try:
        import win32service  # type: ignore[import-not-found]
        import win32serviceutil  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "pywin32 is required to install the Windows service."
        ) from exc
    if not getattr(sys, "frozen", False):
        raise RuntimeError(
            "Install the packaged executable under Program Files; source virtual environments are not service deployments."
        )
    from lingaasys_agent.paths import windows_layout

    layout = windows_layout()
    if Path(sys.executable).resolve().parent != layout.install_dir.resolve():
        raise RuntimeError(
            "Service executable must be installed under the documented Program Files directory."
        )
    verify_service_directory(layout.state_dir)
    verify_service_directory(layout.log_dir)
    _service_call(
        win32serviceutil.InstallService,
        pythonClassString="lingaasys_agent.windows.win32_service.LingaaSys360AgentService",
        serviceName=SERVICE_NAME,
        displayName=SERVICE_DISPLAY_NAME,
        description=SERVICE_DESCRIPTION,
        startType=win32service.SERVICE_AUTO_START,
        userName=r"NT AUTHORITY\LocalService",
        exeName=sys.executable,
        bRunInteractive=False,
    )
    configure_failure_recovery()
    return 0


def remove_service(*, authorization_verified: bool = False) -> int:
    if not authorization_verified:
        raise RuntimeError(
            "Direct service removal is disabled. Use the authorized `uninstall` workflow."
        )
    require_windows()
    try:
        import win32serviceutil  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "pywin32 is required to remove the Windows service."
        ) from exc
    stop_service()
    _service_call(win32serviceutil.RemoveService, SERVICE_NAME)
    return 0


def start_service() -> int:
    require_windows()
    try:
        import win32serviceutil  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("pywin32 is required to start the Windows service.") from exc
    import win32service

    state = _service_call(win32serviceutil.QueryServiceStatus, SERVICE_NAME)[1]
    if state == win32service.SERVICE_STOP_PENDING:
        _service_call(
            win32serviceutil.WaitForServiceStatus,
            SERVICE_NAME,
            win32service.SERVICE_STOPPED,
            30,
        )
        state = win32service.SERVICE_STOPPED
    if state not in {win32service.SERVICE_RUNNING, win32service.SERVICE_START_PENDING}:
        _service_call(win32serviceutil.StartService, SERVICE_NAME)
    _service_call(
        win32serviceutil.WaitForServiceStatus,
        SERVICE_NAME,
        win32service.SERVICE_RUNNING,
        30,
    )
    return 0


def stop_service() -> int:
    require_windows()
    try:
        import win32serviceutil  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("pywin32 is required to stop the Windows service.") from exc
    import win32service

    state = _service_call(win32serviceutil.QueryServiceStatus, SERVICE_NAME)[1]
    if state == win32service.SERVICE_START_PENDING:
        _service_call(
            win32serviceutil.WaitForServiceStatus,
            SERVICE_NAME,
            win32service.SERVICE_RUNNING,
            30,
        )
        state = win32service.SERVICE_RUNNING
    if state not in {win32service.SERVICE_STOPPED, win32service.SERVICE_STOP_PENDING}:
        _service_call(win32serviceutil.StopService, SERVICE_NAME)
    _service_call(
        win32serviceutil.WaitForServiceStatus,
        SERVICE_NAME,
        win32service.SERVICE_STOPPED,
        30,
    )
    return 0


def restart_service() -> int:
    stop_service()
    return start_service()


def service_status() -> int:
    require_windows()
    try:
        import win32serviceutil  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("pywin32 is required to query the Windows service.") from exc
    status = _service_call(win32serviceutil.QueryServiceStatus, SERVICE_NAME)
    print(f"{SERVICE_NAME} status: {status}")
    return 0


def service_main(argv: list[str] | None = None) -> int:
    argv = argv or sys.argv[1:]
    if not argv:
        raise RuntimeError(
            "Specify install, start, stop, restart, status, remove, or run."
        )
    command = argv[0]
    if command == "install":
        return install_service()
    if command == "start":
        return start_service()
    if command == "stop":
        return stop_service()
    if command == "restart":
        return restart_service()
    if command == "status":
        return service_status()
    if command == "remove":
        return remove_service()
    if command == "run":
        require_windows()
        run_service_runtime()
        return 0
    raise RuntimeError(f"Unknown service command: {command}")
