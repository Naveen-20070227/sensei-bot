"""Health, liveness, readiness, and authenticated operational metrics endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_current_user, get_db, get_metrics, get_provider
from app.conversation.service import ensure_default_strategy
from app.core.config import Settings
from app.core.metrics import MetricsRegistry
from app.database.session import verify_database_ready
from app.llm.provider import LLMProvider
from app.models.models import User
from app.schemas import HealthResponse

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("", response_model=HealthResponse)
def health(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    provider: LLMProvider = Depends(get_provider),
) -> HealthResponse:
    caps = provider.capabilities
    active_strat = ensure_default_strategy(db)
    db_ok, _msg = verify_database_ready(request.app.state.engine, settings.DATABASE_URL)
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        app_name=settings.APP_NAME,
        provider_mode="mock" if caps.is_mock else "live",
        model_id=caps.model_id,
        context_window=caps.context_window,
        supports_images=caps.supports_images and caps.vision_verified,
        vision_verified=caps.vision_verified,
        supports_streaming=caps.supports_streaming,
        live_llm_configured=settings.is_live_llm_configured,
        active_production_strategy=active_strat.version_tag,
        database_ready=db_ok,
        rate_limit_backend=settings.RATE_LIMIT_BACKEND,
    )


@router.get("/live")
def liveness() -> dict:
    """Fast process liveness probe (does not depend on external stores)."""
    return {"status": "alive"}


@router.get("/ready")
async def readiness(
    request: Request,
    settings: Settings = Depends(get_app_settings),
) -> JSONResponse:
    """Readiness probe verifying database migration state and optional Redis availability."""
    db_ok, db_detail = verify_database_ready(request.app.state.engine, settings.DATABASE_URL)
    redis_ok = True
    redis_detail = "disabled"
    if settings.RATE_LIMIT_BACKEND == "redis":
        limiter = getattr(request.app.state, "rate_limiter", None)
        if limiter is not None:
            redis_ok = await limiter.backend.ping()
            redis_detail = "ok" if redis_ok else "unreachable"
        else:
            redis_ok = False
            redis_detail = "uninitialized"

    ready = db_ok and (redis_ok or settings.RATE_LIMIT_CHAT_FAIL_OPEN)
    # Fail readiness if Redis is required by fail-closed policies
    if settings.RATE_LIMIT_BACKEND == "redis" and not redis_ok:
        ready = False

    payload = {
        "status": "ready" if ready else "not_ready",
        "database": {"ready": db_ok, "detail": db_detail},
        "redis": {"ready": redis_ok, "detail": redis_detail},
    }
    return JSONResponse(
        status_code=status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload,
    )


@router.get("/metrics")
def operational_metrics(
    request: Request,
    _current_user: User = Depends(get_current_user),
) -> dict:
    """Return in-process operational metrics (authenticated, zero PII/secrets)."""
    metrics: MetricsRegistry | None = get_metrics(request)
    return metrics.snapshot() if metrics is not None else {"counters": {}, "avg_latencies_ms": {}}
