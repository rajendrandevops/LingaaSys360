"""Actual agent functions and FastAPI routes; synthetic state and memory DB only."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from agent_core_helpers import core_fixture, synthetic_metadata
from lingaasys_agent import runtime as console_runtime
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.enrollment import AlreadyEnrolled, enroll
from lingaasys_agent.service_runtime import AgentServiceRuntime
from lingaasys_agent.transport import AuthenticationRejected, TransportError
from sqlalchemy import func, select

from app.core.security import hash_token
from app.domains.devices import service
from app.models.entities import AgentEnrollment, Device, DeviceAssignment


@pytest.fixture
def core(authenticated, tmp_path, monkeypatch):
    return core_fixture(authenticated, tmp_path, monkeypatch)


def runtime(core):
    return AgentServiceRuntime(
        config=core["config"],
        state=core["state"].load(),
        state_store=core["state"],
        credential_store=core["credentials"],
        transport_factory=lambda: core["transport"],
        logger=lambda _: None,
        sleeper=lambda _: None,
    )


def enroll_again(core, token, **kwargs):
    return enroll(
        config=core["config"],
        token=token,
        state_store=core["state"],
        credential_store=core["credentials"],
        transport=core["transport"],
        **kwargs,
    )


def replacement(core):
    response = core["client"].post(
        "/api/v1/agent-enrollments",
        headers=core["headers"],
        json={"replacement_device_id": core["device_id"]},
    )
    assert response.status_code == 201
    return response.json()["data"]["enrollment_token"]


def test_enrollment_heartbeat_and_reads_share_one_identity(core):
    assert runtime(core).run_once()
    directory = core["client"].get("/api/v1/devices/directory", headers=core["headers"])
    devices = core["client"].get(
        f"/api/v1/employees/id/{core['employee']['id']}/devices", headers=core["headers"]
    )
    assert directory.status_code == devices.status_code == 200
    item, assigned = directory.json()["data"]["items"][0], devices.json()["data"][0]
    assert item["id"] == assigned["id"] == core["device_id"]
    assert item["device_uid"] == assigned["device_uid"] == core["state"].load().device_uid
    assert item["connection_status"] == assigned["connection_status"] == "online"
    assert item["last_seen_at"] == assigned["last_seen_at"]
    assert item["employee_id"] == core["employee"]["id"]
    assert item["agent_health"] == "healthy"


def test_disconnect_reconnect_restart_and_missing_credentials_preserve_identity(core):
    service_runtime = runtime(core)
    core["transport"].offline = True
    assert not service_runtime.run_once()
    core["transport"].offline = False
    assert service_runtime.run_once()
    service_runtime.stop()
    assert not service_runtime.run_once()
    assert runtime(core).run_once()  # Fresh runtime object, not a native SCM restart.
    secret = core["credentials"].load_device_credential()
    core["credentials"].clear_device_credential()
    calls = len(core["transport"].calls)
    assert not runtime(core).run_once()
    assert len(core["transport"].calls) == calls
    assert core["state"].load().device_id == core["device_id"]
    core["credentials"].save_device_credential(secret)


def test_revoked_credential_replacement_keeps_device_assignment_and_history(core):
    service_runtime = runtime(core)
    assert service_runtime.run_once()
    old = core["credentials"].load_device_credential()
    assert (
        core["client"]
        .post(
            f"/api/v1/devices/{core['device_id']}/agent-credential/revoke", headers=core["headers"]
        )
        .status_code
        == 204
    )
    assert not service_runtime.run_once()
    calls = len(core["transport"].calls)
    assert not service_runtime.run_once() and len(core["transport"].calls) == calls
    token = replacement(core)
    with pytest.raises(AlreadyEnrolled):
        enroll_again(core, token)
    result = enroll_again(core, token, replace_existing=True)
    assert result.device_id == core["device_id"]
    assert core["credentials"].load_device_credential() != old
    assert service_runtime.run_once()  # Running loop observes the rotated local credential.
    with pytest.raises(AuthenticationRejected):
        core["transport"].post_json(
            "agent/heartbeat",
            synthetic_metadata(device_uid=core["state"].load().device_uid, agent_version="0.1.0"),
            credential=old,
        )
    with core["sessions"]() as db:
        assert db.scalar(select(func.count()).select_from(Device)) == 1
        assert db.scalar(select(func.count()).select_from(DeviceAssignment)) == 1
        assert db.scalar(select(DeviceAssignment)).employee_id == UUID(core["employee"]["id"])


def test_expired_replacement_token_cannot_overwrite_local_credential(core):
    token = replacement(core)
    old = core["credentials"].load_device_credential()
    with core["sessions"]() as db:
        grant = db.scalar(
            select(AgentEnrollment).where(AgentEnrollment.token_hash == hash_token(token))
        )
        grant.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        db.commit()
    with pytest.raises(TransportError):
        enroll_again(core, token, replace_existing=True)
    assert core["credentials"].load_device_credential() == old
    assert core["state"].load().device_id == core["device_id"]


def test_ordinary_enrollment_token_cannot_replace_an_existing_identity(core):
    issued = core["client"].post("/api/v1/agent-enrollments", headers=core["headers"])
    assert issued.status_code == 201
    old = core["credentials"].load_device_credential()
    with pytest.raises(TransportError):
        enroll_again(core, issued.json()["data"]["enrollment_token"], replace_existing=True)
    assert core["credentials"].load_device_credential() == old


def test_both_reads_derive_offline_without_changing_heartbeat(core, monkeypatch):
    assert runtime(core).run_once()
    with core["sessions"]() as db:
        last_seen = db.get(Device, UUID(core["device_id"])).last_seen_at

    class FutureClock:
        @staticmethod
        def now(tz=None):
            return datetime.now(tz or UTC) + timedelta(days=1)

    monkeypatch.setattr(service, "datetime", FutureClock)
    directory = (
        core["client"].get("/api/v1/devices/directory", headers=core["headers"]).json()["data"]
    )
    assigned = (
        core["client"]
        .get(f"/api/v1/employees/id/{core['employee']['id']}/devices", headers=core["headers"])
        .json()["data"]
    )
    assert (
        directory["items"][0]["connection_status"] == assigned[0]["connection_status"] == "offline"
    )
    with core["sessions"]() as db:
        assert db.get(Device, UUID(core["device_id"])).last_seen_at == last_seen


def test_console_replacement_uses_persisted_server_and_actual_authorization(core, monkeypatch):
    token = replacement(core)
    monkeypatch.setattr(console_runtime, "default_credential_store", lambda _: core["credentials"])

    def transport(**kwargs):
        assert kwargs["base_url"] == core["state"].load().server_url
        return core["transport"]

    monkeypatch.setattr(console_runtime, "UrlLibTransport", transport)
    assert (
        console_runtime.enroll_console(
            config=AgentConfig(state_dir=core["config"].state_dir),
            token=token,
            replace_existing=True,
            logger=lambda _: None,
        )
        == 0
    )
    assert core["state"].load().device_id == core["device_id"]


def test_authorized_replacement_recovers_a_missing_credential(core):
    identity = core["state"].load().device_uid
    core["credentials"].clear_device_credential()
    assert not runtime(core).run_once()
    result = enroll_again(core, replacement(core), replace_existing=True)
    assert result.device_id == core["device_id"]
    assert core["state"].load().device_uid == identity
    assert runtime(core).run_once()
