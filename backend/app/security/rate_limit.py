"""Pluggable sliding-window rate limiting with local in-memory and atomic Redis backends."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import ssl
import time
import uuid
from abc import ABC, abstractmethod
from collections import defaultdict, deque
from typing import Deque, Dict, Optional, Sequence
from urllib.parse import urlparse

from fastapi import Request

from app.core.exceptions import RateLimitError, ServiceUnavailableError
from app.core.metrics import MetricsRegistry

logger = logging.getLogger(__name__)

# Atomic Redis sliding-window script:
# KEYS[1] = bucket key
# ARGV[1] = now_ms, ARGV[2] = cutoff_ms, ARGV[3] = window_ms, ARGV[4] = max_requests, ARGV[5] = member_id
_REDIS_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local cutoff_ms = tonumber(ARGV[2])
local window_ms = tonumber(ARGV[3])
local max_req = tonumber(ARGV[4])
local member = ARGV[5]

redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff_ms)
local count = redis.call('ZCARD', key)
if count >= max_req then
  redis.call('PEXPIRE', key, window_ms)
  return 0
end
redis.call('ZADD', key, now_ms, member)
redis.call('PEXPIRE', key, window_ms)
return 1
"""


class RateLimitBackendUnavailable(Exception):
    """Raised when a shared rate-limiting backend cannot be reached or fails."""


class RateLimiterBackend(ABC):
    """Abstract async rate limiter backend."""

    @abstractmethod
    async def allow(self, key: str, max_requests: int, window_seconds: int) -> bool:
        """Return True if allowed, False if rate limit exceeded."""

    async def ping(self) -> bool:
        return True


class InMemoryRateLimiter(RateLimiterBackend):
    """Async-safe single-process sliding-window rate limiter for dev and tests."""

    def __init__(self) -> None:
        self._buckets: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def allow(self, key: str, max_requests: int, window_seconds: int) -> bool:
        if max_requests <= 0:
            return True
        now = time.monotonic()
        cutoff = now - window_seconds
        async with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                return False
            bucket.append(now)
            # Opportunistically prune stale empty buckets to keep memory bounded
            if len(self._buckets) > 2048:
                stale = [k for k, dq in self._buckets.items() if not dq or dq[-1] < cutoff]
                for k in stale[:512]:
                    self._buckets.pop(k, None)
            return True


def _encode_resp_command(*parts: str) -> bytes:
    buf = [f"*{len(parts)}\r\n".encode("ascii")]
    for part in parts:
        raw = part.encode("utf-8")
        buf.append(f"${len(raw)}\r\n".encode("ascii"))
        buf.append(raw + b"\r\n")
    return b"".join(buf)


async def _read_resp_reply(reader: asyncio.StreamReader) -> object:
    line = await reader.readline()
    if not line:
        raise RateLimitBackendUnavailable("Redis closed connection unexpectedly.")
    prefix = line[:1]
    body = line[1:].rstrip(b"\r\n")
    if prefix == b"+":
        return body.decode("utf-8", errors="replace")
    if prefix == b"-":
        raise RateLimitBackendUnavailable(body.decode("utf-8", errors="replace"))
    if prefix == b":":
        return int(body)
    if prefix == b"$":
        length = int(body)
        if length == -1:
            return None
        data = await reader.readexactly(length + 2)
        return data[:-2].decode("utf-8", errors="replace")
    if prefix == b"*":
        count = int(body)
        if count == -1:
            return None
        return [await _read_resp_reply(reader) for _ in range(count)]
    raise RateLimitBackendUnavailable(f"Unsupported RESP prefix: {prefix!r}")


