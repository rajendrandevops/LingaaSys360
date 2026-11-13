from __future__ import annotations

import ctypes
import platform
import sys
import threading
from pathlib import Path

from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import default_credential_store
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
        raise RuntimeError("Run the authorized removal from an elevated administrator terminal.")


def service_config() -> AgentConfig:
    layout = ensure_windows_state_layout()
    state = StateStore(layout.state_dir).load()
    return AgentConfig(
        server_url=state.server_url or AgentConfig().server_url,
        state_dir=layout.state_dir,
        allow_loopback_http=state.allow_loopback_http,
    )


def run_service_runtime(stop_event: threading.Event | None = None) -> None:
    layout = ensure_windows_state_layout()
    verify_service_directory(layout.state_dir)
    verify_service_directory(layout.log_dir)
    for protected_file in (layout.state_dir / "state.json", layout.state_dir / "device.credential.dpapi"):
        if protected_file.exists():
            verify_service_directory(protected_file)
    config = service_config()
    state_store = StateStore(config.state_dir)
    state = state_store.load()
    credential_store = default_credential_store(config.state_dir)
    logger = configure_service_logger(
        layout.log_dir, agent_version=config.agent_version
    )
    runtime = AgentServiceRuntime(
        config=config,
        state=state,
        state_store=state_store,
        credential_store=credential_store,
        transport_factory=lambda: UrlLibTransport(
            base_url=state_store.load().server_url or config.normalized_server_url(),
            agent_version=config.agent_version,
            timeout_seconds=config.request_timeout_seconds,
            allow_loopback_http=state_store.load().allow_loopback_http,
        ),
        logger=logger.info,
        stop_event=stop_event,
    )
    runtime.run()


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
        raise RuntimeError("Install the packaged executable under Program Files; source virtual environments are not service deployments.")
    from lingaasys_agent.paths import windows_layout
    layout = windows_layout()
    if Path(sys.executable).resolve().parent != layout.install_dir.resolve():
        raise RuntimeError("Service executable must be installed under the documented Program Files directory.")
    verify_service_directory(layout.state_dir)
    verify_service_directory(layout.log_dir)
    win32serviceutil.InstallService(
        pythonClassString="lingaasys_agent.windows.win32_service.LingaaSys360AgentService",
        serviceName=SERVICE_NAME,
        displayName=SERVICE_DISPLAY_NAME,
        description=SERVICE_DESCRIPTION,
        startType=win32service.SERVICE_AUTO_START,
        userName=r"NT AUTHORITY\LocalService",
        exeName=sys.executable,
    )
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
    win32serviceutil.RemoveService(SERVICE_NAME)
    return 0


def start_service() -> int:
    require_windows()
    try:
        import win32serviceutil  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("pywin32 is required to start the Windows service.") from exc
    import win32service
    state = win32serviceutil.QueryServiceStatus(SERVICE_NAME)[1]
    if state == win32service.SERVICE_STOP_PENDING:
        win32serviceutil.WaitForServiceStatus(SERVICE_NAME, win32service.SERVICE_STOPPED, 30)
        state = win32service.SERVICE_STOPPED
    if state not in {win32service.SERVICE_RUNNING, win32service.SERVICE_START_PENDING}:
        win32serviceutil.StartService(SERVICE_NAME)
    win32serviceutil.WaitForServiceStatus(SERVICE_NAME, win32service.SERVICE_RUNNING, 30)
    return 0


def stop_service() -> int:
    require_windows()
    try:
        import win32serviceutil  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("pywin32 is required to stop the Windows service.") from exc
    import win32service
    state = win32serviceutil.QueryServiceStatus(SERVICE_NAME)[1]
    if state == win32service.SERVICE_START_PENDING:
        win32serviceutil.WaitForServiceStatus(SERVICE_NAME, win32service.SERVICE_RUNNING, 30)
        state = win32service.SERVICE_RUNNING
    if state not in {win32service.SERVICE_STOPPED, win32service.SERVICE_STOP_PENDING}:
        win32serviceutil.StopService(SERVICE_NAME)
    win32serviceutil.WaitForServiceStatus(SERVICE_NAME, win32service.SERVICE_STOPPED, 30)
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
    status = win32serviceutil.QueryServiceStatus(SERVICE_NAME)
    print(f"{SERVICE_NAME} status: {status}")
    return 0


def service_main(argv: list[str] | None = None) -> int:
    argv = argv or sys.argv[1:]
    if not argv:
        raise RuntimeError("Specify install, start, stop, restart, status, remove, or run.")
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
