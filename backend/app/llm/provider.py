"""Abstract LLM provider interface and shared telemetry types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, List, Optional


@dataclass(frozen=True)
class LLMCapabilities:
    provider_name: str
    model_id: str
    context_window: int
    supports_images: bool
    supports_streaming: bool
    is_mock: bool = False
    vision_verified: bool = False
    input_cost_per_1m: float = 0.0
    output_cost_per_1m: float = 0.0


@dataclass
class LLMResult:
    content: str
    model_id: str
    input_tokens: int
    output_tokens: int
    ttft_ms: Optional[float]
    latency_ms: float
    estimated_cost_usd: float = 0.0
    is_mock: bool = False
    raw_usage: Dict[str, Any] = field(default_factory=dict)
    request_latency_ms: Optional[float] = None
    time_to_first_byte_ms: Optional[float] = None
    generation_duration_ms: Optional[float] = None
    tokens_per_second: Optional[float] = None
    token_count_source: str = "estimated"  # "provider_usage" | "estimated"

    def __post_init__(self) -> None:
        if self.request_latency_ms is None:
            self.request_latency_ms = self.latency_ms


@dataclass
class LLMStreamEvent:
    event_type: str  # "token" | "done"
    delta: str = ""
    result: Optional[LLMResult] = None


class LLMProvider(ABC):
    """Pluggable provider adapter keeping the underlying LLM weights frozen."""

    @property
    @abstractmethod
    def capabilities(self) -> LLMCapabilities:
        """Return model capabilities, modality support, and context limits."""

    @abstractmethod
    async def generate(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.6,
        max_tokens: int = 1536,
    ) -> LLMResult:
        """Generate a complete assistant response."""

    @abstractmethod
    async def stream(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.6,
        max_tokens: int = 1536,
    ) -> AsyncIterator[LLMStreamEvent]:
        """Stream visible response deltas followed by a final done event."""
