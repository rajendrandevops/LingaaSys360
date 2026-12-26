from __future__ import annotations

import logging
import socket
from pathlib import Path
from uuid import UUID

import pytest
from lingaasys_agent.config import DEFAULT_HEARTBEAT_INTERVAL_SECONDS, AgentConfig
from lingaasys_agent.credentials import FileCredentialStore
from lingaasys_agent.enrollment import AlreadyEnrolled, enroll
from lingaasys_agent.heartbeat import HeartbeatLoop, send_heartbeat
from lingaasys_agent.identity import ensure_device_uid
from lingaasys_agent.state import StateStore
from lingaasys_agent.transport import (
    AuthenticationRejected,
    HttpResponse,
    TransportError,
)


class FakeTransport:
    def __init__(self, responses=None, failures=None):
        self.calls = []
        self.responses = list(responses or [])
        self.failures = list(failures or [])

    def post_json(self, path, payload, *, credential=None):
        self.calls.append({"path": path, "payload": payload, "credential": credential})
        if self.failures:
            failure = self.failures.pop(0)
            if failure is not None:
                raise failure
        if self.responses:
            return self.responses.pop(0)
        return HttpResponse(
            200,
            {
                "data": {
                    "device_id": "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa",
                    "agent_credential": "device-secret-credential",
                    "connection_status": "online",
                }
            },
        )


def make_config(tmp_path: Path, interval=DEFAULT_HEARTBEAT_INTERVAL_SECONDS):
    return AgentConfig(
        server_url="http://127.0.0.1:8000/api/v1",
        allow_loopback_http=True,
        state_dir=tmp_path,
        heartbeat_interval_seconds=interval,
        request_timeout_seconds=0.1,
        max_backoff_seconds=8,
    )


def test_first_run_creates_persistent_device_uid(tmp_path):
    store = StateStore(tmp_path)
    uid = ensure_device_uid(store)
    UUID(uid)
    assert store.load().device_uid == uid


def test_second_run_reuses_same_device_uid(tmp_path):
    store = StateStore(tmp_path)
    first = ensure_device_uid(store)
    second = ensure_device_uid(store)
    assert second == first


def test_identity_is_not_derived_from_hostname_ip_or_mac(tmp_path, monkeypatch):
    monkeypatch.setattr(socket, "gethostname", lambda: "known-host")
    uid = ensure_device_uid(StateStore(tmp_path))
    assert uid != "known-host"
    assert "known-host" not in uid


def test_enrollment_request_contains_expected_metadata(tmp_path):
    config = make_config(tmp_path)
    store = StateStore(tmp_path)
    credentials = FileCredentialStore(tmp_path)
    transport = FakeTransport()

    result = enroll(
        config=config,
        token="one-time-token",
        state_store=store,
        credential_store=credentials,
        transport=transport,
    )

    call = transport.calls[0]
    assert call["path"] == "agent-enrollments/consume"
    assert call["payload"]["enrollment_token"] == "one-time-token"
    assert call["payload"]["device_uid"] == result.device_uid
    assert call["payload"]["hostname"]
    assert call["payload"]["operating_system"]
    assert call["payload"]["agent_version"] == config.agent_version


def test_successful_enrollment_stores_device_id_and_credential(tmp_path):
    config = make_config(tmp_path)
    store = StateStore(tmp_path)
    credentials = FileCredentialStore(tmp_path)
    transport = FakeTransport()

    result = enroll(
        config=config,
        token="one-time-token",
        state_store=store,
        credential_store=credentials,
        transport=transport,
    )

    state = store.load()
    assert state.device_id == result.device_id
    assert state.server_url == config.normalized_server_url()
    assert credentials.load_device_credential() == "device-secret-credential"


def test_raw_enrollment_token_and_employee_identity_are_not_persisted(tmp_path):
    config = make_config(tmp_path)
    store = StateStore(tmp_path)
    credentials = FileCredentialStore(tmp_path)
    enroll(
        config=config,
        token="sensitive-enrollment-token",
        state_store=store,
        credential_store=credentials,
        transport=FakeTransport(),
    )

    combined = " ".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    assert "sensitive-enrollment-token" not in combined
    assert "employee" not in combined.lower()
    assert "department" not in combined.lower()


def test_already_enrolled_device_does_not_enroll_again(tmp_path):
    config = make_config(tmp_path)
    store = StateStore(tmp_path)
    credentials = FileCredentialStore(tmp_path)
    enroll(
        config=config,
        token="first-token",
        state_store=store,
        credential_store=credentials,
        transport=FakeTransport(),
    )
    transport = FakeTransport()

    with pytest.raises(AlreadyEnrolled):
        enroll(
            config=config,
            token="second-token",
            state_store=store,
            credential_store=credentials,
            transport=transport,
        )
    assert transport.calls == []


def enrolled_state(tmp_path):
    config = make_config(tmp_path)
    store = StateStore(tmp_path)
    credentials = FileCredentialStore(tmp_path)
    enroll(
        config=config,
        token="first-token",
        state_store=store,
        credential_store=credentials,
        transport=FakeTransport(),
    )
    return config, store.load(), credentials


def test_heartbeat_uses_device_credential_and_uid(tmp_path):
    config, state, credentials = enrolled_state(tmp_path)
    transport = FakeTransport()

    send_heartbeat(
        config=config,
        state=state,
        credential_store=credentials,
        transport=transport,
    )

    call = transport.calls[0]
    assert call["path"] == "agent/heartbeat"
    assert call["credential"] == "device-secret-credential"
    assert call["payload"]["device_uid"] == state.device_uid


