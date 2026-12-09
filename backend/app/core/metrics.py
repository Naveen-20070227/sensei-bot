"""Lightweight in-process observability counters and latency summaries."""

from __future__ import annotations

import threading
from collections import defaultdict
from typing import Any, Dict


class MetricsRegistry:
    """Thread-safe metrics registry for request, provider, context, DB, and rate-limit telemetry."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: Dict[str, int] = defaultdict(int)
        self._latency_sum_ms: Dict[str, float] = defaultdict(float)
        self._latency_count: Dict[str, int] = defaultdict(int)

    def inc(self, name: str, value: int = 1) -> None:
        with self._lock:
            self._counters[name] += value

    def observe_ms(self, name: str, duration_ms: float) -> None:
        with self._lock:
            self._latency_sum_ms[name] += float(duration_ms)
            self._latency_count[name] += 1

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            avg_latencies = {
                k: round(self._latency_sum_ms[k] / max(1, self._latency_count[k]), 2)
                for k in self._latency_count
            }
            return {
                "counters": dict(self._counters),
                "avg_latencies_ms": avg_latencies,
                "observations": dict(self._latency_count),
            }
