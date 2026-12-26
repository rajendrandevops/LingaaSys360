"""Service lifecycle with fake SCM; file locking uses synthetic temp files only."""

import errno
import importlib.util
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from lingaasys_agent import instance, runtime
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import FileCredentialStore
from lingaasys_agent.state import AgentState, StateStore
from lingaasys_agent.windows import service
from test_windows_service_foundation import make_layout

CANARY = "SYNTHETIC-PRIVATE-DETAIL-MUST-NOT-LOG"


def test_console_and_service_lock_share_ownership_and_release(tmp_path):
    original = StateStore(tmp_path)
    original.save(AgentState(device_uid="synthetic-uid"))
    before = original.path.read_bytes()
    with instance.heartbeat_instance(tmp_path):
        with (
            pytest.raises(instance.AgentInstanceError, match="AGENT_ALREADY_RUNNING"),
            instance.heartbeat_instance(tmp_path),
        ):
            pytest.fail("Two owners entered")
        messages = []
        assert (
            runtime.run_console(
                config=AgentConfig(state_dir=tmp_path),
                once=True,
                logger=messages.append,
            )
            == 2
        )
        assert "AGENT_ALREADY_RUNNING" in messages[0]
    with instance.heartbeat_instance(tmp_path):
        pass
    assert original.path.read_bytes() == before
    assert (tmp_path / "heartbeat.lock").exists()  # Never unlink a shared lock.


def test_exception_releases_owner_without_deleting_state(tmp_path):
    with pytest.raises(ValueError), instance.heartbeat_instance(tmp_path):
        raise ValueError("Synthetic failure")
    with instance.heartbeat_instance(tmp_path):
        pass


def test_lock_error_is_sanitized_and_handle_closed(tmp_path, monkeypatch):
    def deny(handle):
        raise OSError(errno.EPERM, CANARY)

    with monkeypatch.context() as patch:
        patch.setattr(instance, "_lock", deny)
        with (
            pytest.raises(
                instance.AgentInstanceError, match="AGENT_LOCK_UNAVAILABLE"
            ) as error,
            instance.heartbeat_instance(tmp_path),
        ):
            pytest.fail("Unsafe owner entered")
        assert CANARY not in str(error.value)
    with instance.heartbeat_instance(tmp_path):
        pass


@pytest.fixture
def local_service(tmp_path, monkeypatch):
    layout = make_layout(tmp_path)
    layout.state_dir.mkdir(parents=True)
    layout.log_dir.mkdir(parents=True)
    state = StateStore(layout.state_dir)
    state.save(
        AgentState(
            device_uid="synthetic-uid",
            device_id="synthetic-device",
            server_url="https://lab.invalid/api/v1",
        )
    )
    credentials = FileCredentialStore(layout.state_dir)
    credentials.save_device_credential(CANARY)
    monkeypatch.setattr(service, "ensure_windows_state_layout", lambda: layout)
    checked, events, configs = [], [], []
    monkeypatch.setattr(service, "verify_service_directory", checked.append)
    monkeypatch.setattr(service, "default_credential_store", lambda _: credentials)

    class FakeRuntime:
        def __init__(self, **kwargs):
            configs.append(kwargs)

        def run(self):
            events.append("run")

    monkeypatch.setattr(service, "AgentServiceRuntime", FakeRuntime)
    return layout, state, credentials, checked, events, configs


def test_service_readiness_after_acl_and_credential_preflight(local_service):
    layout, state, credentials, checked, events, configs = local_service
    before = state.path.read_bytes(), credentials.path.read_bytes()
    service.run_service_runtime(on_ready=lambda: events.append("ready"))
    assert events == ["ready", "run"]
    assert checked[:2] == [layout.state_dir, layout.log_dir]
    assert state.path in checked
    assert configs[0]["config"].heartbeat_interval_seconds == 60
    assert configs[0]["state"].device_id == "synthetic-device"
    assert (state.path.read_bytes(), credentials.path.read_bytes()) == before


def test_stop_during_preflight_never_reports_running(local_service):
    *_, events, _configs = local_service
    stop = threading.Event()
    stop.set()
    service.run_service_runtime(
        stop_event=stop, on_ready=lambda: events.append("ready")
    )
    assert events == []


