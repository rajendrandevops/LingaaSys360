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
    def __init__(
        self,
        message: str,
        *,
        retryable: bool = True,
        code: str = "AGENT_TRANSPORT_ERROR",
        http_status: int | None = None,
    ):
        super().__init__(message)
        self.retryable = retryable
        self.code = code
        self.http_status = http_status


class AuthenticationRejected(RuntimeError):
    def __init__(
        self,
        message: str = "Agent credential rejected",
        *,
        code: str = "AGENT_AUTH_REJECTED",
        http_status: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def http_failure(status: int) -> TransportError | AuthenticationRejected:
    # Status only: never consume/echo an error body, URL, reason or response headers.
    if status in {401, 403}:
        return AuthenticationRejected(
            "Agent credential rejected", code=f"AGENT_HTTP_{status}", http_status=status
        )
    if 300 <= status <= 399:
        return TransportError(
            "Agent endpoint redirected the request",
            retryable=False,
            code="AGENT_HTTP_REDIRECT",
            http_status=status,
        )
    if status == 429 or 500 <= status <= 599:
        return TransportError(
            "Server temporary failure",
            retryable=True,
            code="AGENT_HTTP_429" if status == 429 else "AGENT_HTTP_SERVER_ERROR",
            http_status=status,
        )
    return TransportError(
        "Agent protocol request failed",
        retryable=False,
        code=f"AGENT_HTTP_{status}"
        if status in {400, 404, 409, 422}
        else "AGENT_HTTP_ERROR",
        http_status=status,
    )


def network_failure(reason: object) -> TransportError:
    if isinstance(reason, ssl.SSLCertVerificationError):
        return TransportError(
            "TLS verification failed", retryable=False, code="AGENT_TLS_VERIFY_FAILED"
        )
    if isinstance(reason, ssl.SSLError):
        return TransportError(
            "TLS handshake failed", retryable=False, code="AGENT_TLS_HANDSHAKE_FAILED"
        )
    if isinstance(reason, TimeoutError):
        return TransportError("Server request timed out", code="AGENT_TIMEOUT")
    return TransportError(
        "Server unavailable; retrying", code="AGENT_NETWORK_UNAVAILABLE"
    )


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
        try:
            context = ssl.create_default_context()
        except (ssl.SSLError, OSError):
            raise TransportError(
                "TLS trust configuration unavailable",
                retryable=False,
                code="AGENT_TLS_CONFIG_INVALID",
            ) from None
        self._opener = urllib.request.build_opener(
            _RejectRedirects(),
            urllib.request.HTTPSHandler(context=context),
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
                if not 200 <= response.status <= 299:
                    raise http_failure(response.status)
                return HttpResponse(
                    response.status, self._read_json(response.read(65_537))
                )
        except urllib.error.HTTPError as exc:
            failure = http_failure(exc.code)
            exc.close()
            raise failure from None
        except urllib.error.URLError as exc:
            raise network_failure(exc.reason) from None
        except (ssl.SSLError, TimeoutError, OSError) as exc:
            raise network_failure(exc) from None

    def _read_json(self, data: bytes) -> dict[str, Any]:
        if len(data) > 65_536:
            raise TransportError(
                "Agent response exceeded its resource limit",
                retryable=False,
                code="AGENT_RESPONSE_TOO_LARGE",
            )
        try:
            decoded = json.loads(data.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise TransportError(
                "Invalid JSON response from server",
                retryable=False,
                code="AGENT_RESPONSE_INVALID",
            ) from None
        if not isinstance(decoded, dict):
            raise TransportError(
                "Invalid protocol response from server",
                retryable=False,
                code="AGENT_RESPONSE_INVALID",
            )
        return decoded
