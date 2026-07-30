"""Unit tests for server assembly and tool registration.

This is the regression test for a bad ``Annotated`` parameter: the SDK builds
each tool's input schema from the function signature, and a malformed one
raises when the server is asked to list its tools rather than at import time.
"""

from __future__ import annotations

from typing import Any

import pytest

from senscritique_mcp.server import build_server


@pytest.mark.anyio
async def test_build_server_registers_tools_prefixed_senscritique() -> None:
    server = build_server()
    tools = await server.list_tools()

    assert tools, "expected at least one tool to be registered"
    for tool in tools:
        assert tool.name.startswith("senscritique_")


@pytest.mark.anyio
async def test_every_registered_tools_input_schema_builds() -> None:
    server = build_server()
    tools = await server.list_tools()

    for tool in tools:
        schema = tool.input_schema
        assert isinstance(schema, dict)
        assert schema.get("type") == "object"
        assert "properties" in schema


@pytest.mark.anyio
async def test_registered_tools_carry_descriptions_agents_can_read() -> None:
    server = build_server()
    tools = await server.list_tools()

    for tool in tools:
        assert tool.description, f"{tool.name} is missing a description"


@pytest.mark.anyio
async def test_known_tools_expose_their_documented_parameters() -> None:
    """Spot-check the tools that exist without assuming an exact roster.

    Other agents are still writing sibling tool modules, so this only asserts
    on tools that are actually registered at test time.
    """
    server = build_server()
    tools = {tool.name: tool for tool in await server.list_tools()}

    expected_parameters: dict[str, set[str]] = {
        "senscritique_search": {"query", "universe", "limit", "offset"},
        "senscritique_work": {"work", "detail"},
        "senscritique_work_opinions": {"work", "kind", "limit", "offset"},
    }

    for name, expected in expected_parameters.items():
        if name not in tools:
            continue
        properties: dict[str, Any] = tools[name].input_schema["properties"]
        assert expected <= properties.keys()