def test_dpapi_access_failure_stops_before_ready_without_secret(
    local_service, monkeypatch
):
    _, state, credentials, _, events, _ = local_service
    before = state.path.read_bytes(), credentials.path.read_bytes()

    def deny():
        raise OSError(CANARY)

    monkeypatch.setattr(credentials, "load_device_credential", deny)
    with pytest.raises(
        service.ServiceStartupError, match="AGENT_SERVICE_CREDENTIAL_UNAVAILABLE"
    ) as error:
        service.run_service_runtime(on_ready=lambda: events.append("ready"))
    assert CANARY not in str(error.value) and events == []
    assert (state.path.read_bytes(), credentials.path.read_bytes()) == before


def test_acl_failure_stops_before_credential_read(local_service, monkeypatch):
    def deny(path):
        raise RuntimeError(CANARY)

    monkeypatch.setattr(service, "verify_service_directory", deny)
    with pytest.raises(
        service.ServiceStartupError, match="AGENT_SERVICE_ACL_UNSAFE"
    ) as error:
        service.run_service_runtime()
    assert CANARY not in str(error.value)
    assert local_service[-2] == []


@pytest.mark.parametrize(
    "settings", [{"heartbeat_interval_seconds": n} for n in [5, 60, 300, 3600]]
)
def test_approved_service_interval(local_service, settings):
    layout, *_ = local_service
    (layout.state_dir / "service-config.json").write_text(json.dumps(settings))
    assert (
        service.service_config().heartbeat_interval_seconds
        == settings["heartbeat_interval_seconds"]
    )


@pytest.mark.parametrize(
    "settings",
    [{"heartbeat_interval_seconds": n} for n in [True, 0, 4, 3601, "60", 60.5]]
    + [{}, {"server_url": "http://unsafe.invalid"}, []],
)
def test_invalid_service_configuration_fails_closed(local_service, settings):
    layout, *_ = local_service
    (layout.state_dir / "service-config.json").write_text(json.dumps(settings))
    with pytest.raises(
        service.ServiceStartupError, match="AGENT_SERVICE_CONFIG_UNAVAILABLE"
    ):
        service.service_config()


@pytest.fixture
def scm(monkeypatch):
    changes, closed = [], []
    actual = {}

    def change(handle, level, value):
        changes.append((level, value))
        actual[level] = value

    native = SimpleNamespace(
        SC_MANAGER_CONNECT=1,
        SERVICE_CHANGE_CONFIG=2,
        SERVICE_QUERY_CONFIG=1,
        SERVICE_START=16,
        SC_ACTION_RESTART=1,
        SERVICE_CONFIG_FAILURE_ACTIONS=2,
        SERVICE_CONFIG_FAILURE_ACTIONS_FLAG=4,
        SERVICE_AUTO_START=2,
        OpenSCManager=lambda *args: "manager",
        OpenService=lambda *args: "service",
        ChangeServiceConfig2=change,
        QueryServiceConfig2=lambda handle, level: actual[level],
        CloseServiceHandle=closed.append,
    )
    monkeypatch.setitem(sys.modules, "win32service", native)
    return native, changes, closed


def test_recovery_configures_and_verifies_bounded_restart_only(scm):
    _, changes, closed = scm
    service.configure_failure_recovery()
    assert changes == [
        (
            2,
            {
                "ResetPeriod": 3600,
                "RebootMsg": "",
                "Command": "",
                "Actions": [(1, 60000), (1, 120000), (1, 300000)],
            },
        ),
        (4, True),
    ]
    assert closed == ["service", "manager"]


def test_recovery_readback_failure_is_not_success(scm):
    native, _, closed = scm
    native.QueryServiceConfig2 = lambda *args: {"ResetPeriod": 0, "Actions": []}
    with pytest.raises(RuntimeError, match="AGENT_SERVICE_RECOVERY_UNVERIFIED"):
        service.configure_failure_recovery()
    assert closed == ["service", "manager"]


def test_recovery_access_denied_closes_handles(scm):
    native, _, closed = scm

    def deny(*args):
        error = Exception(5, CANARY)
        raise error

    native.ChangeServiceConfig2 = deny
    with pytest.raises(RuntimeError, match="AGENT_SERVICE_ERROR WIN32 5") as error:
        service.configure_failure_recovery()
    assert CANARY not in str(error.value)
    assert closed == ["service", "manager"]


