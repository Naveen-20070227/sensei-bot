"""Token counting and estimation utilities using tiktoken with bounded memoization."""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Dict, List

try:
    import tiktoken
except ImportError:  # pragma: no cover
    tiktoken = None  # type: ignore[assignment]


@lru_cache(maxsize=1)
def _get_encoding():  # type: ignore[no-untyped-def]
    if tiktoken is None:
        return None
    try:
        return tiktoken.get_encoding("cl100k_base")
    except Exception:  # pragma: no cover
        return None


def warm_tokenizer() -> None:
    """Pre-load BPE encoding tables at application startup to avoid first-request latency spike."""
    _get_encoding()


@lru_cache(maxsize=4096)
def _cached_token_count(text: str) -> int:
    enc = _get_encoding()
    if enc is not None:
        return len(enc.encode(text, disallowed_special=()))
    return max(1, (len(text) + 3) // 4)


def estimate_tokens(text: str) -> int:
    """Count tokens using cl100k_base when available, falling back to len/4."""
    if not text:
        return 0
    if len(text) <= 4096:
        return _cached_token_count(text)
    enc = _get_encoding()
    if enc is not None:
        return len(enc.encode(text, disallowed_special=()))
    return max(1, (len(text) + 3) // 4)


def estimate_messages_tokens(messages: List[Dict[str, Any]]) -> int:
    """Estimate chat-completion prompt tokens including per-message framing overhead."""
    total = 3  # assistant priming
    for msg in messages:
        total += 4
        content = msg.get("content", "")
        if isinstance(content, str):
            total += estimate_tokens(content)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text":
                    total += estimate_tokens(str(part.get("text", "")))
                elif isinstance(part, dict) and part.get("type") == "image_url":
                    total += 280  # standard low/auto image token estimate
    return total


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    """Truncate text cleanly to fit within max_tokens."""
    if max_tokens <= 0 or not text:
        return ""
    enc = _get_encoding()
    if enc is not None:
        tokens = enc.encode(text, disallowed_special=())
        if len(tokens) <= max_tokens:
            return text
        return enc.decode(tokens[:max_tokens]) + "\n...[truncated to fit token budget]"
    approx_chars = max_tokens * 4
    if len(text) <= approx_chars:
        return text
    return text[:approx_chars] + "\n...[truncated to fit token budget]"
