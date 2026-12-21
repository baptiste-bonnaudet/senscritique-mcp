"""Unit tests for the user tools: profile, collection paging, and summary."""

from __future__ import annotations

import datetime

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from senscritique import CollectionAction, CollectionSort, Universe, UserCollectionItem

from senscritique_mcp.config import ENV_USERNAME, ENV_USERNAME_FALLBACK
from senscritique_mcp.server import build_server

from .fakes import (
    FakeClient,
    call_tool,
    install_fake_client,
    make_collection_item,
    make_user_profile,
    make_work,
)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    return install_fake_client(
        monkeypatch,
        "senscritique_mcp.tools.users.get_client",
        "senscritique_mcp.crawl.get_client",
    )


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


@pytest.fixture(autouse=True)
def _no_default_user(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test starts with no configured Default User unless it sets one."""
    monkeypatch.delenv(ENV_USERNAME, raising=False)
    monkeypatch.delenv(ENV_USERNAME_FALLBACK, raising=False)


# -- senscritique_user_profile --------------------------------------------


@pytest.mark.anyio
async def test_profile_falls_back_to_the_default_user(
    server: MCPServer[None], fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_USERNAME, "bbo8")
    fake.user_profile_result = make_user_profile(username="bbo8")

    payload = await call_tool(server, "senscritique_user_profile")

    assert fake.calls_named("user_profile")[0].args[0] == "bbo8"
    assert payload["username"] == "bbo8"


@pytest.mark.anyio
async def test_profile_fails_with_no_username_and_no_default_user(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="no username given"):
        await call_tool(server, "senscritique_user_profile")


# -- senscritique_collection: status, universe, sort mapping ---------------


@pytest.mark.anyio
async def test_collection_maps_friendly_status_and_sort_onto_library_enums(
    server: MCPServer[None], fake: FakeClient
) -> None:
    await call_tool(
        server,
        "senscritique_collection",
        username="bbo8",
        universe="tv-show",
        status="seen",
        sort="user_rating",
    )

    call = fake.calls_named("collection")[0]
    assert call.args == ("bbo8", Universe.TV_SHOW, CollectionAction.DONE)
    assert call.kwargs["order"] == CollectionSort.USER_RATING_DESC


# -- senscritique_collection: paging ---------------------------------------


@pytest.mark.anyio
async def test_collection_pages_mid_collection(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items = [make_collection_item(work=make_work(i)) for i in range(5)]

    payload = await call_tool(
        server, "senscritique_collection", username="bbo8", limit=2, offset=1
    )

    assert [item["id"] for item in payload["items"]] == [1, 2]
    assert payload["count"] == 2
    assert payload["has_more"] is True
    assert payload["next_offset"] == 3


@pytest.mark.anyio
async def test_collection_pages_to_the_end(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items = [make_collection_item(work=make_work(i)) for i in range(3)]

    payload = await call_tool(
        server, "senscritique_collection", username="bbo8", limit=5, offset=1
    )

    assert [item["id"] for item in payload["items"]] == [1, 2]
    assert payload["count"] == 2
    assert payload["has_more"] is False
    assert payload["next_offset"] is None


@pytest.mark.anyio
async def test_collection_offset_past_the_cap_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    """The refusal has to name the summary tool, not just the bound.

    The schema deliberately carries no upper bound on offset so this message
    reaches the agent instead of a bare pydantic one.
    """
    with pytest.raises(ToolError, match="senscritique_collection_summary"):
        await call_tool(server, "senscritique_collection", username="bbo8", offset=1001)
    assert not fake.calls, "a rejected offset must not reach the API"


# -- senscritique_collection_summary ---------------------------------------


def _summary_items() -> list[UserCollectionItem]:
    """Five hand-built collection items with numbers this test states exactly.

    A, B, C, E carry both a user rating and a site rating; D carries neither,
    to prove the aggregates ignore it. Two items (A, E) share a date, to
    exercise the stable sort of ``recent``.
    """
    work_a = make_work(1, "A", year=1994, rating=8.0)
    work_b = make_work(2, "B", year=2005, rating=6.0)
    work_c = make_work(3, "C", year=1994, rating=7.0)
    work_d = make_work(4, "D", year=2010, rating=None)
    work_e = make_work(5, "E", year=1994, rating=5.0)
    return [
        make_collection_item(
            work_a, user_rating=9, date_done=datetime.date(2023, 5, 1)
        ),
        make_collection_item(
            work_b, user_rating=4, date_done=datetime.date(2023, 6, 1)
        ),
        make_collection_item(
            work_c, user_rating=7, date_done=datetime.date(2022, 1, 1)
        ),
        make_collection_item(work_d, user_rating=None, date_done=None),
        make_collection_item(
            work_e, user_rating=10, date_done=datetime.date(2023, 5, 1)
        ),
    ]


@pytest.mark.anyio
async def test_collection_summary_computes_its_aggregates_exactly(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items = _summary_items()

    payload = await call_tool(
        server, "senscritique_collection_summary", username="bbo8"
    )

    assert payload["works_counted"] == 5
    assert payload["complete"] is True
    assert payload["truncated"] is False
    assert "note" not in payload

    assert payload["rated_count"] == 4
    assert payload["average_user_rating"] == 7.5
    assert payload["rating_distribution"] == {"4": 1, "7": 1, "9": 1, "10": 1}

    assert payload["harshness"] == 1.0
    assert payload["works_compared"] == 4
    assert "1.00" in payload["harshness_reading"]
    assert "more generous than the crowd" in payload["harshness_reading"]

    assert payload["decades"] == {"1990s": 3, "2000s": 1, "2010s": 1}
    assert payload["years_active"] == {"2023": 3, "2022": 1}

    assert [item["id"] for item in payload["recent"]] == [2, 1, 5, 3]
    assert [item["id"] for item in payload["favourites"]] == [5, 1, 3, 2]

    divergent = payload["most_divergent"]
    assert [item["id"] for item in divergent] == [5, 2, 1, 3]
    assert [item["gap"] for item in divergent] == [5.0, -2.0, 1.0, 0.0]


@pytest.mark.anyio
async def test_collection_summary_negative_harshness_reads_harsher_than_the_crowd(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items = [
        make_collection_item(
            make_work(1, "A", rating=9.0), user_rating=2, date_done=None
        )
    ]

    payload = await call_tool(
        server, "senscritique_collection_summary", username="bbo8"
    )

    assert payload["harshness"] == -7.0
    assert "harsher than the crowd" in payload["harshness_reading"]


@pytest.mark.anyio
async def test_collection_summary_truncated_walk_sets_the_note(
    server: MCPServer[None], fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("senscritique_mcp.crawl.max_collection_items", lambda: 3)
    monkeypatch.setattr("senscritique_mcp.tools.users.max_collection_items", lambda: 3)
    fake.collection_items = [make_collection_item(make_work(i)) for i in range(10)]

    payload = await call_tool(
        server, "senscritique_collection_summary", username="bbo8"
    )

    assert payload["works_counted"] == 3
    assert payload["complete"] is False
    assert payload["truncated"] is True
    assert "stopped after 3 works" in payload["note"]


@pytest.mark.anyio
async def test_collection_summary_is_not_rewalked_on_a_repeat_call(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items = _summary_items()

    first = await call_tool(server, "senscritique_collection_summary", username="bbo8")
    second = await call_tool(server, "senscritique_collection_summary", username="bbo8")

    assert first == second
    assert len(fake.calls_named("collection")) == 1
