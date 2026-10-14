"""URL validation is pure: these cases never connect to any host."""

import io
import ssl
import urllib.error
import urllib.request

import pytest
from lingaasys_agent.config import validate_server_url
from lingaasys_agent.transport import TransportError, UrlLibTransport, _RejectRedirects


@pytest.mark.parametrize(
    "url",
    [
        "https://agent.example.invalid/api/v1",
    ],
)
def test_supported_origins(url):
    validate_server_url(url)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "[::1]"])
def test_loopback_http_requires_explicit_development_opt_in(host):
    url = f"http://{host}:8000/api/v1"
    with pytest.raises(ValueError):
        validate_server_url(url)
    validate_server_url(url, allow_loopback_http=True)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost.example.invalid/api/v1",
        "http://127.0.0.1.example.invalid/api/v1",
        "http://localhost@remote.example.invalid/api/v1",
        "http://remote.example.invalid/api/v1",
        "https://",
        "https://example.invalid:bad/api/v1",
        "https://example.invalid:0/api/v1",
        "https://user:sentinel-private-value@example.invalid/api/v1",
        "https://example.invalid/api/v1?token=sentinel-private-value",
        "https://example.invalid/api/v1#sentinel-private-value",
        "https://example.invalid/\napi",
        "http://localhost\\@example.invalid/api/v1",
    ],
)
def test_unsafe_origins_rejected_without_echoing_input(url):
    with pytest.raises(ValueError) as caught:
        validate_server_url(url)
    assert url not in str(caught.value)
    assert "sentinel-private-value" not in str(caught.value)


def test_transport_revalidates_persisted_server_url_before_network_access():
    with pytest.raises(ValueError):
        UrlLibTransport(
            base_url="http://localhost.example.invalid/api/v1", agent_version="test"
        )


@pytest.mark.parametrize(
    "destination",
    [
        "https://agent.example.invalid/other",
        "https://other.example.invalid/api/v1",
        "http://agent.example.invalid/api/v1",
    ],
)
def test_redirect_handler_never_constructs_a_followup_request(destination):
    request = urllib.request.Request(
        "https://agent.example.invalid/api/v1/agent/heartbeat",
        data=b"{}",
        headers={"Authorization": "LingaaSys360-Agent synthetic-secret"},
        method="POST",
    )
    assert (
        _RejectRedirects().redirect_request(
            request, None, 302, "Redirect", {}, destination
        )
        is None
    )


class FailingOpener:
    def __init__(self, failure):
        self.failure = failure
        self.calls = []

    def open(self, request, timeout):
        self.calls.append((request, timeout))
        raise self.failure


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
def test_authenticated_transport_rejects_redirect_without_retry_or_secret_echo(code):
    transport = UrlLibTransport(
        base_url="https://agent.example.invalid/api/v1", agent_version="test"
    )
    opener = FailingOpener(
        urllib.error.HTTPError(
            "https://agent.example.invalid/api/v1/agent/heartbeat",
            code,
            "Redirect",
            {"Location": "http://other.example.invalid"},
            io.BytesIO(b""),
        )
    )
    transport._opener = opener
    with pytest.raises(TransportError) as caught:
        transport.post_json("agent/heartbeat", {}, credential="synthetic-secret")
    assert caught.value.retryable is False
    assert "synthetic-secret" not in str(caught.value)
    assert len(opener.calls) == 1


def test_invalid_tls_certificate_fails_closed_without_exposing_endpoint():
    transport = UrlLibTransport(
        base_url="https://agent.example.invalid/api/v1", agent_version="test"
    )
    transport._opener = FailingOpener(
        urllib.error.URLError(ssl.SSLCertVerificationError("synthetic-private-value"))
    )
    with pytest.raises(TransportError) as caught:
        transport.post_json("agent/heartbeat", {}, credential="synthetic-secret")
    assert caught.value.retryable is False
    assert "synthetic-private-value" not in str(caught.value)
    assert "synthetic-secret" not in str(caught.value)


@pytest.mark.parametrize(
    "failure", [TimeoutError(), urllib.error.URLError("dns failure")]
)
def test_timeout_and_connection_failure_are_retryable_with_safe_message(failure):
    transport = UrlLibTransport(
        base_url="https://agent.example.invalid/api/v1",
        agent_version="test",
        timeout_seconds=2,
    )
    transport._opener = FailingOpener(failure)
    with pytest.raises(TransportError) as caught:
        transport.post_json("agent/heartbeat", {}, credential="synthetic-secret")
    assert caught.value.retryable is True
    assert "synthetic-secret" not in str(caught.value)
    assert transport._opener.calls[0][1] == 2
