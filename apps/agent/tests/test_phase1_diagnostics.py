"""Offline status/TLS diagnostics and fake SCM errors; no native service operations."""

import io
import ssl
import sys
import urllib.error
from types import SimpleNamespace

import pytest
from lingaasys_agent import __main__ as cli
from lingaasys_agent import enrollment, runtime
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import FileCredentialStore
from lingaasys_agent.diagnostics import safe_diagnostic
from lingaasys_agent.identity import ensure_device_uid
from lingaasys_agent.state import StateStore
from lingaasys_agent.transport import (
    AuthenticationRejected,
    HttpResponse,
    TransportError,
    UrlLibTransport,
)
from lingaasys_agent.windows import service

CANARY = "SYNTHETIC-SECRET-NEVER-PRINT"
BASE = "https://172.16.49.59/api/v1"


class FailingOpener:
    def __init__(self, failure):
        self.failure = failure
        self.urls = []

    def open(self, request, timeout):
        self.urls.append(request.full_url)
        raise self.failure


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422, 429, 500, 503, 302])
def test_http_status_diagnostics_do_not_echo_remote_tokens_or_messages(status):
    transport = UrlLibTransport(base_url=BASE, agent_version="test")
    opener = FailingOpener(
        urllib.error.HTTPError(
            BASE + "/" + CANARY,
            status,
            CANARY,
            {"Location": CANARY},
            io.BytesIO(('{"error":{"message":"' + CANARY + '"}}').encode()),
        )
    )
    transport._opener = opener
    error_type = AuthenticationRejected if status in {401, 403} else TransportError
    with pytest.raises(error_type) as caught:
        transport.post_json("agent-enrollments/consume", {"enrollment_token": CANARY})
    diagnostic = safe_diagnostic(caught.value)
    assert f"HTTP {status}" in diagnostic
    if status in {400, 401, 403, 404, 409, 422, 429}:
        assert f"AGENT_HTTP_{status}" in diagnostic
    assert CANARY not in diagnostic + str(caught.value)
    assert caught.value.__cause__ is None
    if isinstance(caught.value, TransportError):
        assert caught.value.retryable is (status == 429 or status >= 500)
    assert opener.urls == [BASE + "/agent-enrollments/consume"]


@pytest.mark.parametrize(
    "failure,code,retryable",
    [
        (
            urllib.error.URLError(ssl.SSLCertVerificationError(CANARY)),
            "AGENT_TLS_VERIFY_FAILED",
            False,
        ),
        (ssl.SSLCertVerificationError(CANARY), "AGENT_TLS_VERIFY_FAILED", False),
        (
            urllib.error.URLError(ssl.SSLError(CANARY)),
            "AGENT_TLS_HANDSHAKE_FAILED",
            False,
        ),
        (ssl.SSLError(CANARY), "AGENT_TLS_HANDSHAKE_FAILED", False),
        (TimeoutError(CANARY), "AGENT_TIMEOUT", True),
        (urllib.error.URLError(TimeoutError(CANARY)), "AGENT_TIMEOUT", True),
        (urllib.error.URLError(CANARY), "AGENT_NETWORK_UNAVAILABLE", True),
        (OSError(CANARY), "AGENT_NETWORK_UNAVAILABLE", True),
    ],
)
def test_tls_timeout_and_network_failure_codes_are_sanitized(failure, code, retryable):
    transport = UrlLibTransport(base_url=BASE, agent_version="test")
    transport._opener = FailingOpener(failure)
    with pytest.raises(TransportError) as caught:
        transport.post_json("agent/heartbeat", {}, credential=CANARY)
    assert caught.value.code == code
    assert caught.value.retryable is retryable
    assert CANARY not in safe_diagnostic(caught.value) + str(caught.value)


def test_transport_uses_verified_tls_context(monkeypatch):
    seen = []
    original = ssl.create_default_context

    def context():
        value = original()
        seen.append(value)
        return value

    monkeypatch.setattr(ssl, "create_default_context", context)
    UrlLibTransport(base_url=BASE, agent_version="test")
    assert seen[0].check_hostname is True
    assert seen[0].verify_mode == ssl.CERT_REQUIRED


def test_invalid_tls_trust_configuration_is_safe(monkeypatch):
    def fail():
        raise OSError(CANARY)

    monkeypatch.setattr(ssl, "create_default_context", fail)
    with pytest.raises(TransportError) as caught:
        UrlLibTransport(base_url=BASE, agent_version="test")
    assert caught.value.code == "AGENT_TLS_CONFIG_INVALID"
    assert CANARY not in safe_diagnostic(caught.value) + str(caught.value)


