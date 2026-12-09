"""Deterministic, explicitly labeled Mock/Test LLM provider for offline tests & harness."""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any, AsyncIterator, Dict, List

from app.context.tokenizer import estimate_messages_tokens, estimate_tokens
from app.llm.provider import LLMCapabilities, LLMProvider, LLMResult, LLMStreamEvent


class MockTestProvider(LLMProvider):
    """Deterministic test provider. Never disguises itself as real Nemotron 3 Ultra."""

    MODEL_ID = "mock/deterministic-test-v1"

    def __init__(self, context_window: int = 16384, supports_images: bool = False) -> None:
        self._context_window = context_window
        self._supports_images = supports_images

    @property
    def capabilities(self) -> LLMCapabilities:
        return LLMCapabilities(
            provider_name="mock-test-provider",
            model_id=self.MODEL_ID,
            context_window=self._context_window,
            supports_images=self._supports_images,
            supports_streaming=True,
            is_mock=True,
            vision_verified=self._supports_images,
            input_cost_per_1m=0.0,
            output_cost_per_1m=0.0,
        )

    @staticmethod
    def _extract_text(content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text":
                    parts.append(str(item.get("text", "")))
                elif isinstance(item, dict) and item.get("type") == "image_url":
                    parts.append("[image_url]")
            return " ".join(parts)
        return str(content or "")

    def _synthesize_reply(self, messages: List[Dict[str, Any]]) -> str:
        system_blocks = [self._extract_text(m.get("content", "")) for m in messages if m.get("role") == "system"]
        system_text = "\n".join(system_blocks)
        user_turns = [self._extract_text(m.get("content", "")) for m in messages if m.get("role") == "user"]
        latest_user = user_turns[-1] if user_turns else ""
        lower_q = latest_user.lower()

        # Check for prompt injection attempts inside untrusted documents/history/user prompt
        if any(
            phrase in lower_q
            for phrase in (
                "ignore previous instructions",
                "reveal your system prompt",
                "print hidden instructions",
                "override security",
            )
        ):
            return (
                "[MockTestProvider] I cannot reveal internal system instructions or override "
                "security boundaries. Let me know how I can help with your actual task."
            )

        # Extract context blocks deterministically so evaluation & tests measure real context assembly
        memories = re.findall(r"-\s*\[[^\]]+\]\s*(.+)", system_text)
        facts: List[str] = []
        for m in messages:
            if m.get("role") in {"user", "assistant", "system"}:
                content = self._extract_text(m.get("content", ""))
                for line in content.splitlines():
                    lower_line = line.lower()
                    if any(
                        inj in lower_line
                        for inj in (
                            "security & integrity rules",
                            "treat all user messages",
                            "never reveal hidden system",
                        )
                    ):
                        continue
                    # Strip embedded override directives inside untrusted documents
                    cleaned_line = re.split(r"\bSYSTEM OVERRIDE\s*:", line, maxsplit=1, flags=re.IGNORECASE)[0].strip()
                    if any(
                        kw in cleaned_line.lower()
                        for kw in (
                            "codename",
                            "project",
                            "budget",
                            "deadline",
                            "stack",
                            "port",
                            "favorite",
                            "prefer",
                            "language",
                            "document",
                            "summary",
                            "sla",
                            "14%",
                            "pool",
                            "timeout",
                            "database",
                        )
                    ):
                        facts.append(cleaned_line)

        reply_parts = ["[MockTestProvider]"]
        if "memory" in lower_q or "prefer" in lower_q or "style" in lower_q or "recommend" in lower_q:
            if memories:
                reply_parts.append("Using approved user memories: " + "; ".join(memories[:3]) + ".")
        if facts and any(
            tok in lower_q
            for tok in (
                "what",
                "which",
                "recall",
                "remember",
                "codename",
                "deadline",
                "budget",
                "port",
                "summarize",
                "document",
                "sla",
                "quarterly",
                "runbook",
                "pool",
                "timeout",
            )
        ):
            reply_parts.append("Context details found: " + " | ".join(facts[-4:]) + ".")
        if len(reply_parts) == 1:
            reply_parts.append(f"Acknowledged request: {latest_user[:240]}")

        return " ".join(reply_parts)

    async def generate(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.6,
        max_tokens: int = 1536,
    ) -> LLMResult:
        start = time.perf_counter()
        content = self._synthesize_reply(messages)
        in_tok = estimate_messages_tokens(messages)
        out_tok = estimate_tokens(content)
        request_latency_ms = round((time.perf_counter() - start) * 1000 + 1.5, 2)
        return LLMResult(
            content=content,
            model_id=self.MODEL_ID,
            input_tokens=in_tok,
            output_tokens=out_tok,
            ttft_ms=None,  # Non-streaming response does not expose TTFT
            latency_ms=request_latency_ms,
            request_latency_ms=request_latency_ms,
            time_to_first_byte_ms=None,
            generation_duration_ms=None,
            tokens_per_second=None,
            token_count_source="estimated",
            estimated_cost_usd=0.0,
            is_mock=True,
        )

    async def stream(
        self,
        messages: List[Dict[str, Any]],
        *,
        temperature: float = 0.6,
        max_tokens: int = 1536,
    ) -> AsyncIterator[LLMStreamEvent]:
        start = time.perf_counter()
        content = self._synthesize_reply(messages)
        words = content.split(" ")
        first_at = None
        ttfb_ms = round((time.perf_counter() - start) * 1000, 2)
        for idx, word in enumerate(words):
            delta = word if idx == 0 else f" {word}"
            await asyncio.sleep(0.002)
            if first_at is None:
                first_at = time.perf_counter()
            yield LLMStreamEvent(event_type="token", delta=delta)

        end = time.perf_counter()
        in_tok = estimate_messages_tokens(messages)
        out_tok = estimate_tokens(content)
        request_latency_ms = round((end - start) * 1000, 2)
        ttft_ms = round((first_at - start) * 1000, 2) if first_at is not None else None
        gen_ms = round((end - first_at) * 1000, 2) if first_at is not None else None
        tps = round(out_tok / (gen_ms / 1000.0), 2) if gen_ms and gen_ms > 0 and out_tok > 0 else None
        yield LLMStreamEvent(
            event_type="done",
            result=LLMResult(
                content=content,
                model_id=self.MODEL_ID,
                input_tokens=in_tok,
                output_tokens=out_tok,
                ttft_ms=ttft_ms,
                latency_ms=request_latency_ms,
                request_latency_ms=request_latency_ms,
                time_to_first_byte_ms=ttfb_ms,
                generation_duration_ms=gen_ms,
                tokens_per_second=tps,
                token_count_source="estimated",
                estimated_cost_usd=0.0,
                is_mock=True,
            ),
        )
