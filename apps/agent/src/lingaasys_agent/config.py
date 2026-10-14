from __future__ import annotations

import os
import platform
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__

DEFAULT_SERVER_URL = "http://127.0.0.1:8000/api/v1"
DEFAULT_HEARTBEAT_INTERVAL_SECONDS = 60
MIN_HEARTBEAT_INTERVAL_SECONDS = 5


def default_state_dir() -> Path:
    override = os.environ.get("LINGAASYS_AGENT_STATE_DIR")
    if override:
        return Path(override).expanduser()
    if platform.system().lower() == "windows":
        root = os.environ.get("ProgramData", r"C:\ProgramData")
        return Path(root) / "LingaaSys360" / "Agent" / "state"
    return Path.home() / ".local" / "state" / "lingaasys360-agent"


@dataclass(frozen=True)
class AgentConfig:
    server_url: str = DEFAULT_SERVER_URL
    allow_loopback_http: bool = False
    heartbeat_interval_seconds: int = DEFAULT_HEARTBEAT_INTERVAL_SECONDS
    state_dir: Path = field(default_factory=default_state_dir)
    agent_version: str = __version__
    request_timeout_seconds: float = 10.0
    max_backoff_seconds: float = 60.0

    def normalized_server_url(self) -> str:
        return self.server_url.rstrip("/")

    def validate(self) -> None:
        validate_server_url(
            self.server_url, allow_loopback_http=self.allow_loopback_http
        )
        if self.heartbeat_interval_seconds < MIN_HEARTBEAT_INTERVAL_SECONDS:
            raise ValueError(
                f"Heartbeat interval must be at least {MIN_HEARTBEAT_INTERVAL_SECONDS} seconds."
            )


def validate_server_url(value: str, *, allow_loopback_http: bool = False) -> None:
    """Validate parsed origins without resolving hosts or exposing URL secrets."""
    message = "Use HTTPS, or explicitly enable development HTTP on an exact loopback host, without URL credentials, query or fragment."
    try:
        url = urlsplit(value)
        valid = (
            not any(character.isspace() or ord(character) < 32 for character in value)
            and "\\" not in value
            and url.scheme in {"http", "https"}
            and bool(url.hostname)
            and url.username is None
            and url.password is None
            and not url.query
            and not url.fragment
            and (url.port is None or 1 <= url.port <= 65535)
            and (
                url.scheme == "https"
                or (
                    allow_loopback_http
                    and url.hostname in {"localhost", "127.0.0.1", "::1"}
                )
            )
        )
    except ValueError:
        raise ValueError(message) from None
    if not valid:
        raise ValueError(message)
