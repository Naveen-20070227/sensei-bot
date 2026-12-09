"""NVIDIA Nemotron 3 Ultra adapter via OpenRouter / OpenAI-compatible inference API."""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from typing import Any, AsyncIterator, Dict, List, Optional

import httpx

from app.context.tokenizer import estimate_messages_tokens, estimate_tokens
from app.core.config import Settings
from app.core.exceptions import ProviderConfigError, ProviderError
from app.llm.provider import LLMCapabilities, LLMProvider, LLMResult, LLMStreamEvent

logger = logging.getLogger(__name__)

# Known text-only models must never advertise vision support purely from a config flag
_KNOWN_TEXT_ONLY_MODEL_TOKENS = (
    "nemotron-3-ultra",
    "nemotron-3-nano",
    "llama-3.1-8b",
    "llama-3.3-70b",
    "qwen-2.5-72b",
    "deepseek-r1",
)


def resolve_vision_capability(model_id: str, configured_supports_images: bool) -> tuple[bool, bool]:
    """Return (supports_images, vision_verified) without trusting unverified flags on text-only models."""
    normalized = (model_id or "").strip().lower()
    if any(tok in normalized for tok in _KNOWN_TEXT_ONLY_MODEL_TOKENS):
        return False, False
    if not configured_supports_images:
        return False, False
    # Require explicit multimodal marker or verified configuration
    is_known_vision = any(
        marker in normalized
        for marker in ("vision", "-vl", "gpt-4o", "claude-3", "gemini", "pixtral", "llava", "multimodal")
    )
    return is_known_vision, is_known_vision


