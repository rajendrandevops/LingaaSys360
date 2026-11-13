"""Real entrypoint routing without native SCM, endpoint I/O or import leaks."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, call

import pytest
from lingaasys_agent import __main__ as entrypoint
from lingaasys_agent import credentials, state, transport, uninstall, windows
from lingaasys_agent.windows import service


def forbidden(*args, **kwargs):
    raise AssertionError("Entrypoint test escaped its routing boundary")


@pytest.fixture
def routing(tmp_path):
    """Keep fakes alive through main(), restoring modules and package attributes."""
    names = (
        "servicemanager",
        "win32event",
        "win32service",
        "win32serviceutil",
        "lingaasys_agent.windows.win32_service",
    )
    missing = object()
    originals = {name: sys.modules.get(name, missing) for name in names}
    original_attribute = getattr(windows, "win32_service", missing)
    with pytest.MonkeyPatch.context() as patch:
        manager = ModuleType("servicemanager")
        calls = Mock()
        for name in ("Initialize", "PrepareToHostSingle", "StartServiceCtrlDispatcher"):
            method = Mock()
            setattr(manager, name, method)
            calls.attach_mock(method, name)
        patch.setitem(sys.modules, "servicemanager", manager)

        class FakeServiceFramework:
            """Subclassable base with no Windows implementation."""

        for name in ("win32event", "win32service", "win32serviceutil"):
            module = ModuleType(name)
            module.ServiceFramework = FakeServiceFramework
            for operation in (
                "InstallService",
                "StartService",
                "StopService",
                "RemoveService",
                "QueryServiceStatus",
                "WaitForServiceStatus",
                "CreateEvent",
                "SetEvent",
            ):
                setattr(module, operation, Mock(side_effect=forbidden))
            patch.setitem(sys.modules, name, module)

        # Load the real class source privately; never delete/reload cached modules.
        name = "lingaasys_agent.windows.win32_service"
        spec = importlib.util.spec_from_file_location(
            name, Path(entrypoint.__file__).parent / "windows/win32_service.py"
        )
        hosted = importlib.util.module_from_spec(spec)
        patch.setitem(sys.modules, name, hosted)
        patch.setattr(windows, "win32_service", hosted, raising=False)
        spec.loader.exec_module(hosted)
        assert issubclass(hosted.LingaaSys360AgentService, FakeServiceFramework)

        run, enroll, dispatch = (Mock(side_effect=forbidden) for _ in range(3))
        patch.setattr(entrypoint, "run_console", run)
        patch.setattr(entrypoint, "enroll_console", enroll)
        patch.setattr(service, "service_main", dispatch)
        for operation in (
            "install_service",
            "start_service",
            "stop_service",
            "restart_service",
            "service_status",
            "remove_service",
            "run_service_runtime",
            "require_administrator",
        ):
            patch.setattr(service, operation, Mock(side_effect=forbidden))
        # Unexpected uninstall continuation fails before local or external I/O.
        for module, symbol in (
            (state, "StateStore"),
            (credentials, "default_credential_store"),
            (transport, "UrlLibTransport"),
            (uninstall, "complete_authorized_removal"),
        ):
            patch.setattr(module, symbol, Mock(side_effect=forbidden))
        patch.setattr("builtins.input", forbidden)
        patch.setattr(entrypoint.getpass, "getpass", forbidden)
        patch.setattr(entrypoint.platform, "system", lambda: "Windows")
        patch.setattr(sys, "argv", ["LingaaSys360Agent.exe"])
        patch.setattr(sys, "frozen", False, raising=False)
        yield SimpleNamespace(
            manager=manager,
            calls=calls,
            hosted=hosted,
            run=run,
            enroll=enroll,
            dispatch=dispatch,
            state_store=state.StateStore,
            admin=service.require_administrator,
            options=[
                "--state-dir",
                str(tmp_path),
                "--development-loopback-http",
                "--server-url",
                "http://localhost:8000",
            ],
        )
    for name, original in originals.items():
        assert sys.modules.get(name, missing) is original
    assert getattr(windows, "win32_service", missing) is original_attribute


def test_main_returns_zero_for_frozen_no_arg_scm_path(routing, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True)
    assert entrypoint.main() == 0
    assert routing.calls.mock_calls == [
        call.Initialize(),
        call.PrepareToHostSingle(routing.hosted.LingaaSys360AgentService),
        call.StartServiceCtrlDispatcher(),
    ]
    routing.run.assert_not_called()
    routing.enroll.assert_not_called()
    routing.dispatch.assert_not_called()


@pytest.mark.parametrize("frozen", [False, True, None])
def test_explicit_cli_bypasses_scm_with_no_process_arguments(
    routing, monkeypatch, frozen
):
    if frozen is None:
        monkeypatch.delattr(sys, "frozen")
    else:
        monkeypatch.setattr(sys, "frozen", frozen)
    routing.run.side_effect = None
    routing.run.return_value = 17
    assert entrypoint.main([*routing.options, "run", "--once"]) == 17
    routing.run.assert_called_once()
    assert routing.run.call_args.kwargs["once"] is True
    config = routing.run.call_args.kwargs["config"]
    assert config.allow_loopback_http is True
    assert config.server_url == "http://localhost:8000"
    assert routing.calls.mock_calls == []


def test_frozen_process_with_cli_arguments_uses_parser(routing, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True)
    monkeypatch.setattr(sys, "argv", ["agent.exe", *routing.options, "run", "--once"])
    routing.run.side_effect = None
    routing.run.return_value = 0
    assert entrypoint.main() == 0
    routing.run.assert_called_once()
    assert routing.calls.mock_calls == []


@pytest.mark.parametrize(
    "explicit_empty,platform", [(False, "Linux"), (True, "Windows")]
)
def test_missing_cli_command_never_starts_dispatcher(
    routing, monkeypatch, explicit_empty, platform
):
    monkeypatch.setattr(sys, "frozen", True)
    monkeypatch.setattr(entrypoint.platform, "system", lambda: platform)
    with pytest.raises(SystemExit) as error:
        entrypoint.main([] if explicit_empty else None)
    assert error.value.code == 2
    assert routing.calls.mock_calls == []


def test_global_options_after_subcommand_fail_without_dispatch(routing):
    with pytest.raises(SystemExit) as error:
        entrypoint.main(["run", *routing.options])
    assert error.value.code == 2
    routing.run.assert_not_called()
    assert routing.calls.mock_calls == []


@pytest.mark.parametrize(
    "action", ["install", "start", "stop", "restart", "status", "remove", "run"]
)
def test_service_command_routes_to_mocked_service_main(routing, action):
    routing.dispatch.side_effect = None
    routing.dispatch.return_value = 17
    assert entrypoint.main([*routing.options, "service", action]) == 17
    routing.dispatch.assert_called_once_with([action])
    assert routing.calls.mock_calls == []


def test_service_runtime_error_returns_failure(routing, capsys):
    routing.dispatch.side_effect = RuntimeError("Fixture service unavailable")
    assert entrypoint.main(["service", "start"]) == 2
    routing.dispatch.assert_called_once_with(["start"])
    assert "Fixture service unavailable" in capsys.readouterr().out


def test_enroll_routes_to_entrypoint_binding(routing):
    routing.enroll.side_effect = None
    routing.enroll.return_value = 17
    assert (
        entrypoint.main([*routing.options, "enroll", "--token", "fixture-token"]) == 17
    )
    routing.enroll.assert_called_once()
    assert routing.enroll.call_args.kwargs["token"] == "fixture-token"
    assert routing.calls.mock_calls == []


def test_uninstall_denies_before_state_network_or_removal(routing, capsys):
    routing.admin.side_effect = RuntimeError("Fixture not elevated")
    assert entrypoint.main([*routing.options, "uninstall"]) == 2
    routing.admin.assert_called_once_with()
    routing.state_store.assert_not_called()
    assert "Fixture not elevated" in capsys.readouterr().out
