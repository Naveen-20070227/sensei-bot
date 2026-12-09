"""Structured logging with secret and private-payload redaction."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict

_SECRET_PATTERN = re.compile(r"(Bearer\s+[A-Za-z0-9._-]+|sk-or-v1-[A-Za-z0-9]+)", re.IGNORECASE)


def redact_sensitive(text: str) -> str:
    """Mask bearer tokens and API keys in log strings."""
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
        for field in ("user_id", "conversation_id", "run_id", "status_code", "latency_ms"):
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
