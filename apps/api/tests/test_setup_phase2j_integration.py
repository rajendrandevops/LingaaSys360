"""Actual enroll contract on synthetic ASGI/memory DB, no native installer."""

import sqlite3
from uuid import uuid4

import pytest
from agent_core_helpers import ApiAgentTransport, synthetic_metadata
from lingaasys_agent import enrollment
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import FileCredentialStore
from lingaasys_agent.setup_enrollment import APPROVED_API
from lingaasys_agent.setup_installation import (
    ExistingEnrollmentStep,
    InstallJournal,
    InstallRequest,
    run_installation,
)
from lingaasys_agent.state import StateStore
from test_agent_protocol import create_enrollment_token


def test_real_enrollment_retained_when_service_configuration_fails(
    authenticated, tmp_path, monkeypatch
):
    client, _, headers = authenticated
    monkeypatch.setattr(enrollment, "collect_metadata", synthetic_metadata)
    state, credentials = StateStore(tmp_path), FileCredentialStore(tmp_path)
    adapter = ExistingEnrollmentStep(
        config=AgentConfig(server_url=APPROVED_API, state_dir=tmp_path),
        state_store=state,
        credential_store=credentials,
        transport=ApiAgentTransport(client),
    )
    token = create_enrollment_token(client, headers)
    request = InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API)

    class SyntheticNativeOperations:
        def preflight(self, request):
            pass

        def install_msi(self, request):
            return 0

        def enroll(self, request, authorization):
            return adapter.enroll(request, authorization)

        def configure_service(self, request):
            raise RuntimeError("SYNTHETIC_SCM_FAILURE")

    db = sqlite3.connect(":memory:", isolation_level=None)
    journal = InstallJournal(db)
    operations = SyntheticNativeOperations()
    result = run_installation(
        request=request, authorization=token, journal=journal, operations=operations
    )
    assert result.state == "recovery_required" and not result.installation_succeeded
    identity, credential = state.load(), credentials.load_device_credential()
    assert identity.enrolled and credential
    items = client.get("/api/v1/devices/directory", headers=headers).json()["data"]["items"]
    assert len(items) == 1 and items[0]["id"] == identity.device_id
    assert items[0]["employee_id"] is None
    assert journal.state(request) == "recovery_required"
    again = run_installation(
        request=request, authorization=token, journal=journal, operations=operations
    )
    assert again.code == "SETUP_ATTEMPT_REQUIRES_REVIEW"
    with pytest.raises(ValueError, match="EXISTING_IDENTITY"):
        adapter.enroll(request, token)
    assert state.load() == identity and credentials.load_device_credential() == credential
    assert token not in repr(journal.db.execute("SELECT * FROM install_event").fetchall())
    db.close()


def test_existing_partial_uid_refuses_enrollment_before_transport(tmp_path):
    from lingaasys_agent.state import AgentState

    state = StateStore(tmp_path)
    state.save(AgentState(device_uid="synthetic-partial"))
    adapter = ExistingEnrollmentStep(
        config=AgentConfig(server_url=APPROVED_API, state_dir=tmp_path),
        state_store=state,
        credential_store=FileCredentialStore(tmp_path),
        transport=None,
    )
    with pytest.raises(ValueError, match="EXISTING_IDENTITY"):
        adapter.enroll(InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API), "X" * 40)
