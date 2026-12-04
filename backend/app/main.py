from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import health
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.csrf import CSRFMiddleware
from app.core.errors import register_exception_handlers
from app.core.logging import RequestIdMiddleware, configure_logging
from app.core.rate_limit import FixedWindowLimiter
from app.db.session import build_engine, build_sessionmaker
from app.integrations.geocoding.factory import build_geocoder
from app.integrations.routing.factory import build_router
from app.services.mail import build_mail_provider


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = build_engine(settings)
        app.state.engine = engine
        app.state.sessionmaker = build_sessionmaker(engine)
        worker = None
        if settings.worker_enabled:
            # Imported here so the API process never loads OR-Tools itself.
            from app.worker import start_worker, stop_worker

            worker = start_worker()
        yield
        if worker is not None:
            stop_worker(*worker)
        await engine.dispose()
        for provider in (app.state.geocoder, app.state.router):
            client = getattr(provider, "_client", None)
            if client is not None:
                await client.aclose()

    app = FastAPI(
        title="RouteWise API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
    )
    app.state.settings = settings
    app.state.mail_provider = build_mail_provider(settings.mail_provider, settings.env)
    app.state.geocoder = build_geocoder(settings)
    app.state.router = build_router(settings)
    # Per-app limiters: state lives with the app instance (and resets with it in tests).
    app.state.limiters = {
        "login": FixedWindowLimiter(settings.login_attempts_per_min, 60),
        "register": FixedWindowLimiter(settings.registrations_per_min, 60),
        "forgot_password": FixedWindowLimiter(settings.password_resets_per_15min, 15 * 60),
        "geocode": FixedWindowLimiter(settings.geocode_requests_per_min, 60),
        "demo": FixedWindowLimiter(settings.demo_per_hour, 3600),
        "demo_global": FixedWindowLimiter(settings.demo_global_per_hour, 3600),
        "demo_switch": FixedWindowLimiter(settings.demo_switches_per_hour, 3600),
    }

    register_exception_handlers(app)
    # Starlette runs the last-added middleware first: request IDs wrap everything.
    app.add_middleware(CSRFMiddleware)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
            allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID", "Idempotency-Key"],
        )
    app.add_middleware(RequestIdMiddleware)

    app.include_router(health.router)
    app.include_router(api_router)
    return app
