from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

from .backoff import retry_delay
from .config import AgentConfig
from .credentials import CredentialStore
from .diagnostics import safe_diagnostic
from .metadata import collect_metadata
from .state import AgentState
from .transport import AgentTransport, AuthenticationRejected, TransportError


class AgentNotEnrolled(RuntimeError):
    pass


@dataclass(frozen=True)
class HeartbeatResult:
    accepted: bool
    device_id: str
    connection_status: str


def send_heartbeat(
    *,
    config: AgentConfig,
    state: AgentState,
    credential_store: CredentialStore,
    transport: AgentTransport,
    service_status: str = "unknown",
) -> HeartbeatResult:
    if not state.device_uid or not state.device_id:
        raise AgentNotEnrolled("Device is not enrolled.")
    credential = credential_store.load_device_credential()
    if not credential:
        raise AgentNotEnrolled("Device credential is missing.")
    payload = collect_metadata(
        device_uid=state.device_uid,
        agent_version=config.agent_version,
        service_status=service_status,
    )
    response = transport.post_json("agent/heartbeat", payload, credential=credential)
    data = response.data.get("data")
    if (
        response.status_code != 200
        or not isinstance(data, dict)
        or data.get("device_id") != state.device_id
        or data.get("connection_status") != "online"
    ):
        raise TransportError(
            "Heartbeat response was invalid",
            retryable=False,
            code="AGENT_RESPONSE_INVALID",
            http_status=response.status_code,
        )
    return HeartbeatResult(
        accepted=True,
        device_id=data["device_id"],
        connection_status=data["connection_status"],
    )


class HeartbeatLoop:
    def __init__(
        self,
        *,
        config: AgentConfig,
        state: AgentState,
        credential_store: CredentialStore,
        transport: AgentTransport,
        logger: Callable[[str], None],
        sleeper: Callable[[float], None],
        jitter: Callable[[], float] = random.random,
    ):
        self.config = config
        self.state = state
        self.credential_store = credential_store
        self.transport = transport
        self.logger = logger
        self.sleeper = sleeper
        self.jitter = jitter
        self.backoff = 1.0
        self.authentication_rejected = False

    def run_once(self) -> bool:
        if self.authentication_rejected:
            return False
        try:
            send_heartbeat(
                config=self.config,
                state=self.state,
                credential_store=self.credential_store,
                transport=self.transport,
            )
            self.logger("Heartbeat accepted")
            self.backoff = 1.0
            return True
        except AuthenticationRejected:
            self.logger("Agent credential rejected; administrator attention required")
            self.authentication_rejected = True
            return False
        except TransportError as exc:
            self.logger(safe_diagnostic(exc))
            if not exc.retryable:
                self.sleeper(self.config.max_backoff_seconds)
                return False
            self.sleeper(
                retry_delay(self.backoff, self.config.max_backoff_seconds, self.jitter)
            )
            self.backoff = min(self.config.max_backoff_seconds, self.backoff * 2)
            return False

    def run_forever(self) -> None:
        while True:
            ok = self.run_once()
            if self.authentication_rejected:
                return
            if ok:
                self.sleeper(self.config.heartbeat_interval_seconds)
