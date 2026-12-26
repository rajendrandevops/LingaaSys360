"""Real enrollment/heartbeat code over ASGI; never uses real DPAPI or staging."""

import pytest
from agent_core_helpers import ApiAgentTransport, synthetic_metadata
from lingaasys_agent import enrollment, heartbeat
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import FileCredentialStore
from lingaasys_agent.setup_enrollment import APPROVED_API, enroll_and_probe
from lingaasys_agent.state import StateStore
from lingaasys_agent.transport import TransportError
from test_agent_protocol import create_enrollment_token


def test_setup_integration_uses_real_server_identity_without_install_success(
    authenticated, tmp_path, monkeypatch
):
    client, _, headers = authenticated
    monkeypatch.setattr(enrollment, "collect_metadata", synthetic_metadata)
    monkeypatch.setattr(heartbeat, "collect_metadata", synthetic_metadata)
    store, credentials = StateStore(tmp_path), FileCredentialStore(tmp_path)
    result = enroll_and_probe(
        config=AgentConfig(server_url=APPROVED_API, state_dir=tmp_path),
        authorization=create_enrollment_token(client, headers),
        state_store=store,
        credential_store=credentials,
        transport=ApiAgentTransport(client),
    )
    assert result["enrollment_receipt_status"] == "unassigned" and result["heartbeat_accepted"]
    assert result["installation_succeeded"] is False
    inventory = client.get("/api/v1/devices/directory", headers=headers).json()["data"]["items"]
    assert inventory[0]["id"] == result["device_id"] == store.load().device_id
    assert inventory[0]["employee_id"] is None and inventory[0]["connection_status"] == "online"
    with pytest.raises(ValueError, match="EXISTING_IDENTITY"):
        enroll_and_probe(
            config=AgentConfig(server_url=APPROVED_API, state_dir=tmp_path),
            authorization="A" * 43,
            state_store=store,
            credential_store=credentials,
            transport=ApiAgentTransport(client),
        )


def test_post_enrollment_outage_retains_state_for_review(authenticated, tmp_path, monkeypatch):
    client, _, headers = authenticated
    monkeypatch.setattr(enrollment, "collect_metadata", synthetic_metadata)
    monkeypatch.setattr(heartbeat, "collect_metadata", synthetic_metadata)
    inner = ApiAgentTransport(client)

    class Outage:
        def post_json(self, path, payload, **kwargs):
            if path == "agent/heartbeat":
                raise TransportError("SYNTHETIC OUTAGE")
            return inner.post_json(path, payload, **kwargs)

    store, credentials = StateStore(tmp_path), FileCredentialStore(tmp_path)
    with pytest.raises(TransportError):
        enroll_and_probe(
            config=AgentConfig(server_url=APPROVED_API, state_dir=tmp_path),
            authorization=create_enrollment_token(client, headers),
            state_store=store,
            credential_store=credentials,
            transport=Outage(),
        )
    assert store.load().enrolled and credentials.load_device_credential()
