"""Factory for resolving the configured LLM provider."""

from __future__ import annotations

from typing import Optional

import httpx

from app.core.config import Settings
from app.llm.mock import MockTestProvider
from app.llm.nemotron import OpenRouterNemotronProvider
from app.llm.provider import LLMProvider


def get_llm_provider(
    settings: Settings,
    *,
    http_client: Optional[httpx.AsyncClient] = None,
    override_mode: Optional[str] = None,
) -> LLMProvider:
    """Return the configured LLMProvider (live Nemotron or explicit mock test provider)."""
    mode = (override_mode or settings.LLM_PROVIDER_MODE).strip().lower()
    if mode == "mock":
        return MockTestProvider(
            context_window=min(settings.NEMOTRON_CONTEXT_WINDOW, 32768),
            supports_images=settings.NEMOTRON_SUPPORTS_IMAGES,
        )
    if not settings.is_live_llm_configured:
        # Never disguise a mock response as a real model; fail explicitly if live mode is requested without credentials
        return OpenRouterNemotronProvider(settings=settings, client=http_client)
    return OpenRouterNemotronProvider(settings=settings, client=http_client)
