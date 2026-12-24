"""Structured logging setup.

Emits JSON lines to stdout/stderr so logs are greppable and, for the CLI,
human-readable via a plain formatter when SCOUT_LOG_FORMAT=plain.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Any

_SECRET_KEYS = {"api_key", "groq_api_key", "tavily_api_key", "authorization"}


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "extra_fields", None)
        if extra:
            for k, v in extra.items():
                if k.lower() in _SECRET_KEYS:
                    continue
                payload[k] = v
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


class _PlainFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        base = f"[{record.levelname:<8}] {record.name}: {record.getMessage()}"
        extra = getattr(record, "extra_fields", None)
        if extra:
            safe = {k: v for k, v in extra.items() if k.lower() not in _SECRET_KEYS}
            if safe:
                base += f" | {safe}"
        return base


def configure_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger("scoutai")
    if root.handlers:
        return  # already configured
    root.setLevel(level)
    handler = logging.StreamHandler(sys.stdout)
    fmt = os.environ.get("SCOUT_LOG_FORMAT", "plain")
    handler.setFormatter(_JsonFormatter() if fmt == "json" else _PlainFormatter())
    root.addHandler(handler)
    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"scoutai.{name}")


def log_extra(logger: logging.Logger, level: int, message: str, **fields: Any) -> None:
    logger.log(level, message, extra={"extra_fields": fields})
