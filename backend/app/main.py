"""FastAPI application entrypoint for Sensei Bot."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Optional

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes.auth import router as auth_router
from app.api.routes.chat import router as chat_router
from app.api.routes.conversations import router as conversations_router
from app.api.routes.evaluation import router as evaluation_router
from app.api.routes.files import router as files_router
from app.api.routes.health import router as health_router
from app.api.routes.memories import router as memories_router
from app.context.tokenizer import warm_tokenizer
from app.conversation.service import ensure_default_strategy
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.logging import (
    configure_logging,
    get_correlation_id,
    reset_correlation_id,
    set_correlation_id,
)
from app.core.metrics import MetricsRegistry
from app.database.session import (
    create_db_engine,
    create_session_factory,
    verify_database_ready,
)
from app.evaluation.evaluator import ensure_default_dataset
from app.security.rate_limit import (
    InMemoryRateLimiter,
    PolicyRateLimiter,
    RateLimiterBackend,
    RedisRateLimiter,
)

logger = logging.getLogger(__name__)


def _build_rate_limiter(settings: Settings, metrics: MetricsRegistry) -> PolicyRateLimiter:
    local_backend = InMemoryRateLimiter()
    backend: RateLimiterBackend = local_backend
    if settings.RATE_LIMIT_BACKEND == "redis":
        backend = RedisRateLimiter(settings.REDIS_URL)
    return PolicyRateLimiter(
        backend=backend,
        fallback_backend=local_backend,
        metrics=metrics,
    )


def create_app(custom_settings: Optional[Settings] = None) -> FastAPI:
    settings = custom_settings or get_settings()
    settings.validate_critical()
    configure_logging(settings.LOG_LEVEL)

    engine = create_db_engine(settings.DATABASE_URL, settings=settings)
    session_factory = create_session_factory(engine)
    metrics = MetricsRegistry()
    rate_limiter = _build_rate_limiter(settings, metrics)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        # Schema migrations must be applied via Alembic prior to startup (no silent create_all)
        ready, detail = verify_database_ready(engine, settings.DATABASE_URL)
        if not ready:
            logger.error("Startup schema verification failed: %s", detail)
            raise RuntimeError(detail)

        settings.upload_path.mkdir(parents=True, exist_ok=True)
        settings.snapshot_path.mkdir(parents=True, exist_ok=True)
        warm_tokenizer()

        db = session_factory()
        try:
            ensure_default_strategy(db)
            ensure_default_dataset(db)
        finally:
            db.close()

        application.state.http_client = httpx.AsyncClient(
            limits=httpx.Limits(
                max_connections=100,
                max_keepalive_connections=25,
                keepalive_expiry=30.0,
            )
        )
        try:
            yield
        finally:
            await application.state.http_client.aclose()
            engine.dispose()

    app = FastAPI(
        title=settings.APP_NAME,
        version="1.1.0",
        description="Stateful Conversational AI Platform & LLM Optimization Harness",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.metrics = metrics
    app.state.rate_limiter = rate_limiter
    app.state.llm_semaphore = asyncio.Semaphore(max(1, settings.MAX_CONCURRENT_LLM_REQUESTS))
    app.state.upload_semaphore = asyncio.Semaphore(max(1, settings.MAX_CONCURRENT_UPLOADS))

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-CSRF-Token", "X-Request-ID"],
    )

    @app.middleware("http")
    async def correlation_and_metrics_middleware(request: Request, call_next):
        cid = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        tok = set_correlation_id(cid)
        t0 = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = cid
            return response
        finally:
            dur_ms = round((time.perf_counter() - t0) * 1000, 2)
            metrics.inc("http.requests_total")
            metrics.inc(f"http.status.{status_code // 100}xx")
            metrics.observe_ms("http.request_duration", dur_ms)
            logger.info(
                "HTTP request completed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": status_code,
                    "latency_ms": dur_ms,
                },
            )
            reset_correlation_id(tok)

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.message,
                "code": exc.code,
                "correlation_id": get_correlation_id(),
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception")
        return JSONResponse(
            status_code=500,
            content={
                "detail": "An internal server error occurred.",
                "code": "internal_error",
                "correlation_id": get_correlation_id(),
            },
        )

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(conversations_router)
    app.include_router(chat_router)
    app.include_router(memories_router)
    app.include_router(files_router)
    app.include_router(evaluation_router)

    return app


app = create_app()
