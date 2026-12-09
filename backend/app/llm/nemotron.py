"""NVIDIA Nemotron 3 Ultra adapter via OpenRouter / OpenAI-compatible inference API."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, AsyncIterator, Dict, List, Optional

import httpx

from app.context.tokenizer import estimate_messages_tokens, estimate_tokens
from app.core.config import Settings
from app.core.exceptions import ProviderConfigError, ProviderError
from app.llm.provider import LLMCapabilities, LLMProvider, LLMResult, LLMStreamEvent

logger = logging.getLogger(__name__)


class OpenRouterNemotronProvider(LLMProvider):
    """Async adapter for NVIDIA Nemotron 3 Ultra with SSE streaming and usage telemetry."""

    def __init__(self, settings: Settings, client: Optional[httpx.AsyncClient] = None) -> None:
        self.settings = settings
        self._client = client

    @property
    def capabilities(self) -> LLMCapabilities:
        return LLMCapabilities(
            provider_name="openrouter-nvidia",
            model_id=self.settings.NEMOTRON_MODEL,
            context_window=self.settings.NEMOTRON_CONTEXT_WINDOW,
            supports_images=self.settings.NEMOTRON_SUPPORTS_IMAGES,
            supports_streaming=True,
            is_mock=False,
            input_cost_per_1m=self.settings.NEMOTRON_INPUT_COST_PER_1M,
            output_cost_per_1m=self.settings.NEMOTRON_OUTPUT_COST_PER_1M,
        )

    def _ensure_configured(self) -> None:
        missing = []
        if not self.settings.NVIDIA_API_KEY.strip():
            missing.append("NVIDIA_API_KEY")
        if not self.settings.NVIDIA_API_BASE_URL.strip():
            missing.append("NVIDIA_API_BASE_URL")
        if not self.settings.NEMOTRON_MODEL.strip():
            missing.append("NEMOTRON_MODEL")
        if missing:
            raise ProviderConfigError(
                f"Nemotron 3 Ultra is not configured. Missing setting(s): {', '.join(missing)}."
            )

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.settings.NVIDIA_API_KEY}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:5173",
            "X-Title": self.settings.APP_NAME,
        }

    def _build_payload(
        self,
        messages: List[Dict[str, Any]],
        *,
        stream: bool,
        temperature: float,
        max_tokens: int,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": self.settings.NEMOTRON_MODEL,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": min(max_tokens, self.settings.NEMOTRON_MAX_TOKENS),
            "stream": stream,
        }
        effort = self.settings.NEMOTRON_REASONING_EFFORT.strip().lower()
        if effort in {"high", "medium", "low", "none"}:
            payload["reasoning"] = {"effort": effort}
        return payload

    def _compute_cost(self, input_tokens: int, output_tokens: int) -> float:
        return round(
            (input_tokens / 1_000_000) * self.settings.NEMOTRON_INPUT_COST_PER_1M
            + (output_tokens / 1_000_000) * self.settings.NEMOTRON_OUTPUT_COST_PER_1M,
            6,
        )

    def _map_status_error(self, status_code: int) -> ProviderError:
        if status_code in {401, 403}:
            return ProviderError("Model provider authentication failed.", status_code=502)
        if status_code == 404:
            return ProviderConfigError(
                f"Configured model '{self.settings.NEMOTRON_MODEL}' was not found at the endpoint."
            )
        if status_code == 429:
            return ProviderError("Model provider rate limit reached. Please retry shortly.", status_code=429)
        return ProviderError("Model provider returned an unexpected error.", status_code=502)

    async def generate(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.6,
        max_tokens: int = 1536,
    ) -> LLMResult:
        self._ensure_configured()
        url = f"{self.settings.NVIDIA_API_BASE_URL.rstrip('/')}/chat/completions"
        payload = self._build_payload(
            messages, stream=False, temperature=temperature, max_tokens=max_tokens
        )
        retries = max(0, self.settings.NEMOTRON_MAX_RETRIES)
        own_client = self._client is None
        client = self._client or httpx.AsyncClient()
        start = time.perf_counter()

        try:
            for attempt in range(retries + 1):
                try:
                    resp = await client.post(
                        url,
                        headers=self._headers(),
                        json=payload,
                        timeout=self.settings.NEMOTRON_TIMEOUT_SECONDS,
                    )
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    logger.warning("Nemotron transport error attempt=%d", attempt + 1)
                    if attempt < retries:
                        await asyncio.sleep(0.5 * (2**attempt))
                        continue
                    raise ProviderError(
                        "Reasoning request timed out or could not reach the model provider.",
                        status_code=504 if isinstance(exc, httpx.TimeoutException) else 502,
                    ) from exc

                if resp.status_code in {429, 502, 503, 504} and attempt < retries:
                    await asyncio.sleep(0.5 * (2**attempt))
                    continue
                if resp.status_code >= 400:
                    raise self._map_status_error(resp.status_code)

                try:
                    data = resp.json()
                except ValueError as exc:
                    raise ProviderError("Model provider returned invalid JSON.", status_code=502) from exc

                choices = data.get("choices") if isinstance(data, dict) else None
                if not isinstance(choices, list) or not choices:
                    raise ProviderError("Model provider returned no completion choices.", status_code=502)

                msg_obj = choices[0].get("message") if isinstance(choices[0], dict) else {}
                content = msg_obj.get("content") if isinstance(msg_obj, dict) else None
                if not isinstance(content, str) or not content.strip():
                    raise ProviderError("Model provider returned an empty response.", status_code=502)

                latency_ms = round((time.perf_counter() - start) * 1000, 2)
                usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
                in_tok = int(usage.get("prompt_tokens") or estimate_messages_tokens(messages))
                out_tok = int(usage.get("completion_tokens") or estimate_tokens(content))
                return LLMResult(
                    content=content.strip(),
                    model_id=str(data.get("model") or self.settings.NEMOTRON_MODEL),
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    ttft_ms=latency_ms,
                    latency_ms=latency_ms,
                    estimated_cost_usd=float(usage.get("cost") or self._compute_cost(in_tok, out_tok)),
                    is_mock=False,
                    raw_usage=usage,
                )

            raise ProviderError("Model provider request failed after retries.", status_code=502)
        finally:
            if own_client:
                await client.aclose()

    async def stream(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.6,
        max_tokens: int = 1536,
    ) -> AsyncIterator[LLMStreamEvent]:
        self._ensure_configured()
        url = f"{self.settings.NVIDIA_API_BASE_URL.rstrip('/')}/chat/completions"
        payload = self._build_payload(
            messages, stream=True, temperature=temperature, max_tokens=max_tokens
        )
        own_client = self._client is None
        client = self._client or httpx.AsyncClient()
        start = time.perf_counter()
        first_token_at: Optional[float] = None
        parts: List[str] = []
        usage: Dict[str, Any] = {}
        model_used = self.settings.NEMOTRON_MODEL

        try:
            async with client.stream(
                "POST",
                url,
                headers=self._headers(),
                json=payload,
                timeout=self.settings.NEMOTRON_TIMEOUT_SECONDS,
            ) as resp:
                if resp.status_code >= 400:
                    raise self._map_status_error(resp.status_code)

                async for line in resp.aiter_lines():
                    if not line or line.startswith(":") or not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        break
                    try:
                        chunk = json.loads(raw)
                    except ValueError:
                        continue

                    if isinstance(chunk, dict) and chunk.get("error"):
                        raise ProviderError("Model stream interrupted by provider error.", status_code=502)
                    if isinstance(chunk, dict) and chunk.get("model"):
                        model_used = str(chunk["model"])
                    if isinstance(chunk, dict) and isinstance(chunk.get("usage"), dict):
                        usage = chunk["usage"]

                    choices = chunk.get("choices") if isinstance(chunk, dict) else None
                    if not isinstance(choices, list) or not choices:
                        continue
                    delta = choices[0].get("delta") if isinstance(choices[0], dict) else {}
                    if not isinstance(delta, dict):
                        continue
                    token = delta.get("content")
                    if isinstance(token, str) and token:
                        if first_token_at is None:
                            first_token_at = time.perf_counter()
                        parts.append(token)
                        yield LLMStreamEvent(event_type="token", delta=token)

            full_text = "".join(parts).strip()
            if not full_text:
                raise ProviderError("Model stream completed with empty content.", status_code=502)

            end = time.perf_counter()
            latency_ms = round((end - start) * 1000, 2)
            ttft_ms = round(((first_token_at or end) - start) * 1000, 2)
            in_tok = int(usage.get("prompt_tokens") or estimate_messages_tokens(messages))
            out_tok = int(usage.get("completion_tokens") or estimate_tokens(full_text))
            yield LLMStreamEvent(
                event_type="done",
                result=LLMResult(
                    content=full_text,
                    model_id=model_used,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    ttft_ms=ttft_ms,
                    latency_ms=latency_ms,
                    estimated_cost_usd=float(usage.get("cost") or self._compute_cost(in_tok, out_tok)),
                    is_mock=False,
                    raw_usage=usage,
                ),
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise ProviderError(
                "Connection to the reasoning model was interrupted.",
                status_code=504 if isinstance(exc, httpx.TimeoutException) else 502,
            ) from exc
        finally:
            if own_client:
                await client.aclose()