class OpenRouterNemotronProvider(LLMProvider):
    """Async adapter for NVIDIA Nemotron 3 Ultra with SSE streaming and usage telemetry."""

    def __init__(self, settings: Settings, client: Optional[httpx.AsyncClient] = None) -> None:
        self.settings = settings
        self._client = client

    @property
    def capabilities(self) -> LLMCapabilities:
        supports_img, vision_verified = resolve_vision_capability(
            self.settings.NEMOTRON_MODEL,
            self.settings.NEMOTRON_SUPPORTS_IMAGES,
        )
        return LLMCapabilities(
            provider_name="openrouter-nvidia",
            model_id=self.settings.NEMOTRON_MODEL,
            context_window=self.settings.NEMOTRON_CONTEXT_WINDOW,
            supports_images=supports_img,
            supports_streaming=True,
            is_mock=False,
            vision_verified=vision_verified,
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

    def _timeout(self) -> httpx.Timeout:
        total_read = max(5.0, float(self.settings.NEMOTRON_TIMEOUT_SECONDS))
        return httpx.Timeout(connect=10.0, read=total_read, write=15.0, pool=10.0)

    def _build_payload(
        self,
        messages: List[Dict[str, Any]],
        *,
        stream: bool,
        temperature: float,
        max_tokens: int,
        reasoning_effort_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": self.settings.NEMOTRON_MODEL,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": min(max_tokens, self.settings.NEMOTRON_MAX_TOKENS),
            "stream": stream,
        }
        if stream:
            payload["stream_options"] = {"include_usage": True}
        effort = (
            reasoning_effort_override
            if reasoning_effort_override is not None
            else self.settings.NEMOTRON_REASONING_EFFORT
        ).strip().lower()
        if effort in {"high", "medium", "low", "none"}:
            payload["reasoning"] = {"effort": effort}
        return payload

    def _compute_cost(self, input_tokens: int, output_tokens: int) -> float:
        return round(
            (input_tokens / 1_000_000) * self.settings.NEMOTRON_INPUT_COST_PER_1M
            + (output_tokens / 1_000_000) * self.settings.NEMOTRON_OUTPUT_COST_PER_1M,
            6,
        )

    @staticmethod
    def _retry_delay_seconds(attempt: int, resp: Optional[httpx.Response] = None) -> float:
        if resp is not None:
            retry_after = resp.headers.get("Retry-After")
            if retry_after:
                try:
                    parsed = float(retry_after)
                    if parsed > 0:
                        return min(parsed, 10.0)
                except ValueError:
                    pass
        base = 0.4 * (2**attempt)
        jitter = random.uniform(0.0, 0.25)
        return min(base + jitter, 8.0)

    def _map_status_error(self, status_code: int) -> ProviderError:
        if status_code in {401, 403}:
            return ProviderError("Model provider authentication failed.", status_code=502)
        if status_code == 404:
            return ProviderConfigError(
                f"Configured model '{self.settings.NEMOTRON_MODEL}' was not found at the endpoint."
            )
        if status_code == 429:
            return ProviderError("Model provider rate limit reached. Please retry shortly.", status_code=429)
        if status_code == 503:
            return ProviderError("Model provider is temporarily unavailable.", status_code=503)
        if status_code == 504:
            return ProviderError("Model provider timed out.", status_code=504)
        return ProviderError("Model provider returned an unexpected error.", status_code=502)

    @staticmethod
    def _extract_usage_counts(
        usage: Dict[str, Any],
        messages: List[Dict[str, Any]],
        content: str,
    ) -> tuple[int, int, str]:
        p_tok = usage.get("prompt_tokens")
        c_tok = usage.get("completion_tokens")
        if isinstance(p_tok, int) and p_tok > 0 and isinstance(c_tok, int) and c_tok > 0:
            return p_tok, c_tok, "provider_usage"
        in_est = int(p_tok) if isinstance(p_tok, int) and p_tok > 0 else estimate_messages_tokens(messages)
        out_est = int(c_tok) if isinstance(c_tok, int) and c_tok > 0 else estimate_tokens(content)
        return in_est, out_est, "estimated"

    async def generate(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.6,
        max_tokens: int = 1536,
    ) -> LLMResult:
        self._ensure_configured()
        url = f"{self.settings.NVIDIA_API_BASE_URL.rstrip('/')}/chat/completions"
        retries = max(0, self.settings.NEMOTRON_MAX_RETRIES)
        own_client = self._client is None
        client = self._client or httpx.AsyncClient()
        start = time.perf_counter()
        reasoning_override: Optional[str] = None

        try:
            for attempt in range(retries + 1):
                payload = self._build_payload(
                    messages,
                    stream=False,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    reasoning_effort_override=reasoning_override,
                )
                try:
                    resp = await client.post(
                        url,
                        headers=self._headers(),
                        json=payload,
                        timeout=self._timeout(),
                    )
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    logger.warning("Nemotron transport error attempt=%d", attempt + 1)
                    if attempt < retries:
                        await asyncio.sleep(self._retry_delay_seconds(attempt))
                        continue
                    raise ProviderError(
                        "Reasoning request timed out or could not reach the model provider.",
                        status_code=504 if isinstance(exc, httpx.TimeoutException) else 502,
                    ) from exc

                if resp.status_code in {429, 502, 503, 504}:
                    if attempt < retries:
                        await asyncio.sleep(self._retry_delay_seconds(attempt, resp))
                        continue
                    raise self._map_status_error(resp.status_code)
                if resp.status_code >= 400:
                    raise self._map_status_error(resp.status_code)

                try:
                    data = resp.json()
                except ValueError as exc:
                    raise ProviderError("Model provider returned invalid JSON.", status_code=502) from exc

                choices = data.get("choices") if isinstance(data, dict) else None
                if not isinstance(choices, list) or not choices:
                    raise ProviderError("Model provider returned no completion choices.", status_code=502)

                first_choice = choices[0] if isinstance(choices[0], dict) else {}
                msg_obj = first_choice.get("message") if isinstance(first_choice.get("message"), dict) else {}
                content = msg_obj.get("content") if isinstance(msg_obj, dict) else None
                finish_reason = first_choice.get("finish_reason")

                if not isinstance(content, str) or not content.strip():
                    if finish_reason == "length" and reasoning_override != "none" and attempt < retries:
                        reasoning_override = "none"
                        continue
                    raise ProviderError("Model provider returned an empty response.", status_code=502)

                request_latency_ms = round((time.perf_counter() - start) * 1000, 2)
                usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
                in_tok, out_tok, token_source = self._extract_usage_counts(usage, messages, content)
                return LLMResult(
                    content=content.strip(),
                    model_id=str(data.get("model") or self.settings.NEMOTRON_MODEL),
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    ttft_ms=None,  # Non-streaming response cannot measure TTFT
                    latency_ms=request_latency_ms,
                    request_latency_ms=request_latency_ms,
                    time_to_first_byte_ms=None,
                    generation_duration_ms=None,
                    tokens_per_second=None,
                    token_count_source=token_source,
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
        retries = max(0, self.settings.NEMOTRON_MAX_RETRIES)
        own_client = self._client is None
        client = self._client or httpx.AsyncClient()
        start = time.perf_counter()
        reasoning_override: Optional[str] = None

        try:
            for attempt in range(retries + 1):
                emitted_any_token = False
                first_token_at: Optional[float] = None
                ttfb_ms: Optional[float] = None
                parts: List[str] = []
                usage: Dict[str, Any] = {}
                model_used = self.settings.NEMOTRON_MODEL
                finish_reason: Optional[str] = None
                saw_reasoning_only = False

                payload = self._build_payload(
                    messages,
                    stream=True,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    reasoning_effort_override=reasoning_override,
                )

                try:
                    async with client.stream(
                        "POST",
                        url,
                        headers=self._headers(),
                        json=payload,
                        timeout=self._timeout(),
                    ) as resp:
                        ttfb_ms = round((time.perf_counter() - start) * 1000, 2)
                        if resp.status_code in {429, 502, 503, 504}:
                            if attempt < retries:
                                await asyncio.sleep(self._retry_delay_seconds(attempt, resp))
                                continue
                            raise self._map_status_error(resp.status_code)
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
                            except ValueError as exc:
                                raise ProviderError(
                                    "Model stream emitted malformed JSON.", status_code=502
                                ) from exc

                            if isinstance(chunk, dict) and chunk.get("error"):
                                raise ProviderError("Model stream interrupted by provider error.", status_code=502)
                            if isinstance(chunk, dict) and chunk.get("model"):
                                model_used = str(chunk["model"])
                            if isinstance(chunk, dict) and isinstance(chunk.get("usage"), dict):
                                usage = chunk["usage"]

                            choices = chunk.get("choices") if isinstance(chunk, dict) else None
                            if not isinstance(choices, list) or not choices:
                                continue
                            choice0 = choices[0] if isinstance(choices[0], dict) else {}
                            if choice0.get("finish_reason"):
                                finish_reason = str(choice0["finish_reason"])
                            delta = choice0.get("delta") if isinstance(choice0.get("delta"), dict) else {}
                            if not isinstance(delta, dict):
                                continue
                            if delta.get("reasoning") or delta.get("reasoning_content"):
                                saw_reasoning_only = True
                            token = delta.get("content")
                            if isinstance(token, str) and token:
                                if first_token_at is None:
                                    first_token_at = time.perf_counter()
                                emitted_any_token = True
                                parts.append(token)
                                yield LLMStreamEvent(event_type="token", delta=token)

                    full_text = "".join(parts).strip()
                    if not full_text:
                        # Retry once before emitting tokens if reasoning exhausted a tight max_tokens budget
                        if (
                            not emitted_any_token
                            and (finish_reason == "length" or saw_reasoning_only)
                            and reasoning_override != "none"
                            and attempt < retries
                        ):
                            logger.info(
                                "Retrying stream without reasoning after empty content finish_reason=%s",
                                finish_reason,
                            )
                            reasoning_override = "none"
                            continue
                        raise ProviderError("Model stream completed with empty content.", status_code=502)

                    end = time.perf_counter()
                    request_latency_ms = round((end - start) * 1000, 2)
                    ttft_ms = round((first_token_at - start) * 1000, 2) if first_token_at is not None else None
                    gen_ms = round((end - first_token_at) * 1000, 2) if first_token_at is not None else None
                    in_tok, out_tok, token_source = self._extract_usage_counts(usage, messages, full_text)
                    tps = (
                        round(out_tok / (gen_ms / 1000.0), 2)
                        if gen_ms and gen_ms > 0 and out_tok > 0
                        else None
                    )
                    yield LLMStreamEvent(
                        event_type="done",
                        result=LLMResult(
                            content=full_text,
                            model_id=model_used,
                            input_tokens=in_tok,
                            output_tokens=out_tok,
                            ttft_ms=ttft_ms,
                            latency_ms=request_latency_ms,
                            request_latency_ms=request_latency_ms,
                            time_to_first_byte_ms=ttfb_ms,
                            generation_duration_ms=gen_ms,
                            tokens_per_second=tps,
                            token_count_source=token_source,
                            estimated_cost_usd=float(usage.get("cost") or self._compute_cost(in_tok, out_tok)),
                            is_mock=False,
                            raw_usage=usage,
                        ),
                    )
                    return
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    if not emitted_any_token and attempt < retries:
                        await asyncio.sleep(self._retry_delay_seconds(attempt))
                        continue
                    raise ProviderError(
                        "Connection to the reasoning model was interrupted.",
                        status_code=504 if isinstance(exc, httpx.TimeoutException) else 502,
                    ) from exc
        finally:
            if own_client:
                await client.aclose()
