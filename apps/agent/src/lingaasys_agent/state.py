from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

STATE_VERSION = 1


@dataclass
class AgentState:
    state_version: int = STATE_VERSION
    device_uid: str | None = None
    device_id: str | None = None
    server_url: str | None = None
    agent_version: str | None = None
    allow_loopback_http: bool = False

    @property
    def enrolled(self) -> bool:
        return bool(self.device_uid and self.device_id and self.server_url)


class StateStore:
    def __init__(self, state_dir: Path):
        self.state_dir = state_dir
        self.path = state_dir / "state.json"

    def load(self) -> AgentState:
        if not self.path.exists():
            return AgentState()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return AgentState(
            state_version=int(data.get("state_version", STATE_VERSION)),
            device_uid=data.get("device_uid"),
            device_id=data.get("device_id"),
            server_url=data.get("server_url"),
            agent_version=data.get("agent_version"),
            allow_loopback_http=data.get("allow_loopback_http") is True,
        )

    def save(self, state: AgentState) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(asdict(state), indent=2, sort_keys=True), encoding="utf-8"
        )
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(self.path)

    def clear_enrollment(self) -> None:
        """Remove local identity after the server authorized endpoint removal."""
        self.path.unlink(missing_ok=True)
