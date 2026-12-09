"""Health and active model capabilities endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_db, get_provider
from app.conversation.service import ensure_default_strategy
from app.core.config import Settings
from app.llm.provider import LLMProvider
from app.schemas import HealthResponse

router = APIRouter(prefix="/api/health", tags=["health"])


@router.get("", response_model=HealthResponse)
def health(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    provider: LLMProvider = Depends(get_provider),
) -> HealthResponse:
    caps = provider.capabilities
    active_strat = ensure_default_strategy(db)
    return HealthResponse(
        status="ok",
        app_name=settings.APP_NAME,
        provider_mode="mock" if caps.is_mock else "live",
        model_id=caps.model_id,
        context_window=caps.context_window,
        supports_images=caps.supports_images,
        supports_streaming=caps.supports_streaming,
        live_llm_configured=settings.is_live_llm_configured,
        active_production_strategy=active_strat.version_tag,
    )
