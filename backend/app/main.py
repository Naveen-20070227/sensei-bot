"""FastAPI application entrypoint for Sensei Bot."""

from __future__ import annotations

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
from app.conversation.service import ensure_default_strategy
from app.core.config import Settings, get_settings
from app.core.exceptions import AppError
from app.core.logging import configure_logging
from app.database.session import Base, create_db_engine, create_session_factory
from app.evaluation.evaluator import ensure_default_dataset
from app.security.rate_limit import SlidingWindowRateLimiter


def create_app(custom_settings: Optional[Settings] = None) -> FastAPI:
    settings = custom_settings or get_settings()
    settings.validate_critical()
    configure_logging(settings.LOG_LEVEL)

    engine = create_db_engine(settings.DATABASE_URL)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        Base.metadata.create_all(bind=engine)
        settings.upload_path.mkdir(parents=True, exist_ok=True)
        settings.snapshot_path.mkdir(parents=True, exist_ok=True)
        db = session_factory()
        try:
            ensure_default_strategy(db)
            ensure_default_dataset(db)
        finally:
            db.close()

        application.state.http_client = httpx.AsyncClient()
        try:
            yield
        finally:
            await application.state.http_client.aclose()
            engine.dispose()

    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        description="Stateful Conversational AI Platform & LLM Optimization Harness",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.auth_rate_limiter = SlidingWindowRateLimiter(
        max_requests=settings.AUTH_RATE_LIMIT_REQUESTS,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-CSRF-Token"],
    )

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code},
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
