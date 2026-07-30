"""Unit tests for logger construction and the stdout-to-stderr redirect.

Under the stdio transport, stdout carries the MCP wire protocol, so a
regression here would silently corrupt every session.
"""

from __future__ import annotations

import logging
from sys import stderr, stdout

from senscritique_mcp.logger import build_logger, redirect_stdout_handlers_to_stderr


def test_build_logger_returns_configured_logger() -> None:
    logger = build_logger("test-logger")

    assert isinstance(logger, logging.Logger)
    assert logger.name == "test-logger"
    assert logger.handlers, "expected at least one handler to be attached"


def test_build_logger_writes_to_stderr_not_stdout() -> None:
    logger = build_logger("test-logger-stderr")

    assert len(logger.handlers) == 1
    handler = logger.handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    assert handler.stream is stderr
    assert handler.stream is not stdout


def test_build_logger_does_not_duplicate_handlers() -> None:
    first = build_logger("test-logger-dedup")
    second = build_logger("test-logger-dedup")

    assert first is second
    assert len(second.handlers) == 1


def test_redirect_stdout_handlers_to_stderr_moves_a_stdout_handler() -> None:
    logger = logging.getLogger("test-logger-redirect")
    logger.handlers.clear()
    handler = logging.StreamHandler(stdout)
    logger.addHandler(handler)

    try:
        assert handler.stream is stdout
        redirect_stdout_handlers_to_stderr()
        assert handler.stream is stderr
    finally:
        logger.removeHandler(handler)


def test_redirect_stdout_handlers_to_stderr_leaves_stderr_handlers_alone() -> None:
    logger = logging.getLogger("test-logger-redirect-noop")
    logger.handlers.clear()
    handler = logging.StreamHandler(stderr)
    logger.addHandler(handler)

    try:
        redirect_stdout_handlers_to_stderr()
        assert handler.stream is stderr
    finally:
        logger.removeHandler(handler)
