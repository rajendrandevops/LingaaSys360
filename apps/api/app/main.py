from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.domains.admin.router import router as admin_router
from app.domains.agent_artifacts.router import router as agent_artifacts_router
from app.domains.auth.router import router as auth_router
from app.domains.departments.router import router as departments_router
from app.domains.devices.router import router as devices_router
from app.domains.health import router as health_router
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
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-LingaaSys-Request"],
    )

    @application.middleware("http")
    async def protect_authentication_responses(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/v1/auth/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    install_error_handlers(application)
    prefix = "/api/v1"
    application.include_router(health_router, prefix=prefix)
    application.include_router(auth_router, prefix=prefix)
    application.include_router(settings_router, prefix=prefix)
    application.include_router(admin_router, prefix=prefix)
    application.include_router(departments_router, prefix=prefix)
    application.include_router(devices_router, prefix=prefix)
    application.include_router(agent_artifacts_router, prefix=prefix)
    application.include_router(productivity_router, prefix=prefix)
    application.include_router(policies_router, prefix=prefix)
    application.include_router(monitoring_router, prefix=prefix)
    application.include_router(search_router, prefix=prefix)
    return application


app = create_app()
