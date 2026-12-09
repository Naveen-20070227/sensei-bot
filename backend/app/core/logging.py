"""Structured logging with correlation IDs and secret/private-payload redaction."""

from __future__ import annotations

import contextvars
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional

_correlation_id_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "correlation_id", default=None
)

_SECRET_PATTERN = re.compile(
    r"(Bearer\s+[A-Za-z0-9._-]+|sk-or-v1-[A-Za-z0-9]+|sensei_(?:access|csrf)_token=[^;\s]+)",
    re.IGNORECASE,
)


def set_correlation_id(cid: Optional[str]) -> contextvars.Token[Optional[str]]:
    return _correlation_id_var.set(cid)


def reset_correlation_id(token: contextvars.Token[Optional[str]]) -> None:
    _correlation_id_var.reset(token)


def get_correlation_id() -> Optional[str]:
    return _correlation_id_var.get()


def redact_sensitive(text: str) -> str:
    """Mask bearer tokens, session cookies, and API keys in log strings."""
    return _SECRET_PATTERN.sub("[REDACTED]", text)


class StructuredJsonFormatter(logging.Formatter):
    """Emit compact structured JSON log records without leaking secrets or chat content."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive(record.getMessage()),
        }
        cid = getattr(record, "correlation_id", None) or get_correlation_id()
        if cid:
            payload["correlation_id"] = cid
        for field in (
            "user_id",
            "conversation_id",
            "run_id",
            "memory_id",
            "action",
            "method",
            "path",
            "status_code",
            "latency_ms",
            "ttft_ms",
            "provider_ms",
            "context_assembly_ms",
        ):
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else "Exception"
        return json.dumps(payload, ensure_ascii=True)


def configure_logging(level_name: str = "INFO") -> None:
    """Configure root logger for structured backend logs."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    handler = logging.StreamHandler()
    handler.setFormatter(StructuredJsonFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level)
