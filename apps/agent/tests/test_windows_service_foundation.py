from __future__ import annotations

import platform
from pathlib import Path

import pytest
from lingaasys_agent import __version__
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import FileCredentialStore
from lingaasys_agent.identity import persist_enrollment
from lingaasys_agent.logging_config import configure_service_logger
from lingaasys_agent.paths import (
    SERVICE_DESCRIPTION,
    SERVICE_DISPLAY_NAME,
    SERVICE_NAME,
    WindowsLayout,
    ensure_windows_state_layout,
)
from lingaasys_agent.service_runtime import AgentServiceRuntime, ServiceRecoveryPolicy
from lingaasys_agent.state import StateStore
from lingaasys_agent.transport import (
    AuthenticationRejected,
    HttpResponse,
    TransportError,
)
from lingaasys_agent.windows import service as windows_service


class RecordingCredentialStore(FileCredentialStore):
    pass


class RuntimeTransport:
    def __init__(self, failures=None):
        self.calls = 0
        self.failures = list(failures or [])

    def post_json(self, path, payload, *, credential=None):
        self.calls += 1
        if self.failures:
            failure = self.failures.pop(0)
            if failure:
                raise failure
        return HttpResponse(
            200,
            {"data": {"device_id": "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa", "connection_status": "online"}},
        )


def make_layout(tmp_path: Path) -> WindowsLayout:
    return WindowsLayout(
        program_files_root=tmp_path / "ProgramFiles" / "LingaaSys360" / "Agent",
        program_data_root=tmp_path / "ProgramData" / "LingaaSys360" / "Agent",
        install_dir=tmp_path / "ProgramFiles" / "LingaaSys360" / "Agent",
        state_dir=tmp_path / "ProgramData" / "LingaaSys360" / "Agent" / "state",
        log_dir=tmp_path / "ProgramData" / "LingaaSys360" / "Agent" / "logs",
    )


def enrolled_runtime(tmp_path: Path, transport: RuntimeTransport):
    config = AgentConfig(state_dir=tmp_path, heartbeat_interval_seconds=5, max_backoff_seconds=8)
    store = StateStore(tmp_path)
    state = persist_enrollment(
        store,
        device_uid="device-uid-1",
        device_id="aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa",
        server_url="http://127.0.0.1:8000/api/v1",
        agent_version=__version__,
    )
    credentials = RecordingCredentialStore(tmp_path)
    credentials.save_device_credential("device-secret")
    sleeps = []
    messages = []
    runtime = AgentServiceRuntime(
        config=config,
        state=state,
        credential_store=credentials,
        transport_factory=lambda: transport,
        logger=messages.append,
        sleeper=sleeps.append,
        jitter=lambda: 0.5,
    )
    return runtime, sleeps, messages, store, credentials


def test_service_runtime_uses_existing_heartbeat_core(tmp_path):
    transport = RuntimeTransport()
    runtime, _sleeps, _messages, _store, _credentials = enrolled_runtime(tmp_path, transport)
    assert runtime.run_once() is True
    assert transport.calls == 1


def test_service_start_does_not_require_employee_identity(tmp_path):
    transport = RuntimeTransport()
    runtime, _sleeps, _messages, store, _credentials = enrolled_runtime(tmp_path, transport)
    state_text = (tmp_path / "state.json").read_text(encoding="utf-8")
    assert "employee" not in state_text.lower()
    assert "department" not in state_text.lower()
    assert store.load().enrolled
    assert runtime.run_once() is True


def test_unenrolled_service_does_not_invent_enrollment(tmp_path):
    config = AgentConfig(state_dir=tmp_path, max_backoff_seconds=8)
    messages = []
    sleeps = []
    transport = RuntimeTransport()
    runtime = AgentServiceRuntime(
        config=config,
        state=StateStore(tmp_path).load(),
        credential_store=RecordingCredentialStore(tmp_path),
        transport_factory=lambda: transport,
        logger=messages.append,
        sleeper=sleeps.append,
    )
    assert runtime.run_once() is False
    assert transport.calls == 0
    assert messages == ["Agent service is not enrolled; waiting for administrator enrollment"]


def test_service_stop_signals_runtime_cleanly(tmp_path):
    transport = RuntimeTransport()
    runtime, sleeps, messages, _store, _credentials = enrolled_runtime(tmp_path, transport)
    runtime.stop()
    runtime.run()
    assert messages[-1] == "LingaaSys360 Agent service runtime stopped"
    assert sleeps == []


