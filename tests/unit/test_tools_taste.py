"""Unit tests for senscritique_taste_comparison."""

from __future__ import annotations

import json

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from senscritique import UserCollectionItem

from senscritique_mcp.server import build_server

from .fakes import (
    FakeClient,
    call_tool,
    install_fake_client,
    make_collection_item,
    make_work,
)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    return install_fake_client(monkeypatch, "senscritique_mcp.crawl.get_client")


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


def _two_collections() -> dict[str, list[UserCollectionItem]]:
    """Two hand-built collections whose comparison figures this test states
    exactly.

    Shared works 1, 2, 3: gaps of 2, 6, and 1 (all distinct, so the sorted
    disagreement order is unambiguous). Only work 3 qualifies as a shared
    love (both rate it 8 or above). Work 4 is a one-sided love for the first
    user, work 5 for the second. Work 6 is shared but rated by only the
    first user, so it counts toward shared_count without entering
    both_rated.
    """
    first = [
        make_collection_item(make_work(1, "Shared A"), user_rating=8),
        make_collection_item(make_work(2, "Shared B"), user_rating=9),
        make_collection_item(make_work(3, "Shared C"), user_rating=9),
        make_collection_item(make_work(4, "First only love"), user_rating=9),
        make_collection_item(make_work(6, "Half rated"), user_rating=5),
    ]
    second = [
        make_collection_item(make_work(1, "Shared A"), user_rating=6),
        make_collection_item(make_work(2, "Shared B"), user_rating=3),
        make_collection_item(make_work(3, "Shared C"), user_rating=8),
        make_collection_item(make_work(5, "Second only love"), user_rating=8),
        make_collection_item(make_work(6, "Half rated"), user_rating=None),
    ]
    return {"bbo8": first, "other": second}


@pytest.mark.anyio
async def test_taste_comparison_computes_shared_and_disagreement_figures(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items_by_username = _two_collections()

    payload = await call_tool(
        server,
        "senscritique_taste_comparison",
        username="bbo8",
        other_username="other",
    )

    assert payload["shared_count"] == 4
    assert payload["only_first_count"] == 1
    assert payload["only_second_count"] == 1
    assert payload["both_rated"] == 3

    assert payload["average_gap"] == 3.0
    assert payload["agreement"] == {
        "percentage": 33,
        "agreeing_count": 1,
        "both_rated_count": 3,
    }

    assert [item["id"] for item in payload["biggest_disagreements"]] == [2, 1, 3]
    assert [item["gap"] for item in payload["biggest_disagreements"]] == [6, 2, 1]

    assert [item["id"] for item in payload["shared_loves"]] == [3]

    assert [item["id"] for item in payload["first_only_loves"]] == [4]
    assert [item["id"] for item in payload["second_only_loves"]] == [5]


@pytest.mark.anyio
async def test_taste_comparison_agreement_is_none_safe_with_no_shared_ratings(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items_by_username = {"bbo8": [], "other": []}

    payload = await call_tool(
        server,
        "senscritique_taste_comparison",
        username="bbo8",
        other_username="other",
    )

    assert payload["agreement"] == {
        "percentage": None,
        "agreeing_count": 0,
        "both_rated_count": 0,
    }
    assert payload["average_gap"] is None
    assert "no works rated by both users" in payload["average_gap_reading"]


@pytest.mark.anyio
async def test_taste_comparison_payload_never_frames_it_as_a_contest(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items_by_username = _two_collections()

    payload = await call_tool(
        server,
        "senscritique_taste_comparison",
        username="bbo8",
        other_username="other",
    )

    text = json.dumps(payload).lower()
    for forbidden in ("duel", "winner", "match"):
        assert forbidden not in text


@pytest.mark.anyio
async def test_taste_comparison_missing_other_username_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="other_username is required"):
        await call_tool(
            server, "senscritique_taste_comparison", username="bbo8", other_username=""
        )
