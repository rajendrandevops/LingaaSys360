from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.monitoring_limits import MonitoringBodyLimit
from app.domains.admin.router import router as admin_router
from app.domains.agent_artifacts.router import router as agent_artifacts_router
from app.domains.auth.router import router as auth_router
from app.domains.auth.webauthn_router import router as webauthn_router
from app.domains.departments.router import router as departments_router
from app.domains.devices.router import router as devices_router
from app.domains.governance.router import router as governance_router
from app.domains.health import router as health_router
from app.domains.installer_lifecycle.router import router as installer_lifecycle_router
from app.domains.monitoring.device_ingestion import router as device_monitoring_router
from app.domains.monitoring.foundation_router import capability_router
from app.domains.monitoring.foundation_router import router as monitoring_foundation_router
from app.domains.monitoring.router import router as monitoring_router
from app.domains.policies.router import router as policies_router
from app.domains.productivity.router import router as productivity_router
from app.domains.search.router import router as search_router
from app.domains.settings.router import router as settings_router


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="LingaaSys360 V2 API",
        version="0.1.0",
        description=(
            "Workforce administration foundation. Endpoint monitoring and "
            "Live View are not implemented."
        ),
    )
    application.add_middleware(MonitoringBodyLimit)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-LingaaSys-Request",
            "X-Monitoring-Access",
        ],
    )

    @application.middleware("http")
    async def protect_authentication_responses(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        path = request.url.path
        if path == "/api/v1" or path.startswith("/api/v1/"):
            # API data/downloads do not execute scripts or host child documents.
            # Swagger's separate development document is not governed by this policy.
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            )
            public_logo = (
                path == "/api/v1/public/organization/logo"
                and request.method in {"GET", "HEAD"}
                and response.status_code in {200, 304}
            )
            cache_directives = {
                directive.strip().lower()
                for directive in response.headers.get("Cache-Control", "").split(",")
            }
            if not public_logo and "no-store" not in cache_directives:
                response.headers["Cache-Control"] = "no-store"
        return response

    install_error_handlers(application)
    prefix = "/api/v1"
    application.include_router(health_router, prefix=prefix)
    application.include_router(auth_router, prefix=prefix)
    application.include_router(webauthn_router, prefix=prefix)
    application.include_router(settings_router, prefix=prefix)
    application.include_router(admin_router, prefix=prefix)
    application.include_router(departments_router, prefix=prefix)
    application.include_router(devices_router, prefix=prefix)
    application.include_router(agent_artifacts_router, prefix=prefix)
    application.include_router(installer_lifecycle_router, prefix=prefix)
    application.include_router(productivity_router, prefix=prefix)
    application.include_router(policies_router, prefix=prefix)
    application.include_router(monitoring_router, prefix=prefix)
    application.include_router(monitoring_foundation_router, prefix=prefix)
    application.include_router(capability_router, prefix=prefix)
    application.include_router(device_monitoring_router, prefix=prefix)
    application.include_router(search_router, prefix=prefix)
    application.include_router(governance_router, prefix=prefix)
    return application


app = create_app()
