"""Receipt identity and console failure regressions; synthetic local state only."""

import pytest
from lingaasys_agent import __main__ as entrypoint
from lingaasys_agent import enrollment, heartbeat, runtime
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.transport import HttpResponse, TransportError
from test_authorized_uninstall import enrolled_endpoint

DEVICE = "aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa"


@pytest.mark.parametrize(
    "status,data",
    [
        (200, {}),
        (
            200,
            {
                "device_id": "bbbbbbbb-bbbb-4bbb-bbbb-bbbbbbbbbbbb",
                "connection_status": "online",
            },
        ),
        (200, {"device_id": DEVICE}),
        (200, {"device_id": DEVICE, "connection_status": None}),
        (200, {"device_id": DEVICE, "connection_status": "offline"}),
        (500, {"device_id": DEVICE, "connection_status": "online"}),
    ],
)
def test_invalid_heartbeat_receipt_is_not_accepted(tmp_path, monkeypatch, status, data):
    state, credentials = enrolled_endpoint(tmp_path)
    monkeypatch.setattr(heartbeat, "collect_metadata", lambda **kwargs: {})

    class Transport:
        def post_json(self, *args, **kwargs):
            return HttpResponse(status, {"data": data})

    with pytest.raises(TransportError) as error:
        heartbeat.send_heartbeat(
            config=AgentConfig(state_dir=tmp_path),
            state=state.load(),
            credential_store=credentials,
            transport=Transport(),
        )
    assert error.value.retryable is False
    assert state.load().device_id == DEVICE and credentials.load_device_credential()


def test_failed_console_once_is_a_nonzero_result(tmp_path, monkeypatch):
    state, credentials = enrolled_endpoint(tmp_path)
    monkeypatch.setattr(runtime, "default_credential_store", lambda _: credentials)
    monkeypatch.setattr(heartbeat, "collect_metadata", lambda **kwargs: {})

    class Unavailable:
        def post_json(self, *args, **kwargs):
            raise TransportError("Synthetic connection unavailable")

    monkeypatch.setattr(runtime, "UrlLibTransport", lambda **kwargs: Unavailable())
    monkeypatch.setattr(runtime.time, "sleep", lambda _: None)
    assert (
        runtime.run_console(
            config=AgentConfig(state_dir=tmp_path), once=True, logger=lambda _: None
        )
        != 0
    )
    assert state.load().enrolled and credentials.load_device_credential()


def test_replacement_refuses_another_server_before_sending_token(tmp_path):
    state, credentials = enrolled_endpoint(tmp_path)

    class NeverTransport:
        def post_json(self, *args, **kwargs):
            raise AssertionError("Replacement attempted an unexpected endpoint")

    config = AgentConfig(
        server_url="https://another.example/api/v1", state_dir=tmp_path
    )
    with pytest.raises(TransportError, match="enrolled server"):
        enrollment.enroll(
            config=config,
            token="synthetic-replacement",
            state_store=state,
            credential_store=credentials,
            transport=NeverTransport(),
            replace_existing=True,
        )
    assert state.load().device_id == DEVICE and credentials.load_device_credential()


def test_wrong_replacement_receipt_preserves_local_identity_and_credential(tmp_path):
    state, credentials = enrolled_endpoint(tmp_path)
    old = credentials.load_device_credential()

    class WrongDevice:
        def post_json(self, *args, **kwargs):
            return HttpResponse(
                201,
                {
                    "data": {
                        "device_id": "another-device",
                        "agent_credential": "synthetic-new",
                    }
                },
            )

    with pytest.raises(TransportError):
        enrollment.enroll(
            config=AgentConfig(server_url=state.load().server_url, state_dir=tmp_path),
            token="synthetic-replacement",
            state_store=state,
            credential_store=credentials,
            transport=WrongDevice(),
            replace_existing=True,
        )
    assert (
        state.load().device_id == DEVICE and credentials.load_device_credential() == old
    )


def test_replacement_cli_flag_is_explicit_and_not_the_default(monkeypatch):
    assert not entrypoint.build_parser().parse_args(["enroll"]).replace_credential
    calls = []
    monkeypatch.setattr(
        entrypoint, "enroll_console", lambda **kwargs: calls.append(kwargs) or 0
    )
    assert entrypoint.main(["enroll", "--replace-credential"]) == 0
    assert calls[0]["replace_existing"] is True and calls[0]["token"] is None
