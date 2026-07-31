"""Unit tests for senscritique_call, the whitelisted-operation escape hatch."""

from __future__ import annotations

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from senscritique import Universe

from senscritique_mcp.server import build_server
from senscritique_mcp.tools.dispatch import WHITELIST

from .fakes import (
    FakeAuthClient,
    FakeClient,
    call_tool,
    install_fake_auth_client,
    install_fake_client,
    make_list_item,
    make_list_item_minimal,
    make_list_summary,
    make_review,
    make_versus,
    make_work,
)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    return install_fake_client(
        monkeypatch, "senscritique_mcp.tools.dispatch.get_client"
    )


@pytest.fixture
def fake_auth(monkeypatch: pytest.MonkeyPatch) -> FakeAuthClient:
    return install_fake_auth_client(
        monkeypatch, "senscritique_mcp.tools.dispatch.authenticated_client"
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


# -- versus and my_list_items are always in the catalogue ----------------


def test_versus_and_my_list_items_are_in_the_whitelist() -> None:
    names = {op.name for op in WHITELIST}
    assert "versus" in names
    assert "my_list_items" in names
    # my_list_items must not collide with the existing list_items operation.
    assert "list_items" in names


@pytest.mark.anyio
async def test_the_catalogue_lists_versus_and_my_list_items_unconditionally(
    server: MCPServer[None], fake: FakeClient
) -> None:
    """The two auth-needing operations stay visible even with no credentials.

    A silently missing operation would be harder to debug than a clear
    ToolFailure raised at call time.
    """
    payload = await call_tool(server, "senscritique_call")
    names = {op["name"] for op in payload["operations"]}
    assert "versus" in names
    assert "my_list_items" in names


@pytest.mark.anyio
async def test_versus_without_credentials_fails_naming_the_missing_env(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="no credentials configured"):
        await call_tool(
            server,
            "senscritique_call",
            operation="versus",
            params={"username": "someone"},
        )


@pytest.mark.anyio
async def test_my_list_items_without_credentials_fails_naming_the_missing_env(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="no credentials configured"):
        await call_tool(
            server,
            "senscritique_call",
            operation="my_list_items",
            params={"list_id": 1},
        )


# -- versus -------------------------------------------------------------


@pytest.mark.anyio
async def test_versus_calls_the_authenticated_client_and_serializes_slots(
    server: MCPServer[None], fake_auth: FakeAuthClient
) -> None:
    fake_auth.versus_result = make_versus(
        username="rival", perfect_match=[make_work(1)]
    )

    payload = await call_tool(
        server,
        "senscritique_call",
        operation="versus",
        params={"username": "rival"},
    )

    call = fake_auth.calls_named("versus")[0]
    assert call.args[0] == "rival"
    assert call.args[1] == Universe.MOVIE
    assert payload["username"] == "rival"
    assert [w["id"] for w in payload["perfect_match"]] == [1]
    assert "note" in payload


@pytest.mark.anyio
async def test_versus_keeps_empty_slots_rather_than_dropping_them(
    server: MCPServer[None], fake_auth: FakeAuthClient
) -> None:
    """An empty slot is a result, not a missing field.

    compact() drops empty lists, which is right almost everywhere else in this
    module and wrong here: an agent has to be able to tell "you agree on
    nothing" from "the server did not report that slot". Caught live against a
    real account whose comparison filled only one of the six slots.
    """
    fake_auth.versus_result = make_versus(username="rival", they_like=[make_work(1)])

    payload = await call_tool(
        server,
        "senscritique_call",
        operation="versus",
        params={"username": "rival"},
    )

    assert [work["id"] for work in payload["they_like"]] == [1]
    for slot in (
        "perfect_match",
        "disagreements",
        "their_wishlist",
        "only_you",
        "only_them",
    ):
        assert payload[slot] == [], slot


@pytest.mark.anyio
async def test_versus_passes_a_non_default_universe(
    server: MCPServer[None], fake_auth: FakeAuthClient
) -> None:
    fake_auth.versus_result = make_versus(username="rival")

    await call_tool(
        server,
        "senscritique_call",
        operation="versus",
        params={"username": "rival", "universe": "book"},
    )

    call = fake_auth.calls_named("versus")[0]
    assert call.args[1] == Universe.BOOK


# -- my_list_items --------------------------------------------------------


@pytest.mark.anyio
async def test_my_list_items_calls_list_items_minimal(
    server: MCPServer[None], fake_auth: FakeAuthClient
) -> None:
    fake_auth.list_items_minimal_result = (
        make_list_item_minimal(id=1, position=1, title="Parasite"),
        make_list_item_minimal(id=2, position=2, title="Memories of Murder"),
    )

    payload = await call_tool(
        server,
        "senscritique_call",
        operation="my_list_items",
        params={"list_id": 42},
    )

    assert fake_auth.calls_named("list_items_minimal")[0].args[0] == 42
    assert payload["count"] == 2
    assert [item["title"] for item in payload["items"]] == [
        "Parasite",
        "Memories of Murder",
    ]