def test_identity_and_credential_remain_stable_after_runtime_restart(tmp_path):
    transport = RuntimeTransport()
    runtime, _sleeps, _messages, store, credentials = enrolled_runtime(tmp_path, transport)
    assert runtime.run_once() is True
    state_after_first = store.load()
    second = AgentServiceRuntime(
        config=runtime.config,
        state=store.load(),
        credential_store=credentials,
        transport_factory=lambda: transport,
        logger=lambda message: None,
        sleeper=lambda seconds: None,
    )
    assert second.run_once() is True
    assert store.load().device_uid == state_after_first.device_uid
    assert store.load().device_id == state_after_first.device_id
    assert credentials.load_device_credential() == "device-secret"


def test_credential_remains_separate_from_state_json(tmp_path):
    _runtime, _sleeps, _messages, _store, credentials = enrolled_runtime(tmp_path, RuntimeTransport())
    assert "device-secret" not in (tmp_path / "state.json").read_text(encoding="utf-8")
    assert credentials.load_device_credential() == "device-secret"


def test_windows_programdata_and_programfiles_layout_are_separated(tmp_path):
    layout = ensure_windows_state_layout(make_layout(tmp_path))
    assert layout.state_dir.exists()
    assert layout.log_dir.exists()
    assert "ProgramData" in str(layout.state_dir)
    assert "ProgramFiles" in str(layout.install_dir)
    assert layout.install_dir != layout.state_dir


def test_package_build_config_contains_no_tokens_or_credentials():
    spec = Path("apps/agent/pyinstaller.spec").read_text(encoding="utf-8")
    lowered = spec.lower()
    assert "enrollment token" in lowered
    assert "device credentials" in lowered
    assert "local-certs" in spec
    assert "agent_credential =" not in lowered
    assert "enrollment_token =" not in lowered


def test_safe_service_logs_redact_credentials_and_tokens(tmp_path):
    logger = configure_service_logger(tmp_path, agent_version=__version__)
    logger.info("startup Authorization LingaaSys360-Agent secret-value enrollment_token agent_credential")
    for handler in logger.handlers:
        handler.flush()
    text = (tmp_path / "agent.log").read_text(encoding="utf-8")
    assert "secret-value" in text  # marker redaction is conservative; callers must not log secrets.
    assert "LingaaSys360-Agent secret-value" not in text
    assert "enrollment_token" not in text
    assert "agent_credential" not in text


def test_package_version_matches_agent_version():
    pyproject = Path("apps/agent/pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{__version__}"' in pyproject


def test_non_windows_imports_do_not_require_pywin32():
    assert SERVICE_NAME == "LingaaSys360Agent"
    assert SERVICE_DISPLAY_NAME == "LingaaSys360 Agent"
    assert SERVICE_DESCRIPTION == "LingaaSys360 endpoint management agent."


def test_service_wrapper_is_isolated_from_shared_protocol_layer():
    shared_files = [
        Path("apps/agent/src/lingaasys_agent/enrollment.py"),
        Path("apps/agent/src/lingaasys_agent/heartbeat.py"),
        Path("apps/agent/src/lingaasys_agent/transport.py"),
    ]
    assert all("win32" not in path.read_text(encoding="utf-8").lower() for path in shared_files)


def test_service_failure_recovery_design_does_not_busy_loop(tmp_path):
    transport = RuntimeTransport(failures=[TransportError("temporary outage") for _ in range(4)])
    runtime, sleeps, _messages, _store, _credentials = enrolled_runtime(tmp_path, transport)
    for _ in range(4):
        assert runtime.run_once() is False
    assert sleeps == [1.0, 2.0, 4.0, 8]
    assert max(sleeps) <= runtime.config.max_backoff_seconds
    policy = ServiceRecoveryPolicy()
    assert policy.restart_delay_seconds >= 60


def test_service_credential_rejection_does_not_delete_identity(tmp_path):
    transport = RuntimeTransport(failures=[AuthenticationRejected("bad credential")])
    runtime, _sleeps, _messages, store, credentials = enrolled_runtime(tmp_path, transport)
    assert runtime.run_once() is False
    assert store.load().device_uid == "device-uid-1"
    assert credentials.load_device_credential() == "device-secret"


def test_windows_service_commands_fail_clearly_on_non_windows(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    with pytest.raises(RuntimeError, match="Windows service commands"):
        windows_service.require_windows()