def test_install_is_automatic_localservice_noninteractive_and_configures_recovery(
    local_service, scm, monkeypatch
):
    layout = local_service[0]
    calls = []
    monkeypatch.setattr(service, "require_windows", lambda: None)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(layout.install_dir / "candidate.exe"))
    from lingaasys_agent import paths

    monkeypatch.setattr(paths, "windows_layout", lambda: layout)
    monkeypatch.setitem(
        sys.modules,
        "win32serviceutil",
        SimpleNamespace(InstallService=lambda **kwargs: calls.append(kwargs)),
    )
    assert service.install_service() == 0
    assert calls[0]["startType"] == 2
    assert calls[0]["userName"] == r"NT AUTHORITY\LocalService"
    assert calls[0]["bRunInteractive"] is False
    assert len(scm[1]) == 2


@pytest.fixture
def hosted(monkeypatch):
    logs = []

    class Framework:
        def __init__(self, args):
            self.statuses = []

        def ReportServiceStatus(self, status, **kwargs):
            self.statuses.append((status, kwargs))

    monkeypatch.setitem(
        sys.modules, "win32serviceutil", SimpleNamespace(ServiceFramework=Framework)
    )
    monkeypatch.setitem(
        sys.modules,
        "win32service",
        SimpleNamespace(
            SERVICE_START_PENDING=2,
            SERVICE_STOP_PENDING=3,
            SERVICE_RUNNING=4,
            SERVICE_STOPPED=1,
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "servicemanager",
        SimpleNamespace(LogInfoMsg=logs.append, LogErrorMsg=logs.append),
    )
    spec = importlib.util.spec_from_file_location(
        "phase2a_service_fixture", Path(service.__file__).with_name("win32_service.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, module.LingaaSys360AgentService([]), logs


def test_scm_start_run_stop_reports_ordered_states(hosted, monkeypatch):
    module, hosted_service, _ = hosted

    def run(stop_event, on_ready):
        on_ready()
        hosted_service.SvcStop()
        assert stop_event.is_set()

    monkeypatch.setattr(module, "run_service_runtime", run)
    hosted_service.SvcRun()
    assert [s for s, _ in hosted_service.statuses] == [2, 4, 3, 3]
    assert hosted_service.statuses[-1][1] == {}


@pytest.mark.parametrize(
    "failure",
    [
        RuntimeError(CANARY),
        service.ServiceStartupError(CANARY),
        instance.AgentInstanceError(CANARY),
        service.ServiceStartupError("[AGENT_SERVICE_CREDENTIAL_UNAVAILABLE]"),
    ],
)
def test_scm_failure_reports_nonzero_without_raw_exception(
    hosted, monkeypatch, failure
):
    module, hosted_service, logs = hosted

    def fail(**kwargs):
        raise failure

    monkeypatch.setattr(module, "run_service_runtime", fail)
    with pytest.raises(RuntimeError, match="AGENT_SERVICE_FAILED") as error:
        hosted_service.SvcRun()
    assert CANARY not in str(error.value)
    assert [s for s, _ in hosted_service.statuses] == [2]
    # Native pywin32 must see the exception to set its final nonzero STOPPED.

    assert CANARY not in " ".join(logs)


def test_unexpected_runtime_return_is_failure(hosted, monkeypatch):
    module, hosted_service, _ = hosted
    monkeypatch.setattr(
        module, "run_service_runtime", lambda **kwargs: kwargs["on_ready"]()
    )
    with pytest.raises(RuntimeError, match="AGENT_SERVICE_FAILED"):
        hosted_service.SvcRun()


def test_shutdown_signals_stop(hosted):
    _, hosted_service, _ = hosted
    hosted_service.SvcShutdown()
    assert hosted_service.stop_event.is_set()
    assert hosted_service.statuses[-1][0] == 3


def test_interrogation_never_invents_running_during_startup_or_stop(hosted):
    _, hosted_service, _ = hosted
    hosted_service.SvcInterrogate()
    assert hosted_service.statuses[-1][0] == 2
    hosted_service._ready()
    hosted_service.SvcInterrogate()
    assert hosted_service.statuses[-1][0] == 4
    hosted_service.SvcStop()
    hosted_service.SvcInterrogate()
    assert hosted_service.statuses[-1][0] == 3


def test_failed_event_logging_cannot_turn_service_failure_into_success(
    hosted, monkeypatch
):
    module, hosted_service, _ = hosted

    def fail(*args, **kwargs):
        raise OSError(CANARY)

    monkeypatch.setattr(module, "run_service_runtime", fail)
    monkeypatch.setattr(module.servicemanager, "LogErrorMsg", fail)
    with pytest.raises(RuntimeError, match="AGENT_SERVICE_FAILED") as error:
        hosted_service.SvcRun()
    assert CANARY not in str(error.value)
    assert error.value.__suppress_context__
