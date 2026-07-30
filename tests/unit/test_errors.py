"""Unit tests for error classification and the ``guard`` decorator."""

from __future__ import annotations

import inspect
from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from senscritique.errors import (
    GraphQLError,
    ParseError,
    RateLimitedError,
    TransportError,
    UserNotFoundError,
)

from senscritique_mcp.errors import ToolFailure, as_tool_error, classify, guard


def test_classify_tool_failure_keeps_its_own_kind() -> None:
    exc = ToolFailure("bad argument", kind="invalid_request")
    assert classify(exc) == ("invalid_request", "ToolFailure")


def test_classify_user_not_found() -> None:
    assert classify(UserNotFoundError("nobody")) == (
        "user_not_found",
        "UserNotFoundError",
    )


def test_classify_rate_limited() -> None:
    assert classify(RateLimitedError("slow down")) == (
        "rate_limited",
        "RateLimitedError",
    )


def test_classify_transport_error() -> None:
    assert classify(TransportError("boom")) == ("transport", "TransportError")


def test_classify_parse_error_with_unknown_id_marker() -> None:
    exc = ParseError("root object missing (unknown id?)")
    assert classify(exc) == ("not_found", "ParseError")


def test_classify_parse_error_without_marker() -> None:
    exc = ParseError("unexpected shape")
    assert classify(exc) == ("bad_shape", "ParseError")


def test_classify_graphql_error() -> None:
    exc = GraphQLError("rejected", errors=[{"message": "nope"}])
    assert classify(exc) == ("bad_shape", "GraphQLError")


def test_classify_value_error() -> None:
    assert classify(ValueError("not a number")) == ("invalid_request", "ValueError")


def test_classify_unknown_exception_is_internal() -> None:
    assert classify(RuntimeError("unexpected")) == ("internal", "RuntimeError")


def test_as_tool_error_carries_kind_and_exception_name() -> None:
    exc = as_tool_error(UserNotFoundError("nobody"))
    assert isinstance(exc, ToolError)
    assert str(exc).startswith("[user_not_found/UserNotFoundError]")


def test_as_tool_error_rate_limited_message() -> None:
    exc = as_tool_error(RateLimitedError("slow down"))
    assert "rate limiting" in str(exc)


def test_as_tool_error_transport_with_status_code() -> None:
    exc = as_tool_error(TransportError("boom", status_code=503))
    assert "HTTP 503" in str(exc)


def test_as_tool_error_transport_without_status_code() -> None:
    exc = as_tool_error(TransportError("connection reset"))
    assert "Could not reach SensCritique" in str(exc)
    assert "connection reset" in str(exc)


def test_as_tool_error_parse_error_with_unknown_id_marker() -> None:
    exc = as_tool_error(ParseError("(unknown id?)"))
    assert "Not found on SensCritique" in str(exc)


def test_as_tool_error_graphql_error() -> None:
    exc = as_tool_error(GraphQLError("bad query", errors=[]))
    assert "SensCritique rejected the query" in str(exc)


def test_as_tool_error_falls_back_to_str_of_exception() -> None:
    exc = as_tool_error(ToolFailure("unknown universe 'podcast'"))
    assert str(exc) == "[invalid_request/ToolFailure] unknown universe 'podcast'"


@pytest.mark.anyio
async def test_guard_lets_a_normal_return_through_untouched() -> None:
    @guard
    async def fn(x: int, y: str = "default") -> dict[str, Any]:
        return {"x": x, "y": y}

    result = await fn(1, y="hi")
    assert result == {"x": 1, "y": "hi"}


@pytest.mark.anyio
async def test_guard_converts_a_raised_library_error() -> None:
    @guard
    async def fn() -> dict[str, Any]:
        raise UserNotFoundError("nobody")

    with pytest.raises(ToolError) as excinfo:
        await fn()
    assert "user_not_found" in str(excinfo.value)


@pytest.mark.anyio
async def test_guard_converts_a_raised_tool_failure() -> None:
    @guard
    async def fn() -> dict[str, Any]:
        raise ToolFailure("bad input", kind="invalid_request")

    with pytest.raises(ToolError) as excinfo:
        await fn()
    assert "invalid_request" in str(excinfo.value)


def test_guard_leaves_the_wrapped_functions_signature_intact() -> None:
    async def fn(x: int, y: str = "default", *, z: bool = False) -> dict[str, Any]:
        return {}

    wrapped = guard(fn)

    assert inspect.signature(wrapped) == inspect.signature(fn)
