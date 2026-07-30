"""Unit tests for senscritique_call, the whitelisted-operation escape hatch."""

from __future__ import annotations

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from senscritique_mcp.server import build_server
from senscritique_mcp.tools.dispatch import WHITELIST

from .fakes import (
    FakeClient,
    call_tool,
    install_fake_client,
    make_list_item,
    make_list_summary,
    make_review,
    make_work,
)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    return install_fake_client(
        monkeypatch, "senscritique_mcp.tools.dispatch.get_client"
    )


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


# -- the catalogue -----------------------------------------------------


@pytest.mark.anyio
async def test_no_operation_returns_the_catalogue(
    server: MCPServer[None], fake: FakeClient
) -> None:
    payload = await call_tool(server, "senscritique_call")

    assert payload["operations"], "expected at least one whitelisted operation"
    for op in payload["operations"]:
        assert op["name"]
        assert op["summary"]
        assert "params" in op


@pytest.mark.anyio
async def test_unknown_operation_returns_the_catalogue_with_a_message(
    server: MCPServer[None], fake: FakeClient
) -> None:
    payload = await call_tool(server, "senscritique_call", operation="nonexistent")

    assert payload["requested"] == "nonexistent"
    assert "message" in payload
    assert payload["operations"]


def test_no_operation_name_ends_in_all() -> None:
    """A senscritique_call operation must never trigger an unbounded crawl."""
    for op in WHITELIST:
        assert not op.name.endswith("_all"), op.name


# -- param validation ----------------------------------------------------


@pytest.mark.anyio
async def test_unknown_param_fails_naming_it(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="unknown param 'bogus'"):
        await call_tool(
            server,
            "senscritique_call",
            operation="list_details",
            params={"id": 1, "bogus": 2},
        )


@pytest.mark.anyio
async def test_missing_required_param_fails_naming_it(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="missing required param 'id'"):
        await call_tool(
            server, "senscritique_call", operation="list_details", params={}
        )


@pytest.mark.anyio
async def test_wrong_typed_param_fails_naming_it(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="param 'query' for operation 'search_users'"):
        await call_tool(
            server,
            "senscritique_call",
            operation="search_users",
            params={"query": 123},
        )


# -- dispatching to an operation -----------------------------------------


@pytest.mark.anyio
async def test_a_paginated_operation_returns_the_listing_envelope(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.list_items_items = [make_list_item(make_work(i)) for i in range(5)]

    payload = await call_tool(
        server,
        "senscritique_call",
        operation="list_items",
        params={"id": 1, "limit": 2, "offset": 1},
    )

    assert [item["id"] for item in payload["items"]] == [1, 2]
    assert payload["count"] == 2
    assert payload["has_more"] is True
    assert payload["next_offset"] == 3


@pytest.mark.anyio
async def test_a_single_item_operation_returns_the_object_directly(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.list_details_result = make_list_summary(id=1, label="My List")

    payload = await call_tool(
        server, "senscritique_call", operation="list_details", params={"id": 1}
    )

    assert payload["id"] == 1
    assert payload["label"] == "My List"
    assert "items" not in payload


@pytest.mark.anyio
async def test_id_param_accepts_a_numeric_id(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.review_result = make_review(id=123)

    await call_tool(server, "senscritique_call", operation="review", params={"id": 123})

    assert fake.calls_named("review")[0].args[0] == 123


@pytest.mark.anyio
async def test_id_param_accepts_a_senscritique_url(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.review_result = make_review(id=123)
    url = "https://www.senscritique.com/film/work/critique/123"

    await call_tool(server, "senscritique_call", operation="review", params={"id": url})

    assert fake.calls_named("review")[0].args[0] == url
