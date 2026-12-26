from __future__ import annotations

import getpass
import time
from collections.abc import Callable
from dataclasses import replace

from .config import AgentConfig
from .credentials import default_credential_store
from .diagnostics import safe_diagnostic
from .enrollment import AlreadyEnrolled, enroll
from .heartbeat import AgentNotEnrolled, HeartbeatLoop
from .identity import ensure_device_uid
from .instance import AgentInstanceError, heartbeat_instance
from .state import StateStore
from .transport import AuthenticationRejected, TransportError, UrlLibTransport


def safe_log(message: str) -> None:
    print(message, flush=True)


def enroll_console(
    *,
    config: AgentConfig,
    token: str | None,
    replace_existing: bool = False,
    logger: Callable[[str], None] = safe_log,
) -> int:
    state_store = StateStore(config.state_dir)
    try:
        if replace_existing:
            state = state_store.load()
            if not state.enrolled:
                logger("No enrolled identity is available for credential replacement.")
                return 2
            config = replace(
                config,
                server_url=state.server_url,
                allow_loopback_http=state.allow_loopback_http,
            )
        try:
            config.validate()
        except ValueError:
            logger(
                "[AGENT_CONFIGURATION_INVALID] Verify the HTTPS API base and interval; no request was sent."
            )
            return 2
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
        enroll(
            config=config,
            token=token,
            state_store=state_store,
            credential_store=credential_store,
            transport=transport,
            replace_existing=replace_existing,
        )
    except AlreadyEnrolled:
        logger("Device already enrolled.")
        return 2
    except (TransportError, AuthenticationRejected) as exc:
        logger(
            "Enrollment failed " + safe_diagnostic(exc) + " Local identity retained."
        )
        return 2
    except (OSError, ValueError):
        logger(
            "[AGENT_LOCAL_STATE_ERROR] Local state/credential operation failed. No state was deliberately deleted; server acceptance may be unknown. Administrator recovery review required."
        )
        return 2
    logger("Enrollment successful")
    return 0


def run_console(
    *,
    config: AgentConfig,
    once: bool = False,
    logger: Callable[[str], None] = safe_log,
) -> int:
    try:
        with heartbeat_instance(config.state_dir):
            return _run_console_owned(config=config, once=once, logger=logger)
    except AgentInstanceError as exc:
        logger(str(exc))
        return 2


def _run_console_owned(
    *, config: AgentConfig, once: bool, logger: Callable[[str], None]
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
            return 0 if loop.run_once() else 2
        else:
            loop.run_forever()
    except AgentNotEnrolled as exc:
        logger(str(exc))
        return 2
    except KeyboardInterrupt:
        logger("Agent stopped")
    return 0
