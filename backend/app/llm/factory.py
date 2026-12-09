"""Factory for resolving the configured LLM provider."""

from __future__ import annotations

from typing import Optional

import httpx

from app.core.config import Settings
from app.llm.mock import MockTestProvider
from app.llm.nemotron import OpenRouterNemotronProvider, resolve_vision_capability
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
        supports_img, _verified = resolve_vision_capability(
            settings.NEMOTRON_MODEL, settings.NEMOTRON_SUPPORTS_IMAGES
        )
        return MockTestProvider(
            context_window=min(settings.NEMOTRON_CONTEXT_WINDOW, 32768),
            supports_images=supports_img,
        )
    return OpenRouterNemotronProvider(settings=settings, client=http_client)
