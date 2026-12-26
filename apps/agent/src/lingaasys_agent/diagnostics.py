"""Finite public diagnostic vocabulary. Never render remote messages or payloads."""

HINTS = {
    "AGENT_TRANSPORT_ERROR": "Transport failed; server acceptance is not confirmed.",
    "AGENT_AUTH_REJECTED": "Agent authorization was rejected; administrator review required.",
    "AGENT_HTTP_400": "Request or enrollment authorization rejected; administrator must verify it.",
    "AGENT_HTTP_401": "Authentication rejected; verify the current device credential or authorization.",
    "AGENT_HTTP_403": "Authorization denied; administrator review required.",
    "AGENT_HTTP_404": "Route/device not found; verify the API base URL includes /api/v1.",
    "AGENT_HTTP_409": "Enrollment/device conflict; do not delete identity; ask an administrator to inspect it.",
    "AGENT_HTTP_422": "Payload validation failed; verify agent/API compatibility and metadata limits.",
    "AGENT_HTTP_429": "Request rate limited; bounded retry/backoff applies.",
    "AGENT_HTTP_SERVER_ERROR": "Server/proxy temporary failure; bounded retry/backoff applies.",
    "AGENT_HTTP_ERROR": "HTTP request rejected; administrator review required.",
    "AGENT_HTTP_REDIRECT": "Redirect refused; verify the exact HTTPS API base URL.",
    "AGENT_TLS_VERIFY_FAILED": "TLS certificate verification failed; verify IP SAN, validity and approved CA trust.",
    "AGENT_TLS_HANDSHAKE_FAILED": "TLS handshake failed; keep verification enabled and review TLS configuration.",
    "AGENT_TLS_CONFIG_INVALID": "TLS trust configuration could not be loaded; review the approved CA setup.",
    "AGENT_TIMEOUT": "Request timed out; server acceptance is unknown; do not blindly repeat enrollment.",
    "AGENT_NETWORK_UNAVAILABLE": "Network/DNS/connectivity failure; verify reachability with an administrator.",
    "AGENT_RESPONSE_INVALID": "Server receipt was invalid; acceptance is not confirmed; do not blindly re-enroll.",
    "AGENT_RESPONSE_TOO_LARGE": "Response exceeded the resource limit; administrator review required.",
}


def safe_diagnostic(error: Exception) -> str:
    code = getattr(error, "code", "AGENT_TRANSPORT_ERROR")
    if not isinstance(code, str) or code not in HINTS:
        code = "AGENT_TRANSPORT_ERROR"
    status = getattr(error, "http_status", None)
    suffix = f" HTTP {status}" if type(status) is int and 100 <= status <= 599 else ""
    return f"[{code}{suffix}] {HINTS[code]}"
