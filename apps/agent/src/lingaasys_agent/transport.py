from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from .config import validate_server_url

USER_AGENT_PREFIX = "LingaaSys360-Agent"


class _RejectRedirects(urllib.request.HTTPRedirectHandler):
    """Never forward a device credential or enrollment token to a Location URL."""

    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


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
    def __init__(
        self,
        *,
        base_url: str,
        agent_version: str,
        timeout_seconds: float = 10.0,
        allow_loopback_http: bool = False,
    ):
        validate_server_url(base_url, allow_loopback_http=allow_loopback_http)
        if not 0 < timeout_seconds <= 120:
            raise ValueError("Agent request timeout must be between 0 and 120 seconds")
        self.base_url = base_url.rstrip("/")
        self.agent_version = agent_version
        self.timeout_seconds = timeout_seconds
        # create_default_context verifies the server certificate and hostname.
        self._opener = urllib.request.build_opener(
            _RejectRedirects(),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        )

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
            with self._opener.open(request, timeout=self.timeout_seconds) as response:
                return HttpResponse(response.status, self._read_json(response.read(65_537)))
        except urllib.error.HTTPError as exc:
            if 300 <= exc.code <= 399:
                raise TransportError(
                    "Agent endpoint redirected the request", retryable=False
                ) from None
            if exc.code in {401, 403}:
                raise AuthenticationRejected("Agent credential rejected") from None
            if exc.code == 404:
                raise TransportError(
                    "Agent endpoint or device was not found", retryable=False
                ) from None
            if exc.code == 429 or 500 <= exc.code <= 599:
                raise TransportError(
                    "Server temporary failure", retryable=True
                ) from None
            raise TransportError(
                "Agent protocol request failed", retryable=False
            ) from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, ssl.SSLError):
                raise TransportError(
                    "TLS verification failed", retryable=False
                ) from None
            raise TransportError(
                "Server unavailable; retrying", retryable=True
            ) from None
        except ssl.SSLError:
            raise TransportError("TLS verification failed", retryable=False) from None
        except (TimeoutError, OSError):
            raise TransportError(
                "Server unavailable; retrying", retryable=True
            ) from None

    def _read_json(self, data: bytes) -> dict[str, Any]:
        if len(data) > 65_536:
            raise TransportError("Agent response exceeded its resource limit", retryable=False)
        try:
            decoded = json.loads(data.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise TransportError(
                "Invalid JSON response from server", retryable=False
            ) from exc
        if not isinstance(decoded, dict):
            raise TransportError(
                "Invalid protocol response from server", retryable=False
            )
        return decoded