@pytest.mark.parametrize("status", [400, 404, 409, 422])
def test_console_failure_reports_code_and_preserves_existing_uid(
    tmp_path, monkeypatch, status
):
    store = StateStore(tmp_path)
    uid = ensure_device_uid(store)
    before = store.path.read_bytes()
    credentials = FileCredentialStore(tmp_path)
    monkeypatch.setattr(runtime, "default_credential_store", lambda _: credentials)
    monkeypatch.setattr(
        enrollment, "collect_metadata", lambda **kw: {"device_uid": kw["device_uid"]}
    )

    def transport(**kw):
        value = UrlLibTransport(**kw)
        value._opener = FailingOpener(
            urllib.error.HTTPError(
                BASE, status, CANARY, {}, io.BytesIO(CANARY.encode())
            )
        )
        return value

    monkeypatch.setattr(runtime, "UrlLibTransport", transport)
    logs = []
    assert (
        runtime.enroll_console(
            config=AgentConfig(server_url=BASE, state_dir=tmp_path),
            token=CANARY,
            logger=logs.append,
        )
        == 2
    )
    assert f"AGENT_HTTP_{status}" in " ".join(logs)
    assert CANARY not in " ".join(logs)
    assert store.path.read_bytes() == before and store.load().device_uid == uid
    assert credentials.load_device_credential() is None


def test_unknown_exception_details_and_codes_never_enter_diagnostic():
    assert CANARY not in safe_diagnostic(
        TransportError(CANARY, code=CANARY, http_status=CANARY)
    )


@pytest.mark.parametrize("status", [204, 302, 500])
def test_non_success_enrollment_status_cannot_persist_a_success_shaped_body(
    tmp_path, monkeypatch, status
):
    store = StateStore(tmp_path)
    uid = ensure_device_uid(store)
    before = store.path.read_bytes()
    credentials = FileCredentialStore(tmp_path)
    monkeypatch.setattr(enrollment, "collect_metadata", lambda **kwargs: {})

    class UnqualifiedAdapter:
        def post_json(self, *args, **kwargs):
            return HttpResponse(
                status,
                {"data": {"device_id": "synthetic-id", "agent_credential": CANARY}},
            )

    with pytest.raises(TransportError) as error:
        enrollment.enroll(
            config=AgentConfig(server_url=BASE, state_dir=tmp_path),
            token=CANARY,
            state_store=store,
            credential_store=credentials,
            transport=UnqualifiedAdapter(),
        )
    assert error.value.code == "AGENT_RESPONSE_INVALID"
    assert store.path.read_bytes() == before and store.load().device_uid == uid
    assert credentials.load_device_credential() is None


class Win32Failure(Exception):
    def __init__(self, code):
        super().__init__(code, "SYNTHETIC-API", CANARY)
        self.winerror = code


def fake_scm(monkeypatch, code=1060):
    calls = []

    def missing(*args):
        calls.append("query")
        raise Win32Failure(code)

    monkeypatch.setattr(service, "require_windows", lambda: None)
    monkeypatch.setitem(
        sys.modules,
        "win32service",
        SimpleNamespace(
            SERVICE_RUNNING=4,
            SERVICE_STOPPED=1,
            SERVICE_START_PENDING=2,
            SERVICE_STOP_PENDING=3,
        ),
    )
    monkeypatch.setitem(
        sys.modules,
        "win32serviceutil",
        SimpleNamespace(
            QueryServiceStatus=missing,
            StartService=lambda *args: calls.append("start"),
            StopService=lambda *args: calls.append("stop"),
            RemoveService=lambda *args: calls.append("remove"),
            WaitForServiceStatus=lambda *args: calls.append("wait"),
        ),
    )
    return calls


@pytest.mark.parametrize("action", ["status", "start", "stop", "restart"])
def test_missing_service_cli_is_nonzero_without_traceback_or_automatic_install(
    monkeypatch, capsys, action
):
    calls = fake_scm(monkeypatch)
    assert cli.main(["service", action]) == 2
    output = capsys.readouterr().out
    assert "AGENT_SERVICE_NOT_INSTALLED" in output and "1060" in output
    assert CANARY not in output
    assert calls == ["query"]


def test_missing_service_does_not_make_authorized_remove_succeed(monkeypatch):
    calls = fake_scm(monkeypatch)
    with pytest.raises(service.ServiceNotInstalled):
        service.remove_service(authorization_verified=True)
    assert calls == ["query"]


def test_service_access_denied_is_not_misreported_as_missing(monkeypatch, capsys):
    calls = fake_scm(monkeypatch, code=5)
    assert cli.main(["service", "status"]) == 2
    output = capsys.readouterr().out
    assert "AGENT_SERVICE_ERROR WIN32 5" in output
    assert "NOT_INSTALLED" not in output and CANARY not in output
    assert calls == ["query"]
