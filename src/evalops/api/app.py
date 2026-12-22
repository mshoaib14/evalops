"""The FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from evalops import __version__
from evalops.api.dependencies import Services
from evalops.api.errors import install_error_handlers
from evalops.api.middleware import correlation_id_middleware, size_limit_middleware
from evalops.api.routes import catalog, datasets, experiments, projects, quality, traces
from evalops.core.config import Settings, get_settings
from evalops.core.logging import configure_logging
from evalops.infrastructure.database.session import Database
from evalops.security.tokens import JwksKeyResolver, TokenVerifier

API_PREFIX = "/api/v1"


def default_verifier(settings: Settings) -> TokenVerifier | None:
    if not settings.auth_jwks_url:
        return None
    return TokenVerifier(
        JwksKeyResolver(settings.auth_jwks_url),
        issuer=settings.auth_issuer,
        audience=settings.auth_audience,
        algorithms=settings.auth_algorithms,
        organization_claim=settings.auth_organization_claim,
        leeway_seconds=settings.auth_leeway_seconds,
    )


def create_app(services: Services | None = None) -> FastAPI:
    settings = services.settings if services else get_settings()
    configure_logging(settings.log_level)
    resolved = services or Services(Database(settings.database_url), settings, default_verifier(settings))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await resolved.database.dispose()

    app = FastAPI(title="EvalOps", version=__version__, lifespan=lifespan)
    app.state.services = resolved
    install_error_handlers(app)
    app.middleware("http")(size_limit_middleware)
    app.middleware("http")(correlation_id_middleware)
    for module in (projects, datasets, catalog, experiments, quality, traces):
        app.include_router(module.router, prefix=API_PREFIX)

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    async def readyz() -> JSONResponse:
        ready = await resolved.database.ping()
        return JSONResponse({"status": "ready" if ready else "unavailable"}, status_code=200 if ready else 503)

    return app
