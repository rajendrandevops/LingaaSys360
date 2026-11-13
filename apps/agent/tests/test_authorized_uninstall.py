from __future__ import annotations

from pathlib import Path

import pytest
from lingaasys_agent.__main__ import build_parser
from lingaasys_agent.credentials import FileCredentialStore
from lingaasys_agent.identity import persist_enrollment
from lingaasys_agent.state import StateStore
from lingaasys_agent.transport import HttpResponse, TransportError
from lingaasys_agent.uninstall import complete_authorized_removal
from lingaasys_agent.windows.service import remove_service


class GrantTransport:
    def __init__(self, authorized: bool = True):
        self.authorized = authorized
        self.calls = []

    def post_json(self, path, payload, *, credential=None):
        self.calls.append((path, payload, credential))
        return HttpResponse(
            200,
            {
                "data": {"authorized": True}
                if self.authorized
                else {"authorized": False}
            },
        )


def enrolled_endpoint(tmp_path: Path):
    state_store = StateStore(tmp_path)
    persist_enrollment(
        state_store,
        device_uid="stable-endpoint-uid",
        device_id="aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa",
        server_url="https://lingaasys.example/api/v1",
        agent_version="1.0.0",
    )
    credentials = FileCredentialStore(tmp_path)
    credentials.save_device_credential("endpoint-bound-device-credential")
    return state_store, credentials


def test_valid_grant_is_redeemed_before_service_and_local_removal(tmp_path):
    state, credentials = enrolled_endpoint(tmp_path)
    transport = GrantTransport()
    events = []

    def remove_service():
        events.append("service")
        assert state.load().enrolled
        assert (
            credentials.load_device_credential() == "endpoint-bound-device-credential"
        )

    complete_authorized_removal(
        authorization_code="one-time-removal-code-value",
        state_store=state,
        credential_store=credentials,
        transport=transport,
        remove_service=remove_service,
    )

    assert transport.calls == [
        (
            "agent/uninstall-authorizations/consume",
            {"authorization_code": "one-time-removal-code-value"},
            "endpoint-bound-device-credential",
        )
    ]
    assert events == ["service"]
    assert not state.load().enrolled
    assert credentials.load_device_credential() is None


def test_rejected_grant_never_removes_service_or_local_identity(tmp_path):
    state, credentials = enrolled_endpoint(tmp_path)
    transport = GrantTransport(authorized=False)
    removals = []

    with pytest.raises(
        TransportError, match="Removal authorization was rejected"
    ) as error:
        complete_authorized_removal(
            authorization_code="invalid-endpoint-code",
            state_store=state,
            credential_store=credentials,
            transport=transport,
            remove_service=lambda: removals.append(True),
        )

    assert "invalid-endpoint-code" not in str(error.value)
    assert removals == []
    assert state.load().enrolled
    assert credentials.load_device_credential() == "endpoint-bound-device-credential"


def test_service_removal_failure_preserves_local_identity_for_recovery(tmp_path):
    state, credentials = enrolled_endpoint(tmp_path)
    transport = GrantTransport()

    def fail_removal():
        raise OSError("service removal failed")

    with pytest.raises(OSError, match="service removal failed"):
        complete_authorized_removal(
            authorization_code="valid-but-consumed-grant",
            state_store=state,
            credential_store=credentials,
            transport=transport,
            remove_service=fail_removal,
        )

    assert state.load().enrolled
    assert credentials.load_device_credential() == "endpoint-bound-device-credential"


def test_cli_accepts_only_interactive_uninstall_command_and_blocks_direct_removal():
    assert build_parser().parse_args(["uninstall"]).command == "uninstall"
    with pytest.raises(RuntimeError, match="Direct service removal is disabled"):
        remove_service()
