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
    replace_existing: bool = False,
) -> EnrollmentResult:
    config.validate()
    state = state_store.load()
    if state.enrolled:
        if not replace_existing:
            raise AlreadyEnrolled("Device already enrolled.")
        if config.normalized_server_url() != state.server_url.rstrip("/"):
            raise TransportError(
                "Credential replacement requires the enrolled server", retryable=False
            )
    elif replace_existing:
        raise TransportError(
            "Credential replacement requires an enrolled identity", retryable=False
        )
    device_uid = ensure_device_uid(state_store)
    payload = collect_metadata(
        device_uid=device_uid, agent_version=config.agent_version
    )
    payload["enrollment_token"] = token
    response = transport.post_json("agent-enrollments/consume", payload)
    if response.status_code not in {200, 201}:
        raise TransportError(
            "Enrollment response status was invalid",
            retryable=False,
            code="AGENT_RESPONSE_INVALID",
            http_status=response.status_code,
        )
    data = response.data.get("data")
    if not isinstance(data, dict):
        raise TransportError(
            "Enrollment response was invalid",
            retryable=False,
            code="AGENT_RESPONSE_INVALID",
        )
    device_id = data.get("device_id")
    credential = data.get("agent_credential")
    if (
        not isinstance(device_id, str)
        or not device_id
        or not isinstance(credential, str)
        or not credential
        or data.get("device_uid", device_uid) != device_uid
        or (replace_existing and device_id != state.device_id)
    ):
        raise TransportError(
            "Enrollment response did not include device credentials",
            retryable=False,
            code="AGENT_RESPONSE_INVALID",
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
