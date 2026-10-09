from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .config import AgentConfig
from .credentials import CredentialStore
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
) -> HeartbeatResult:
    if not state.device_uid or not state.device_id:
        raise AgentNotEnrolled("Device is not enrolled.")
    credential = credential_store.load_device_credential()
    if not credential:
        raise AgentNotEnrolled("Device credential is missing.")
    payload = collect_metadata(device_uid=state.device_uid, agent_version=config.agent_version)
    response = transport.post_json("agent/heartbeat", payload, credential=credential)
    data = response.data.get("data")
    if not isinstance(data, dict):
        raise TransportError("Heartbeat response was invalid", retryable=False)
    return HeartbeatResult(
        accepted=True,
        device_id=str(data.get("device_id") or state.device_id),
        connection_status=str(data.get("connection_status") or "online"),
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
    ):
        self.config = config
        self.state = state
        self.credential_store = credential_store
        self.transport = transport
        self.logger = logger
        self.sleeper = sleeper
        self.backoff = 1.0

    def run_once(self) -> bool:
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
            self.sleeper(min(self.config.max_backoff_seconds, self.backoff))
            self.backoff = min(self.config.max_backoff_seconds, self.backoff * 2)
            return False
        except TransportError as exc:
            self.logger(str(exc))
            if not exc.retryable:
                self.sleeper(min(self.config.max_backoff_seconds, self.backoff))
                return False
            self.sleeper(min(self.config.max_backoff_seconds, self.backoff))
            self.backoff = min(self.config.max_backoff_seconds, self.backoff * 2)
            return False

    def run_forever(self) -> None:
        while True:
            ok = self.run_once()
            if ok:
                self.sleeper(self.config.heartbeat_interval_seconds)
