from __future__ import annotations

import platform
import socket


def collect_metadata(*, device_uid: str, agent_version: str) -> dict[str, str | None]:
    return {
        "device_uid": device_uid,
        "hostname": socket.gethostname(),
        "operating_system": platform.platform(),
        "os_version": platform.version() or None,
        "architecture": platform.machine() or None,
        "agent_version": agent_version,
    }
