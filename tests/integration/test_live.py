"""Live checks against senscritique.com, kept out of the default suite.

Run them deliberately::

    uv run pytest tests/integration -m integration

They exist to catch the failures unit tests structurally cannot: a GraphQL
contract that moved, a serializer that assumed a field the API stopped
sending, and the stdio transport itself. Every test here spends real,
rate-limited requests (one per 2.5 s), so the set stays small on purpose.
"""

from __future__ import annotations

import json
import sys
from typing import Any

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client
from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult

from senscritique_mcp.server import build_server

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

# A famous work, unlikely to be deleted: Dune (2021).
DUNE_ID = 24698928


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


async def call(server: MCPServer[None], name: str, args: dict[str, Any]) -> Any:
    """Call a tool the way a client does and parse its JSON answer."""
    result = await server.call_tool(name, args)
    assert isinstance(result, CallToolResult), f"{name} asked for more input"
    assert not result.is_error, result.content
    assert result.content, f"{name} returned no content"
    text = getattr(result.content[0], "text", "")
    return json.loads(text)


async def test_search_returns_works_with_absolute_urls(
    server: MCPServer[None],
) -> None:
    payload = await call(
        server,
        "senscritique_search",
        {"query": "dune", "universe": "movie", "limit": 3},
    )
    assert payload["count"] > 0
    for work in payload["results"]:
        assert work["universe"] == "movie"
        assert work["url"].startswith("https://www.senscritique.com/")


async def test_work_details_accepts_an_id_and_a_url(server: MCPServer[None]) -> None:
    by_id = await call(server, "senscritique_work", {"work": DUNE_ID})
    by_url = await call(server, "senscritique_work", {"work": by_id["url"]})
    assert by_id["id"] == by_url["id"] == DUNE_ID
    assert by_id["title"]
    assert "cast" not in by_id, "basic detail must not carry the heavy blocks"


async def test_full_detail_adds_the_heavy_blocks(server: MCPServer[None]) -> None:
    payload = await call(
        server, "senscritique_work", {"work": DUNE_ID, "detail": "full"}
    )
    assert payload["cast"], "a film this famous has a credited cast"
    assert payload["rating_histogram"]["counts_by_score"]


async def test_genres_answer_with_ids_the_filters_accept(
    server: MCPServer[None],
) -> None:
    payload = await call(
        server, "senscritique_browse", {"kind": "genres", "universe": "movie"}
    )
    assert payload["count"] > 0
    assert all(isinstance(genre["id"], int) for genre in payload["items"])


async def test_topchart_is_ranked_from_one(server: MCPServer[None]) -> None:
    payload = await call(
        server,
        "senscritique_browse",
        {"kind": "topchart", "universe": "movie", "limit": 3},
    )
    assert [entry["position"] for entry in payload["items"]] == [1, 2, 3]


async def test_unknown_user_fails_with_a_named_error(server: MCPServer[None]) -> None:
    from mcp.server.mcpserver.exceptions import ToolError

    with pytest.raises(ToolError, match="user_not_found"):
        await server.call_tool(
            "senscritique_collection",
            {"username": "definitely_not_a_real_user_xyz_123"},
        )


async def test_stdio_session_is_not_corrupted_by_logging() -> None:
    """The library logs on stdout by default, which is the MCP wire.

    This is the regression test for that: it runs the real process with debug
    logging on and expects a clean handshake.
    """
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "senscritique_mcp"],
        env={"LOG_LEVEL": "DEBUG", "PATH": "/usr/bin:/bin"},
    )
    async with (
        stdio_client(params) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        names = {tool.name for tool in tools.tools}
        assert "senscritique_search" in names
        prompts = await session.list_prompts()
        assert {prompt.name for prompt in prompts.prompts} >= {"watch-tonight"}
