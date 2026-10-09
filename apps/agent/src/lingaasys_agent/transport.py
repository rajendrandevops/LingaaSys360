from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

USER_AGENT_PREFIX = "LingaaSys360-Agent"


class TransportError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


class AuthenticationRejected(RuntimeError):
    pass


@dataclass(frozen=True)
class HttpResponse:
    status_code: int
    data: dict[str, Any]


class AgentTransport(Protocol):
    def post_json(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        credential: str | None = None,
    ) -> HttpResponse: ...


class UrlLibTransport:
    def __init__(self, *, base_url: str, agent_version: str, timeout_seconds: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.agent_version = agent_version
        self.timeout_seconds = timeout_seconds

    def post_json(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        credential: str | None = None,
    ) -> HttpResponse:
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"{USER_AGENT_PREFIX}/{self.agent_version}",
        }
        if credential:
            headers["Authorization"] = f"LingaaSys360-Agent {credential}"
        request = urllib.request.Request(
            f"{self.base_url}/{path.lstrip('/')}",
            data=body,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                return HttpResponse(response.status, self._read_json(response.read()))
        except urllib.error.HTTPError as exc:
            payload = self._read_json(exc.read())
            if exc.code in {401, 403}:
                raise AuthenticationRejected("Agent credential rejected") from exc
            if exc.code == 404:
                raise TransportError("Agent endpoint or device was not found", retryable=False) from exc
            if 500 <= exc.code <= 599:
                raise TransportError("Server temporary failure", retryable=True) from exc
            raise TransportError("Agent protocol request failed", retryable=False) from exc
        except (TimeoutError, OSError, urllib.error.URLError) as exc:
            raise TransportError("Server unavailable; retrying", retryable=True) from exc

    def _read_json(self, data: bytes) -> dict[str, Any]:
        try:
            decoded = json.loads(data.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TransportError("Invalid JSON response from server", retryable=False) from exc
        if not isinstance(decoded, dict):
            raise TransportError("Invalid protocol response from server", retryable=False)
        return decoded
