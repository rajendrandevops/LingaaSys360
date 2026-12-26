"""Synthetic service state only: never inspect installed Agent state or SCM."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from lingaasys_agent.service_runtime import AgentServiceRuntime
from lingaasys_agent.state import AgentState
from lingaasys_agent.windows import service
from test_phase2a_service import local_service  # noqa: F401 -- pytest fixture
from test_windows_service_foundation import RuntimeTransport, enrolled_runtime


@pytest.mark.parametrize(
    "change",
    [
        {"device_uid": "different-synthetic-uid"},
        {"device_id": "bbbbbbbb-bbbb-4bbb-bbbb-bbbbbbbbbbbb"},
        {"server_url": "https://different.invalid/api/v1"},
        {"allow_loopback_http": True},
        {"device_id": None},
    ],
)
def test_running_service_refuses_identity_or_destination_change(tmp_path, change):
    transport = RuntimeTransport()
    runtime, waits, messages, state, credentials = enrolled_runtime(tmp_path, transport)
    runtime.state_store = state
    original_state = runtime.state
    state.save(replace(original_state, **change))
    before = state.path.read_bytes(), credentials.path.read_bytes()
    assert not runtime.run_once()
    assert transport.calls == 0
    assert runtime.state == original_state
    assert "AGENT_SERVICE_IDENTITY_CHANGED" in messages[-1]
    assert waits == [runtime.config.max_backoff_seconds]
    assert (state.path.read_bytes(), credentials.path.read_bytes()) == before


def test_same_identity_credential_recovery_still_works(tmp_path):
    transport = RuntimeTransport()
    runtime, _, _, state, credentials = enrolled_runtime(tmp_path, transport)
    runtime.state_store = state
    assert runtime.run_once()
    credentials.save_device_credential("synthetic-replacement")
    assert runtime.run_once()
    assert transport.calls == 2


def test_restored_original_state_recovers_without_reenrollment(tmp_path):
    transport = RuntimeTransport()
    runtime, _, _, state, _ = enrolled_runtime(tmp_path, transport)
    runtime.state_store = state
    original = state.load()
    state.save(replace(original, device_uid="different-synthetic-uid"))
    assert not runtime.run_once()
    state.save(original)
    assert runtime.run_once()
    assert transport.calls == 1


def test_waiting_service_binds_first_enrollment_then_refuses_rebinding(tmp_path):
    transport = RuntimeTransport()
    runtime, _, _, state, _ = enrolled_runtime(tmp_path, transport)
    original = state.load()
    state.save(AgentState())
    runtime = AgentServiceRuntime(
        config=runtime.config,
        state=state.load(),
        state_store=state,
        credential_store=runtime.credential_store,
        transport_factory=lambda: transport,
        logger=lambda _: None,
        sleeper=lambda _: None,
    )
    assert not runtime.run_once()
    state.save(original)
    assert runtime.run_once()
    state.save(replace(original, server_url="https://different.invalid/api/v1"))
    assert not runtime.run_once()
    assert transport.calls == 1


def test_nonidentity_metadata_update_does_not_pause_service(tmp_path):
    transport = RuntimeTransport()
    runtime, _, _, state, _ = enrolled_runtime(tmp_path, transport)
    runtime.state_store = state
    state.save(replace(state.load(), agent_version="synthetic-new-metadata"))
    assert runtime.run_once()


def test_transport_uses_the_runtime_snapshot_without_extra_state_reads(
    local_service,  # noqa: F811 -- fixture
    monkeypatch,
):
    _, _, _, _, _, _ = local_service
    observed = []

    class Runtime:
        def __init__(self, **kwargs):
            self.state = kwargs["state"]
            self.factory = kwargs["transport_factory"]
            self.store = kwargs["state_store"]

        def run(self):
            def no_reload():
                pytest.fail("Transport re-read state instead of using runtime snapshot")

            monkeypatch.setattr(self.store, "load", no_reload)
            self.factory()

    monkeypatch.setattr(service, "AgentServiceRuntime", Runtime)
    monkeypatch.setattr(
        service,
        "UrlLibTransport",
        lambda **kw: observed.append(kw) or SimpleNamespace(),
    )
    service.run_service_runtime()
    assert observed[0]["base_url"] == "https://lab.invalid/api/v1"
    assert observed[0]["allow_loopback_http"] is False
