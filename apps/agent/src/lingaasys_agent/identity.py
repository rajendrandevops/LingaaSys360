from __future__ import annotations

import uuid

from .state import AgentState, StateStore


def ensure_device_uid(store: StateStore) -> str:
    state = store.load()
    if state.device_uid:
        return state.device_uid
    state.device_uid = str(uuid.uuid4())
    store.save(state)
    return state.device_uid


def persist_enrollment(
    store: StateStore,
    *,
    device_uid: str,
    device_id: str,
    server_url: str,
    agent_version: str,
    allow_loopback_http: bool = False,
) -> AgentState:
    state = store.load()
    state.device_uid = device_uid
    state.device_id = device_id
    state.server_url = server_url
    state.agent_version = agent_version
    state.allow_loopback_http = allow_loopback_http
    store.save(state)
    return state
