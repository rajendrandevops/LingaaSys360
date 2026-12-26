"""Real ASGI/agent bridge for synthetic memory fixtures, never a live endpoint."""

from lingaasys_agent import enrollment, heartbeat
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import FileCredentialStore
from lingaasys_agent.state import StateStore
from lingaasys_agent.transport import AuthenticationRejected, HttpResponse, TransportError
from test_employee_agent_security import make_employee


class ApiAgentTransport:
    def __init__(self, client):
        self.client = client
        self.calls = []
        self.offline = False

    def post_json(self, path, payload, *, credential=None):
        self.calls.append(path)  # No credentials or request bodies retained.
        if self.offline:
            raise TransportError("Synthetic disconnected transport")
        headers = {"Authorization": "LingaaSys360-Agent " + credential} if credential else {}
        response = self.client.post("/api/v1/" + path, json=payload, headers=headers)
        if response.status_code in {401, 403}:
            raise AuthenticationRejected("Agent credential rejected")
        if response.status_code >= 400:
            raise TransportError(
                "Agent request rejected",
                retryable=response.status_code >= 500 or response.status_code == 429,
            )
        return HttpResponse(response.status_code, response.json())


def synthetic_metadata(*, device_uid, agent_version, service_status="unknown"):
    return {
        "device_uid": device_uid,
        "hostname": "Synthetic Core Endpoint",
        "operating_system": "Windows",
        "agent_version": agent_version,
        "os_version": "Synthetic OS",
        "architecture": "x64",
        "local_ip_addresses": ["192.0.2.42"],
        "inventory_status": "current",
        "service_status": service_status,
        "policy_sync_status": "not_supported",
        "queue_depth": 0,
        "diagnostic_codes": [],
    }


def core_fixture(authenticated, tmp_path, monkeypatch):
    client, sessions, headers = authenticated
    monkeypatch.setattr(enrollment, "collect_metadata", synthetic_metadata)
    monkeypatch.setattr(heartbeat, "collect_metadata", synthetic_metadata)
    department, employee = make_employee(client, headers, code="CORE-EMP-01")
    issued = client.post(
        f"/api/v1/employees/id/{employee['id']}/agent-enrollments", headers=headers
    )
    assert issued.status_code == 201
    config = AgentConfig(server_url="https://core-agent.test/api/v1", state_dir=tmp_path)
    state, credentials = StateStore(tmp_path), FileCredentialStore(tmp_path)
    transport = ApiAgentTransport(client)
    result = enrollment.enroll(
        config=config,
        token=issued.json()["data"]["enrollment_token"],
        state_store=state,
        credential_store=credentials,
        transport=transport,
    )
    return {
        "client": client,
        "sessions": sessions,
        "headers": headers,
        "department": department,
        "employee": employee,
        "config": config,
        "state": state,
        "credentials": credentials,
        "transport": transport,
        "device_id": result.device_id,
    }
