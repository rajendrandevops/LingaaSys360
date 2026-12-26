"""Streaming request-size budgets for the new, opt-in monitoring endpoints."""

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse


class MonitoringBodyLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in {"POST", "PATCH", "PUT"}:
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        budget = (
            8 * 1024
            if path.startswith("/api/v1/installer-lifecycle/")
            else 5 * 1024 * 1024 + 64 * 1024
            if path == "/api/v1/settings/organization/logo"
            else 32 * 1024
            if path.startswith(("/api/v1/auth/webauthn/", "/api/v1/auth/challenge/webauthn/"))
            else 3 * 1024 * 1024
            if path in {"/api/v1/monitoring/screenshots", "/api/v1/agent/monitoring/screenshots"}
            else 256 * 1024
            if path in {"/api/v1/monitoring/observations", "/api/v1/agent/monitoring/activity"}
            else 16 * 1024
            if path.startswith(
                ("/api/v1/monitoring/access-grants", "/api/v1/attendance/", "/api/v1/live-view/")
            )
            else None
        )
        if budget is None:
            return await self.app(scope, receive, send)
        error = {
            "code": "payload_too_large",
            "message": "Request exceeds the endpoint resource limit",
        }
        headers = dict(scope.get("headers", []))
        if (
            path.startswith("/api/v1/agent/monitoring/")
            and headers.get(b"content-type", b"").split(b";", 1)[0].strip().lower()
            != b"application/json"
        ):
            return await JSONResponse(
                {"error": {"code": "content_type_invalid", "message": "Use application/json"}},
                status_code=415,
            )(scope, receive, send)
        try:
            advertised = int(headers.get(b"content-length", b"0"))
        except ValueError:
            advertised = budget + 1
        if advertised > budget or advertised < 0:
            return await JSONResponse({"error": error}, status_code=413)(scope, receive, send)
        size = 0

        async def bounded_receive():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > budget:
                raise HTTPException(413, error)
            return message

        return await self.app(scope, bounded_receive, send)
