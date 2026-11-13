from __future__ import annotations

import hashlib
import random
import threading
from collections.abc import Callable
from dataclasses import dataclass

from .backoff import retry_delay
from .config import AgentConfig
from .credentials import CredentialStore
from .heartbeat import AgentNotEnrolled, send_heartbeat
from .state import AgentState, StateStore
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
        state_store: StateStore | None = None,
        credential_store: CredentialStore,
        transport_factory: Callable[[], AgentTransport],
        logger: Callable[[str], None],
        stop_event: threading.Event | None = None,
        sleeper: Callable[[float], None] | None = None,
        jitter: Callable[[], float] = random.random,
    ):
        self.config = config
        self.state = state
        self.state_store = state_store
        self.credential_store = credential_store
        self.transport_factory = transport_factory
        self.logger = logger
        self.stop_event = stop_event or threading.Event()
        self.sleeper = sleeper
        self.jitter = jitter
        self.backoff = 1.0
        self.rejected_credential_digest: bytes | None = None

    def stop(self) -> None:
        self.stop_event.set()

    def wait_or_stop(self, seconds: float) -> bool:
        if self.stop_event.wait(0):
            return True
        if self.sleeper is None:
            return self.stop_event.wait(seconds)
        self.sleeper(seconds)
        return self.stop_event.is_set()

    def run_once(self) -> bool:
        if self.stop_event.is_set():
            return False
        if self.state_store is not None:
            try:
                self.state = self.state_store.load()
            except (OSError, ValueError):
                self.logger("Agent local state unreadable; administrator attention required")
                self.wait_or_stop(self.config.max_backoff_seconds)
                return False
        if not self.state.enrolled:
            self.logger(
                "Agent service is not enrolled; waiting for administrator enrollment"
            )
            self.wait_or_stop(self.config.max_backoff_seconds)
            return False
        try:
            credential = self.credential_store.load_device_credential()
        except (OSError, ValueError):
            self.logger("Agent credential protection unavailable; administrator attention required")
            self.wait_or_stop(self.config.max_backoff_seconds)
            return False
        if not credential:
            self.logger(
                "Agent credential unavailable; administrator attention required"
            )
            self.wait_or_stop(self.config.max_backoff_seconds)
            return False
        digest = hashlib.sha256(credential.encode()).digest()
        if digest == self.rejected_credential_digest:
            self.wait_or_stop(self.config.max_backoff_seconds)
            return False
        self.rejected_credential_digest = None
        try:
            send_heartbeat(
                config=self.config,
                state=self.state,
                credential_store=self.credential_store,
                transport=self.transport_factory(),
                service_status="running",
            )
            self.backoff = 1.0
            self.logger("Heartbeat accepted")
            return True
        except AuthenticationRejected:
            self.logger("Agent credential rejected; administrator attention required")
            self.rejected_credential_digest = digest
            self.wait_or_stop(self.config.max_backoff_seconds)
            return False
        except AgentNotEnrolled:
            self.logger(
                "Agent credential unavailable; administrator attention required"
            )
            self.wait_or_stop(self.config.max_backoff_seconds)
            return False
        except (OSError, ValueError):
            self.logger("Agent credential or configuration unavailable; administrator attention required")
            self.wait_or_stop(self.config.max_backoff_seconds)
            return False
        except TransportError as exc:
            self.logger(str(exc))
            self.wait_or_stop(
                retry_delay(self.backoff, self.config.max_backoff_seconds, self.jitter)
                if exc.retryable else self.config.max_backoff_seconds
            )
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
