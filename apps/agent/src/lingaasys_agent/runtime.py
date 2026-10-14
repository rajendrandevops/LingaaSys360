from __future__ import annotations

import getpass
import time
from collections.abc import Callable
from dataclasses import replace

from .config import AgentConfig
from .credentials import default_credential_store
from .enrollment import AlreadyEnrolled, enroll
from .heartbeat import AgentNotEnrolled, HeartbeatLoop
from .identity import ensure_device_uid
from .state import StateStore
from .transport import UrlLibTransport


def safe_log(message: str) -> None:
    print(message, flush=True)


def enroll_console(
    *,
    config: AgentConfig,
    token: str | None,
    logger: Callable[[str], None] = safe_log,
) -> int:
    config.validate()
    state_store = StateStore(config.state_dir)
    credential_store = default_credential_store(config.state_dir)
    ensure_device_uid(state_store)
    logger("LingaaSys360 Agent starting")
    logger("Device identity loaded")
    if token is None:
        token = getpass.getpass("Enrollment token: ")
    transport = UrlLibTransport(
        base_url=config.normalized_server_url(),
        agent_version=config.agent_version,
        timeout_seconds=config.request_timeout_seconds,
        allow_loopback_http=config.allow_loopback_http,
    )
    try:
        enroll(
            config=config,
            token=token,
            state_store=state_store,
            credential_store=credential_store,
            transport=transport,
        )
    except AlreadyEnrolled:
        logger("Device already enrolled.")
        return 2
    logger("Enrollment successful")
    return 0


def run_console(
    *,
    config: AgentConfig,
    once: bool = False,
    logger: Callable[[str], None] = safe_log,
) -> int:
    state_store = StateStore(config.state_dir)
    credential_store = default_credential_store(config.state_dir)
    state = state_store.load()
    if not state.enrolled:
        logger("Device is not enrolled. Run enroll first.")
        return 2
    effective_config = replace(
        config,
        server_url=state.server_url or config.server_url,
        allow_loopback_http=state.allow_loopback_http,
    )
    effective_config.validate()
    logger("LingaaSys360 Agent starting")
    logger("Device identity loaded")
    transport = UrlLibTransport(
        base_url=effective_config.normalized_server_url(),
        agent_version=effective_config.agent_version,
        timeout_seconds=effective_config.request_timeout_seconds,
        allow_loopback_http=effective_config.allow_loopback_http,
    )
    loop = HeartbeatLoop(
        config=effective_config,
        state=state,
        credential_store=credential_store,
        transport=transport,
        logger=logger,
        sleeper=time.sleep,
    )
    try:
        if once:
            loop.run_once()
        else:
            loop.run_forever()
    except AgentNotEnrolled as exc:
        logger(str(exc))
        return 2
    except KeyboardInterrupt:
        logger("Agent stopped")
    return 0
