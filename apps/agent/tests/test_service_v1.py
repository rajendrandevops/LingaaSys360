from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest
from lingaasys_agent.credentials import WindowsDpapiCredentialStore
from lingaasys_agent.logging_config import configure_service_logger
from lingaasys_agent.transport import TransportError, UrlLibTransport
from lingaasys_agent.windows import service
from test_windows_service_foundation import RuntimeTransport, enrolled_runtime

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Native Windows/pywin32 validation")


def test_dpapi_failure_waits_without_network_or_secret_logs(tmp_path, monkeypatch):
    transport = RuntimeTransport()
    runtime, sleeps, messages, store, credentials = enrolled_runtime(tmp_path, transport)
    def fail():
        raise OSError("private-credential-must-not-be-logged")
    monkeypatch.setattr(credentials, "load_device_credential", fail)
    assert not runtime.run_once()
    assert sleeps == [runtime.config.max_backoff_seconds]
    assert transport.calls == 0 and store.load().enrolled
    assert "private-credential" not in " ".join(messages)


def test_permanent_protocol_failure_uses_maximum_delay(tmp_path):
    runtime, sleeps, _, _, _ = enrolled_runtime(tmp_path, RuntimeTransport([TransportError("fixed", retryable=False)]))
    assert not runtime.run_once()
    assert sleeps == [runtime.config.max_backoff_seconds]


def test_stop_interrupts_long_service_wait(tmp_path):
    runtime, _, _, _, _ = enrolled_runtime(tmp_path, RuntimeTransport())
    runtime.sleeper = None
    waiting = threading.Event()
    def wait():
        waiting.set()
        assert runtime.wait_or_stop(3600)
    worker = threading.Thread(target=wait)
    worker.start()
    assert waiting.wait(1)
    runtime.stop()
    worker.join(1)
    assert not worker.is_alive()


@windows_only
def test_restart_waits_for_stopped_then_running(monkeypatch):
    import win32service
    import win32serviceutil
    events = []
    states = iter([win32service.SERVICE_RUNNING, win32service.SERVICE_STOPPED])
    monkeypatch.setattr(win32serviceutil, "QueryServiceStatus", lambda name: (0, next(states)))
    monkeypatch.setattr(win32serviceutil, "StopService", lambda name: events.append("stop"))
    monkeypatch.setattr(win32serviceutil, "StartService", lambda name: events.append("start"))
    monkeypatch.setattr(win32serviceutil, "WaitForServiceStatus", lambda name, state, timeout: events.append(state))
    assert service.restart_service() == 0
    assert events == ["stop", win32service.SERVICE_STOPPED, "start", win32service.SERVICE_RUNNING]


@windows_only
def test_remove_never_deletes_service_if_stop_fails(monkeypatch):
    import win32serviceutil
    removed = []
    def fail():
        raise RuntimeError("stop timeout")
    monkeypatch.setattr(service, "stop_service", fail)
    monkeypatch.setattr(win32serviceutil, "RemoveService", removed.append)
    with pytest.raises(RuntimeError, match="stop timeout"):
        service.remove_service(authorization_verified=True)
    assert removed == []


@windows_only
@pytest.mark.parametrize("action,pending", [("start", 2), ("stop", 3)])
def test_pending_service_operation_waits_without_duplicate_control(monkeypatch, action, pending):
    import win32serviceutil
    calls = []
    monkeypatch.setattr(win32serviceutil, "QueryServiceStatus", lambda name: (0, pending))
    monkeypatch.setattr(win32serviceutil, "StartService", lambda name: calls.append("start"))
    monkeypatch.setattr(win32serviceutil, "StopService", lambda name: calls.append("stop"))
    monkeypatch.setattr(win32serviceutil, "WaitForServiceStatus", lambda *args: calls.append("wait"))
    getattr(service, action + "_service")()
    assert calls == ["wait"]


@windows_only
def test_source_service_install_refuses_user_profile_deployment(monkeypatch):
    monkeypatch.setattr(service.sys, "frozen", False, raising=False)
    with pytest.raises(RuntimeError, match="packaged executable"):
        service.install_service()


@pytest.mark.parametrize("message", [
    "Authorization LingaaSys360-Agent confidential-value",
    'enrollment_token="confidential-value"',
    '{"agent_credential": "confidential-value"}',
    "PASSWORD confidential-value",
])
def test_structured_logs_remove_secret_value(tmp_path, message):
    logger = configure_service_logger(tmp_path, agent_version="0.1.0")
    logger.info(message)
    line = (tmp_path / "agent.log").read_text(encoding="utf-8")
    assert "confidential-value" not in line
    assert json.loads(line)["message"] == "[REDACTED sensitive diagnostic]"


def test_logger_reconfiguration_closes_old_file(tmp_path):
    logger = configure_service_logger(tmp_path, agent_version="0.1.0")
    previous = logger.handlers[0]
    configure_service_logger(tmp_path, agent_version="0.1.0")
    assert previous.stream is None


def test_response_body_resource_limit():
    transport = UrlLibTransport(base_url="https://example.invalid", agent_version="0.1.0")
    with pytest.raises(TransportError, match="resource limit"):
        transport._read_json(b" " * 65_537)


@windows_only
def test_native_machine_dpapi_round_trip_without_interactive_ui(tmp_path):
    store = WindowsDpapiCredentialStore(tmp_path)
    store.save_device_credential("synthetic-native-dpapi-value")
    assert store.load_device_credential() == "synthetic-native-dpapi-value"
    assert b"synthetic-native-dpapi-value" not in store.path.read_bytes()


@pytest.mark.parametrize("sddl,valid", [
    ("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1301bf;;;LS)", True),
    ("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FA;;;WD)", False),
    ("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;FR;;;LS)", False),
])
@windows_only
def test_service_acl_requires_restricted_principals_and_service_write_rights(tmp_path, monkeypatch, sddl, valid):
    import win32security
    from lingaasys_agent.windows.security import verify_service_directory
    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(sddl, 1)
    monkeypatch.setattr(win32security, "GetNamedSecurityInfo", lambda *args: descriptor)
    if valid:
        verify_service_directory(Path(tmp_path))
    else:
        with pytest.raises(RuntimeError, match="ACL"):
            verify_service_directory(Path(tmp_path))
