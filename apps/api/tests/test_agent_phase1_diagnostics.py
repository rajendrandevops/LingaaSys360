"""Real HTTP-status classification over an ASGI bridge, never a live connection."""

import io
import urllib.error
from urllib.parse import urlsplit

import pytest
from agent_core_helpers import core_fixture, synthetic_metadata
from lingaasys_agent import enrollment
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import FileCredentialStore
from lingaasys_agent.enrollment import enroll
from lingaasys_agent.heartbeat import HeartbeatLoop, send_heartbeat
from lingaasys_agent.state import AgentState, StateStore
from lingaasys_agent.transport import AuthenticationRejected, TransportError, UrlLibTransport
from sqlalchemy import func, select

from app.models.entities import Device

BASE = "https://172.16.49.59/api/v1"


class AsgiOpener:
    """Replace only the socket layer; use real urllib requests and FastAPI responses."""

    def __init__(self, client):
        self.client = client
        self.paths = []
        self.offline = False

    def open(self, request, timeout):
        path = urlsplit(request.full_url).path
        self.paths.append(path)  # No bodies, authorization or tokens retained.
        if self.offline:
            raise urllib.error.URLError(TimeoutError("Synthetic outage"))
        response = self.client.request(
            request.method,
            path,
            content=request.data,
            headers=dict(request.header_items()),
        )
        if response.status_code >= 300:
            raise urllib.error.HTTPError(
                request.full_url,
                response.status_code,
                "Withheld response details",
                {},
                io.BytesIO(response.content),
            )
        result = io.BytesIO(response.content)
        result.status = response.status_code
        return result


@pytest.fixture
def core(authenticated, tmp_path, monkeypatch):
    value = core_fixture(authenticated, tmp_path / "existing", monkeypatch)
    value["opener"] = AsgiOpener(value["client"])
    value["http"] = UrlLibTransport(base_url=BASE, agent_version="0.1.0")
    value["http"]._opener = value["opener"]
    return value


def issue(core):
    response = core["client"].post("/api/v1/agent-enrollments", headers=core["headers"])
    assert response.status_code == 201
    return response.json()["data"]["enrollment_token"]


@pytest.mark.parametrize("status", [400, 404, 409, 422])
def test_real_api_enrollment_errors_keep_identity_without_credential(
    core, tmp_path, monkeypatch, status
):
    store = StateStore(tmp_path / "candidate")
    uid = core["state"].load().device_uid if status == 409 else "phase1-synthetic-uid"
    store.save(AgentState(device_uid=uid))
    before = store.path.read_bytes()
    credentials = FileCredentialStore(store.state_dir)
    token = "invalid-synthetic-grant-" + "x" * 32 if status == 400 else issue(core)
    base = BASE if status != 404 else "https://172.16.49.59"
    transport = UrlLibTransport(base_url=base, agent_version="0.1.0")
    transport._opener = core["opener"]
    if status == 422:

        def invalid_metadata(**kwargs):
            return {**synthetic_metadata(**kwargs), "hostname": "x" * 256}

        monkeypatch.setattr(enrollment, "collect_metadata", invalid_metadata)
    with pytest.raises(TransportError) as error:
        enroll(
            config=AgentConfig(server_url=base, state_dir=store.state_dir),
            token=token,
            state_store=store,
            credential_store=credentials,
            transport=transport,
        )
    assert error.value.code == f"AGENT_HTTP_{status}"
    assert error.value.http_status == status and not error.value.retryable
    assert token not in str(error.value)
    assert store.path.read_bytes() == before
    assert credentials.load_device_credential() is None
    with core["sessions"]() as db:
        assert db.scalar(select(func.count()).select_from(Device)) == 1


def test_real_api_enrollment_receipt_heartbeat_outage_and_recovery(core, tmp_path):
    store = StateStore(tmp_path / "new-endpoint")
    config = AgentConfig(server_url=BASE, state_dir=store.state_dir)
    credentials = FileCredentialStore(store.state_dir)
    result = enroll(
        config=config,
        token=issue(core),
        state_store=store,
        credential_store=credentials,
        transport=core["http"],
    )
    messages, waits = [], []
    loop = HeartbeatLoop(
        config=config,
        state=store.load(),
        credential_store=credentials,
        transport=core["http"],
        logger=messages.append,
        sleeper=waits.append,
        jitter=lambda: 0,
    )
    assert loop.run_once()
    core["opener"].offline = True
    assert not loop.run_once() and waits
    assert "AGENT_TIMEOUT" in messages[-1]
    core["opener"].offline = False
    assert loop.run_once() and loop.run_once()
    assert store.load().device_id == result.device_id
    assert (
        core["opener"].paths
        == ["/api/v1/agent-enrollments/consume"] + ["/api/v1/agent/heartbeat"] * 4
    )
    with core["sessions"]() as db:
        assert db.scalar(select(func.count()).select_from(Device)) == 2


def test_real_api_wrong_uid_and_revoked_credential_are_http_401(core):
    secret = core["credentials"].load_device_credential()
    with pytest.raises(AuthenticationRejected) as wrong:
        core["http"].post_json(
            "agent/heartbeat",
            synthetic_metadata(device_uid="wrong-synthetic-uid", agent_version="0.1.0"),
            credential=secret,
        )
    assert wrong.value.http_status == 401 and wrong.value.code == "AGENT_HTTP_401"
    revoked = core["client"].post(
        f"/api/v1/devices/{core['device_id']}/agent-credential/revoke", headers=core["headers"]
    )
    assert revoked.status_code == 204
    with pytest.raises(AuthenticationRejected) as denied:
        send_heartbeat(
            config=core["config"],
            state=core["state"].load(),
            credential_store=core["credentials"],
            transport=core["http"],
        )
    assert denied.value.http_status == 401
    assert core["credentials"].load_device_credential() == secret
    with core["sessions"]() as db:
        assert db.scalar(select(func.count()).select_from(Device)) == 1