class RedisRateLimiter(RateLimiterBackend):
    """Shared atomic sliding-window rate limiter backed by Redis Lua EVAL over RESP2."""

    def __init__(self, redis_url: str, *, timeout_seconds: float = 1.5) -> None:
        self.redis_url = redis_url
        self.timeout_seconds = timeout_seconds
        parsed = urlparse(redis_url)
        if parsed.scheme not in {"redis", "rediss"} or not parsed.hostname:
            raise ValueError(f"Invalid REDIS_URL: {redis_url}")
        self.host = parsed.hostname
        self.port = parsed.port or 6379
        self.password = parsed.password
        self.username = parsed.username
        self.use_tls = parsed.scheme == "rediss"
        db_str = (parsed.path or "").lstrip("/")
        self.db_index = int(db_str) if db_str.isdigit() else 0

    async def _send_commands(self, *commands: tuple[str, ...]) -> object:
        ssl_ctx = ssl.create_default_context() if self.use_tls else None
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port, ssl=ssl_ctx),
                timeout=self.timeout_seconds,
            )
        except Exception as exc:
            raise RateLimitBackendUnavailable(f"Redis connect error: {exc}") from exc

        try:
            if self.password:
                auth_cmd = (
                    ("AUTH", self.username, self.password)
                    if self.username
                    else ("AUTH", self.password)
                )
                writer.write(_encode_resp_command(*auth_cmd))
                await writer.drain()
                await asyncio.wait_for(_read_resp_reply(reader), timeout=self.timeout_seconds)

            if self.db_index:
                writer.write(_encode_resp_command("SELECT", str(self.db_index)))
                await writer.drain()
                await asyncio.wait_for(_read_resp_reply(reader), timeout=self.timeout_seconds)

            last_reply: object = None
            for cmd in commands:
                writer.write(_encode_resp_command(*cmd))
                await writer.drain()
                last_reply = await asyncio.wait_for(
                    _read_resp_reply(reader), timeout=self.timeout_seconds
                )
            return last_reply
        except RateLimitBackendUnavailable:
            raise
        except Exception as exc:
            raise RateLimitBackendUnavailable(f"Redis command error: {exc}") from exc
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def ping(self) -> bool:
        try:
            reply = await self._send_commands(("PING",))
            return str(reply).upper() == "PONG"
        except Exception:
            return False

    async def allow(self, key: str, max_requests: int, window_seconds: int) -> bool:
        if max_requests <= 0:
            return True
        now_ms = int(time.time() * 1000)
        window_ms = int(window_seconds * 1000)
        cutoff_ms = now_ms - window_ms
        member = f"{now_ms}-{uuid.uuid4().hex[:10]}"
        reply = await self._send_commands(
            (
                "EVAL",
                _REDIS_SLIDING_WINDOW_LUA,
                "1",
                f"sensei:rl:{key}",
                str(now_ms),
                str(cutoff_ms),
                str(window_ms),
                str(max_requests),
                member,
            )
        )
        return int(reply or 0) == 1


class PolicyRateLimiter:
    """Enforces route-specific rate-limit policies with explicit fail-open/fail-closed behavior."""

    def __init__(
        self,
        *,
        backend: RateLimiterBackend,
        fallback_backend: Optional[InMemoryRateLimiter] = None,
        metrics: Optional[MetricsRegistry] = None,
    ) -> None:
        self.backend = backend
        self.fallback_backend = fallback_backend or InMemoryRateLimiter()
        self.metrics = metrics

    async def enforce(
        self,
        *,
        policy: str,
        key: str,
        max_requests: int,
        window_seconds: int,
        fail_open: bool,
    ) -> None:
        scoped_key = f"{policy}:{key}"
        try:
            allowed = await self.backend.allow(scoped_key, max_requests, window_seconds)
        except RateLimitBackendUnavailable as exc:
            if self.metrics:
                self.metrics.inc(f"rate_limit.{policy}.backend_error")
            logger.warning(
                "Rate-limit backend unavailable policy=%s fail_open=%s err=%s",
                policy,
                fail_open,
                exc,
            )
            if not fail_open:
                raise ServiceUnavailableError(
                    "Rate limiting service is temporarily unavailable."
                ) from exc
            # Fail-open uses local per-worker fallback rather than silently disabling protection
            if self.metrics:
                self.metrics.inc(f"rate_limit.{policy}.fallback")
            allowed = await self.fallback_backend.allow(scoped_key, max_requests, window_seconds)

        if not allowed:
            if self.metrics:
                self.metrics.inc(f"rate_limit.{policy}.blocked")
            raise RateLimitError()
        if self.metrics:
            self.metrics.inc(f"rate_limit.{policy}.allowed")


def _ip_matches_trusted(client_ip: str, trusted_proxies: Sequence[str]) -> bool:
    if "*" in trusted_proxies:
        return True
    try:
        addr = ipaddress.ip_address(client_ip)
    except ValueError:
        return client_ip in trusted_proxies
    for entry in trusted_proxies:
        try:
            if "/" in entry:
                if addr in ipaddress.ip_network(entry, strict=False):
                    return True
            elif addr == ipaddress.ip_address(entry):
                return True
        except ValueError:
            if client_ip == entry:
                return True
    return False


def extract_client_ip(request: Request, trusted_proxies: Sequence[str]) -> str:
    """Resolve client IP safely, honoring proxy headers only when direct peer is trusted."""
    peer_ip = request.client.host if request.client else "unknown"
    if not peer_ip or peer_ip == "unknown":
        return "unknown"
    if _ip_matches_trusted(peer_ip, trusted_proxies):
        xff = request.headers.get("x-forwarded-for")
        if xff:
            hops = [h.strip() for h in xff.split(",") if h.strip()]
            # Walk from right to left skipping trusted proxies to prevent client-spoofed left hops
            for hop in reversed(hops):
                if not _ip_matches_trusted(hop, trusted_proxies):
                    return hop
            if hops:
                return hops[0]
        real_ip = request.headers.get("x-real-ip")
        if real_ip and real_ip.strip():
            return real_ip.strip()
    return peer_ip
