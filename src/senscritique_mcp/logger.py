"""Structured logging, on stderr only.

Under the stdio transport, stdout carries the MCP wire protocol: a single stray
line printed there corrupts the session. Every handler here is therefore bound
to stderr, and nothing in this package may ever ``print()``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from sys import stderr, stdout
from typing import Any

from pythonjsonlogger.json import JsonFormatter

from .config import LOG_LEVEL


class CustomJsonFormatter(JsonFormatter):
    """JSON formatter that adds an ISO-8601 timestamp and a normalized level."""

    def add_fields(
        self,
        log_record: dict[str, Any],
        record: logging.LogRecord,
        message_dict: dict[str, Any],
    ) -> None:
        super().add_fields(log_record, record, message_dict)
        if not log_record.get("timestamp"):
            log_record["timestamp"] = datetime.now(UTC).isoformat()
        if log_record.get("level"):
            log_record["level"] = log_record["level"].upper()
        else:
            log_record["level"] = record.levelname


def redirect_stdout_handlers_to_stderr() -> None:
    """Rebind every stdout stream handler in the process onto stderr.

    The ``senscritique`` library configures its own loggers on stdout at import
    time, which would interleave JSON log lines with MCP frames. Call this once
    at startup, after the library has been imported.
    """
    manager = logging.Logger.manager
    loggers: list[logging.Logger] = [logging.getLogger()]
    loggers.extend(
        item for item in manager.loggerDict.values() if isinstance(item, logging.Logger)
    )
    for logger in loggers:
        for handler in logger.handlers:
            if isinstance(handler, logging.StreamHandler) and handler.stream is stdout:
                handler.setStream(stderr)


def build_logger(name: str) -> logging.Logger:
    """Return a configured logger named ``name``, writing to stderr."""
    logger = logging.getLogger(name)
    logger.setLevel(LOG_LEVEL)

    if not logger.handlers:
        handler = logging.StreamHandler(stderr)
        handler.setFormatter(
            CustomJsonFormatter("%(timestamp)s %(level)s %(name)s %(message)s")
        )
        handler.setLevel(LOG_LEVEL)
        logger.addHandler(handler)
    return logger
