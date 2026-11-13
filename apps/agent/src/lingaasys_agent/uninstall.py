"""Online, device-authenticated endpoint-removal authorization."""

from __future__ import annotations

from collections.abc import Callable

from .credentials import CredentialStore
from .state import AgentState, StateStore
from .transport import AgentTransport, TransportError


def authorize_removal(
    *,
    authorization_code: str,
    state_store: StateStore,
    credential_store: CredentialStore,
    transport: AgentTransport,
) -> AgentState:
    """Redeem a one-time server grant before changing service or local state.

    The authorization code is accepted only as a function argument from hidden
    interactive input. It is never placed in command-line arguments, URL query
    parameters, persistent storage or log messages.
    """
    state = state_store.load()
    credential = credential_store.load_device_credential()
    if not state.enrolled or not credential:
        raise TransportError(
            "This endpoint is not enrolled or its credential is unavailable",
            retryable=False,
        )
    if not authorization_code or len(authorization_code) > 256:
        raise TransportError("Removal authorization was rejected", retryable=False)
    response = transport.post_json(
        "agent/uninstall-authorizations/consume",
        {"authorization_code": authorization_code},
        credential=credential,
    )
    data = response.data.get("data")
    if not isinstance(data, dict) or data.get("authorized") is not True:
        raise TransportError("Removal authorization was rejected", retryable=False)
    return state


def complete_authorized_removal(
    *,
    authorization_code: str,
    state_store: StateStore,
    credential_store: CredentialStore,
    transport: AgentTransport,
    remove_service: Callable[[], object],
) -> None:
    """Remove SCM and local identity only after the endpoint grant is consumed."""
    authorize_removal(
        authorization_code=authorization_code,
        state_store=state_store,
        credential_store=credential_store,
        transport=transport,
    )
    remove_service()
    credential_store.clear_device_credential()
    state_store.clear_enrollment()
