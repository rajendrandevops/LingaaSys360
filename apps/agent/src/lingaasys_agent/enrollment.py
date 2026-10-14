from __future__ import annotations

from dataclasses import dataclass

from .config import AgentConfig
from .credentials import CredentialStore
from .identity import ensure_device_uid, persist_enrollment
from .metadata import collect_metadata
from .state import StateStore
from .transport import AgentTransport, TransportError


class AlreadyEnrolled(RuntimeError):
    pass


@dataclass(frozen=True)
class EnrollmentResult:
    device_uid: str
    device_id: str


def enroll(
    *,
    config: AgentConfig,
    token: str,
    state_store: StateStore,
    credential_store: CredentialStore,
    transport: AgentTransport,
) -> EnrollmentResult:
    config.validate()
    state = state_store.load()
    if state.enrolled and credential_store.load_device_credential():
        raise AlreadyEnrolled("Device already enrolled.")
    device_uid = ensure_device_uid(state_store)
    payload = collect_metadata(
        device_uid=device_uid, agent_version=config.agent_version
    )
    payload["enrollment_token"] = token
    response = transport.post_json("agent-enrollments/consume", payload)
    data = response.data.get("data")
    if not isinstance(data, dict):
        raise TransportError("Enrollment response was invalid", retryable=False)
    device_id = str(data.get("device_id") or "")
    credential = str(data.get("agent_credential") or "")
    if not device_id or not credential:
        raise TransportError(
            "Enrollment response did not include device credentials", retryable=False
        )
    credential_store.save_device_credential(credential)
    persist_enrollment(
        state_store,
        device_uid=device_uid,
        device_id=device_id,
        server_url=config.normalized_server_url(),
        agent_version=config.agent_version,
        allow_loopback_http=config.allow_loopback_http,
    )
    return EnrollmentResult(device_uid=device_uid, device_id=device_id)
