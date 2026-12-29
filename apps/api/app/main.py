"""FastAPI application entrypoint and lifecycle wiring."""

import sys
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

import sentry_sdk
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.core.ai_override import parse_ai_override_headers, reset_ai_override, set_ai_override
from app.core.config import Settings, get_settings
from app.core.primitives import CircuitBreakerFSM, StackTraceDeduplicator
from app.core.rate_limit import SlidingWindowRateLimiter, enforce_rate_limit
from app.db.session import init_db
from app.routes import (
    agents,
    ai,
    context,
    gates,
    health,
    interview,
    reports,
    sessions,
    sre,
    voice,
    ws,
)
from app.services.session_bus import SessionBusManager

_SENSITIVE_HEADERS = frozenset(
    {"x-ai-api-key", "authorization", "cookie", "x-sentry-signature", "apikey"}
)


def _scrub_sentry_event(event: Any, _hint: Any) -> Any:
    """Strip user-supplied API keys and auth headers before events leave the server."""
    if not isinstance(event, dict):
        return event
    req = event.get("request")
    if isinstance(req, dict):
        headers = req.get("headers")
        if isinstance(headers, dict):
            req["headers"] = {
                k: ("[REDACTED]" if str(k).lower() in _SENSITIVE_HEADERS else v)
                for k, v in headers.items()
            }
    return event


def _init_sentry(settings: Settings) -> None:
    """Initialize Sentry SDK when SENTRY_DSN is configured outside tests."""
    if not settings.sentry_dsn or settings.app_env.lower() == "test" or "pytest" in sys.modules:
        return
    is_prod = settings.app_env.lower() == "production"
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.app_env,
        data_collection={"user_info": True},
        traces_sample_rate=0.1 if is_prod else 1.0,
        before_send=_scrub_sentry_event,
    )


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI instance."""
    settings = custom_settings or get_settings()
    _init_sentry(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        if settings.database_url.startswith("sqlite"):
            await init_db(settings.database_url)
        app.state.session_bus = SessionBusManager()
        yield

    application = FastAPI(
        title="Feynman AI Classroom API",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.session_bus = SessionBusManager()
    application.state.rate_limiter = SlidingWindowRateLimiter()
    application.state.sre_deduper = StackTraceDeduplicator(max_entries=256, ttl_seconds=3600.0)
    application.state.sre_breaker = CircuitBreakerFSM(
        failure_threshold=3, recovery_timeout_sec=60.0
    )
    if custom_settings is not None:
        application.dependency_overrides[get_settings] = lambda: settings

    @application.middleware("http")
    async def _byok_and_rate_limit_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.method.upper() != "OPTIONS":
            limited = enforce_rate_limit(request, settings, application.state.rate_limiter)
            if limited is not None:
                return limited
        try:
            override = parse_ai_override_headers(request.headers, settings)
        except ValueError as exc:
            return JSONResponse(status_code=422, content={"detail": str(exc)})
        token = set_ai_override(override)
        try:
            return await call_next(request)
        finally:
            reset_ai_override(token)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=settings.effective_cors_origin_regex(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(SQLAlchemyError)
    async def _db_error_handler(_request: Request, exc: SQLAlchemyError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={
                "detail": (
                    "Database unavailable. If using Supabase free tier, ensure the project is "
                    f"active and unpaused ({type(exc).__name__})."
                )
            },
        )

    application.include_router(health.router)
    application.include_router(ai.router)
    application.include_router(sessions.router)
    application.include_router(interview.router)
    application.include_router(voice.router)
    application.include_router(agents.router)
    application.include_router(context.router)
    application.include_router(gates.router)
    application.include_router(reports.router)
    application.include_router(sre.router)
    application.include_router(ws.router)
    return application


app = create_app()
