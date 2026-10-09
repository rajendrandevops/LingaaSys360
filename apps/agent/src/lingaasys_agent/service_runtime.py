from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from .config import AgentConfig
from .credentials import CredentialStore
from .heartbeat import send_heartbeat
from .state import AgentState
from .transport import AgentTransport, AuthenticationRejected, TransportError


@dataclass(frozen=True)
class ServiceRecoveryPolicy:
    first_failure: str = "restart service"
    second_failure: str = "restart service"
    subsequent_failure: str = "restart service after backoff"
    reset_period_seconds: int = 3600
    restart_delay_seconds: int = 60


class AgentServiceRuntime:
    def __init__(
        self,
        *,
        config: AgentConfig,
        state: AgentState,
        credential_store: CredentialStore,
        transport_factory: Callable[[], AgentTransport],
        logger: Callable[[str], None],
        stop_event: threading.Event | None = None,
        sleeper: Callable[[float], None] = time.sleep,
    ):
        self.config = config
        self.state = state
        self.credential_store = credential_store
        self.transport_factory = transport_factory
        self.logger = logger
        self.stop_event = stop_event or threading.Event()
        self.sleeper = sleeper
        self.backoff = 1.0

    def stop(self) -> None:
        self.stop_event.set()

    def wait_or_stop(self, seconds: float) -> bool:
        if self.stop_event.wait(0):
            return True
        self.sleeper(seconds)
        return self.stop_event.is_set()

    def run_once(self) -> bool:
        if not self.state.enrolled:
            self.logger("Agent service is not enrolled; waiting for administrator enrollment")
            self.wait_or_stop(self.config.max_backoff_seconds)
            return False
        try:
            send_heartbeat(
                config=self.config,
                state=self.state,
                credential_store=self.credential_store,
                transport=self.transport_factory(),
            )
            self.backoff = 1.0
            return True
        except AuthenticationRejected:
            self.logger("Agent credential rejected; administrator attention required")
            self.wait_or_stop(min(self.config.max_backoff_seconds, self.backoff))
            self.backoff = min(self.config.max_backoff_seconds, self.backoff * 2)
            return False
        except TransportError as exc:
            self.logger(str(exc))
            self.wait_or_stop(min(self.config.max_backoff_seconds, self.backoff))
            if exc.retryable:
                self.backoff = min(self.config.max_backoff_seconds, self.backoff * 2)
            return False

    def run(self) -> None:
        self.logger("LingaaSys360 Agent service runtime starting")
        while not self.stop_event.is_set():
            ok = self.run_once()
            if ok and self.wait_or_stop(self.config.heartbeat_interval_seconds):
                break
        self.logger("LingaaSys360 Agent service runtime stopped")