def test_heartbeat_does_not_send_assignment_or_authoritative_status(tmp_path):
    config, state, credentials = enrolled_state(tmp_path)
    transport = FakeTransport()
    send_heartbeat(
        config=config,
        state=state,
        credential_store=credentials,
        transport=transport,
    )
    payload = transport.calls[0]["payload"]
    forbidden = {
        "employee_id",
        "employee_code",
        "employee_email",
        "department",
        "department_id",
        "connection_status",
        "last_seen",
        "last_seen_at",
    }
    assert forbidden.isdisjoint(payload)


def test_heartbeat_reports_unknown_for_unavailable_measurements(tmp_path):
    """Heartbeat should report 'unknown'/'not_supported' for genuinely unavailable metrics."""
    config, state, credentials = enrolled_state(tmp_path)
    transport = FakeTransport()
    send_heartbeat(
        config=config,
        state=state,
        credential_store=credentials,
        transport=transport,
    )
    payload = transport.calls[0]["payload"]
    assert payload["service_status"] == "unknown"
    assert payload["policy_sync_status"] == "not_supported"
    assert payload["queue_depth"] == 0
    # diagnostic_codes may be empty or contain inventory_unavailable depending on psutil
    assert isinstance(payload["diagnostic_codes"], list)


def test_default_heartbeat_interval_is_60_seconds():
    assert DEFAULT_HEARTBEAT_INTERVAL_SECONDS == 60
    assert AgentConfig().heartbeat_interval_seconds == 60


def test_temporary_server_failure_triggers_bounded_retry_backoff(tmp_path):
    config, state, credentials = enrolled_state(tmp_path)
    sleeps = []
    messages = []
    loop = HeartbeatLoop(
        config=config,
        state=state,
        credential_store=credentials,
        transport=FakeTransport(
            failures=[TransportError("Server unavailable; retrying")]
        ),
        logger=messages.append,
        sleeper=sleeps.append,
        jitter=lambda: 0.5,
    )

    assert loop.run_once() is False
    assert sleeps == [1.0]
    assert loop.backoff == 2.0
    assert len(messages) == 1
    assert messages[0].startswith("[AGENT_TRANSPORT_ERROR]")


def test_retry_is_bounded_and_does_not_busy_loop(tmp_path):
    config, state, credentials = enrolled_state(tmp_path)
    sleeps = []
    failures = [TransportError("temporary") for _ in range(10)]
    loop = HeartbeatLoop(
        config=config,
        state=state,
        credential_store=credentials,
        transport=FakeTransport(failures=failures),
        logger=lambda message: None,
        sleeper=sleeps.append,
        jitter=lambda: 0.5,
    )
    for _ in range(10):
        loop.run_once()
    assert sleeps[0] == 1.0
    assert max(sleeps) <= config.max_backoff_seconds
    assert all(delay > 0 for delay in sleeps)


def test_successful_reconnect_resumes_heartbeat(tmp_path):
    config, state, credentials = enrolled_state(tmp_path)
    sleeps = []
    messages = []
    loop = HeartbeatLoop(
        config=config,
        state=state,
        credential_store=credentials,
        transport=FakeTransport(failures=[TransportError("temporary"), None]),
        logger=messages.append,
        sleeper=sleeps.append,
        jitter=lambda: 0.5,
    )
    assert loop.run_once() is False
    assert loop.run_once() is True
    assert "Heartbeat accepted" in messages
    assert loop.backoff == 1.0


def test_credential_failure_is_safe_and_identity_remains(tmp_path):
    config, state, credentials = enrolled_state(tmp_path)
    sleeps = []
    loop = HeartbeatLoop(
        config=config,
        state=state,
        credential_store=credentials,
        transport=FakeTransport(failures=[AuthenticationRejected("bad credential")]),
        logger=lambda message: None,
        sleeper=sleeps.append,
    )
    assert loop.run_once() is False
    assert StateStore(tmp_path).load().device_uid == state.device_uid
    assert credentials.load_device_credential() == "device-secret-credential"


def test_logs_do_not_contain_raw_enrollment_or_device_credential(tmp_path, caplog):
    caplog.set_level(logging.INFO)
    config = make_config(tmp_path)
    store = StateStore(tmp_path)
    credentials = FileCredentialStore(tmp_path)
    enroll(
        config=config,
        token="raw-enrollment-token",
        state_store=store,
        credential_store=credentials,
        transport=FakeTransport(),
    )
    logged = caplog.text
    assert "raw-enrollment-token" not in logged
    assert "device-secret-credential" not in logged


def test_temporary_state_runs_on_non_windows_environment(tmp_path):
    _config, state, credentials = enrolled_state(tmp_path)
    assert state.enrolled
    assert credentials.load_device_credential()


def test_shared_protocol_not_blocked_by_windows_only_logic(tmp_path):
    config, state, credentials = enrolled_state(tmp_path)
    transport = FakeTransport()
    send_heartbeat(
        config=config,
        state=state,
        credential_store=credentials,
        transport=transport,
    )
    payload = transport.calls[0]["payload"]
    assert "operating_system" in payload
    assert "architecture" in payload
    assert not any(key.startswith("windows_") for key in payload)
