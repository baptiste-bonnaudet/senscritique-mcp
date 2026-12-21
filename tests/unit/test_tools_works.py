"""Unit tests for the work tools: search, work detail, and opinions."""

from __future__ import annotations

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from senscritique import CastMember, Provider, RatingHistogram, Universe, WorkStats

from senscritique_mcp.server import build_server

from .fakes import (
    FakeClient,
    call_tool,
    install_fake_client,
    make_review,
    make_shout,
    make_work_details,
)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    return install_fake_client(monkeypatch, "senscritique_mcp.tools.works.get_client")


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


# -- senscritique_search ----------------------------------------------------


@pytest.mark.anyio
async def test_search_passes_the_resolved_universe_down(
    server: MCPServer[None], fake: FakeClient
) -> None:
    payload = await call_tool(
        server, "senscritique_search", query="dune", universe="tv-show"
    )

    call = fake.calls_named("search")[0]
    assert call.args[1] == Universe.TV_SHOW
    assert payload["universe"] == "tv-show"


@pytest.mark.anyio
async def test_search_omits_the_universe_key_when_none_given(
    server: MCPServer[None], fake: FakeClient
) -> None:
    payload = await call_tool(server, "senscritique_search", query="dune")

    call = fake.calls_named("search")[0]
    assert call.args[1] is None
    assert "universe" not in payload


# -- senscritique_work --------------------------------------------------


@pytest.mark.anyio
async def test_work_accepts_a_numeric_id(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.work_details_result = make_work_details(id=42, title="Dune")

    payload = await call_tool(server, "senscritique_work", work=42)

    assert fake.calls_named("work_details")[0].args[0] == 42
    assert payload["id"] == 42


@pytest.mark.anyio
async def test_work_accepts_a_senscritique_url(
    server: MCPServer[None], fake: FakeClient
) -> None:
    """A real regression: passing a URL instead of an id must reach the library."""
    fake.work_details_result = make_work_details(id=42, title="Dune")
    url = "https://www.senscritique.com/film/dune/42"

    payload = await call_tool(server, "senscritique_work", work=url)

    assert fake.calls_named("work_details")[0].args[0] == url
    assert payload["id"] == 42


@pytest.mark.anyio
async def test_work_detail_full_returns_the_heavy_keys(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.work_details_result = make_work_details(
        cast=(CastMember(name="Song Kang-ho"),),
        rating_histogram=RatingHistogram(counts=(1, 2, 3, 4, 5, 6, 7, 8, 9, 10)),
        stats=WorkStats(rating_count=100),
        providers=(Provider(name="Netflix", web_url="/watch/1", provider_id=1),),
    )

    payload = await call_tool(server, "senscritique_work", work=1, detail="full")

    for key in ("cast", "rating_histogram", "stats", "streaming_on"):
        assert key in payload, f"{key!r} missing from a detail='full' payload"


@pytest.mark.anyio
async def test_work_detail_basic_omits_the_heavy_keys(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.work_details_result = make_work_details(
        cast=(CastMember(name="Song Kang-ho"),),
        rating_histogram=RatingHistogram(counts=(1, 2, 3, 4, 5, 6, 7, 8, 9, 10)),
        stats=WorkStats(rating_count=100),
        providers=(Provider(name="Netflix", web_url="/watch/1", provider_id=1),),
    )

    payload = await call_tool(server, "senscritique_work", work=1, detail="basic")

    for key in (
        "cast",
        "rating_histogram",
        "stats",
        "streaming_on",
        "vod_offers",
        "seasons",
        "similar",
        "alternative_titles",
    ):
        assert key not in payload, f"{key!r} leaked into a detail='basic' payload"


@pytest.mark.anyio
async def test_work_unknown_detail_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.work_details_result = make_work_details()

    with pytest.raises(ToolError, match="unknown detail"):
        await call_tool(server, "senscritique_work", work=1, detail="deluxe")


# -- senscritique_work_opinions ------------------------------------------


@pytest.mark.anyio
async def test_opinions_reviews_page_with_offset_and_limit(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.work_reviews_items = [make_review(id=i, title=f"Review {i}") for i in range(5)]

    payload = await call_tool(
        server, "senscritique_work_opinions", work=1, kind="reviews", limit=2, offset=1
    )

    assert [item["id"] for item in payload["items"]] == [1, 2]
    assert payload["count"] == 2
    assert payload["has_more"] is True
    assert payload["next_offset"] == 3


@pytest.mark.anyio
async def test_opinions_reviews_report_no_more_at_the_end(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.work_reviews_items = [make_review(id=i) for i in range(3)]

    payload = await call_tool(
        server, "senscritique_work_opinions", work=1, kind="reviews", limit=5, offset=0
    )

    assert payload["count"] == 3
    assert payload["has_more"] is False
    assert payload["next_offset"] is None


@pytest.mark.anyio
async def test_opinions_with_body_false_omits_review_bodies(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.work_reviews_items = [make_review(id=1, body_raw="A very long thought.")]

    payload = await call_tool(
        server, "senscritique_work_opinions", work=1, kind="reviews", with_body=False
    )

    assert "body" not in payload["items"][0]


@pytest.mark.anyio
async def test_opinions_with_body_true_includes_review_bodies(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.work_reviews_items = [make_review(id=1, body_raw="A very long thought.")]

    payload = await call_tool(
        server, "senscritique_work_opinions", work=1, kind="reviews", with_body=True
    )

    assert payload["items"][0]["body"] == "A very long thought."


@pytest.mark.anyio
async def test_opinions_shouts_page_with_sort(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.work_shouts_items = [make_shout(id=i) for i in range(3)]

    payload = await call_tool(
        server,
        "senscritique_work_opinions",
        work=1,
        kind="shouts",
        sort="date_asc",
        limit=2,
    )

    call = fake.calls_named("work_shouts")[0]
    assert call.kwargs["order"] == "DATE_ASC"
    assert [item["id"] for item in payload["items"]] == [0, 1]


@pytest.mark.anyio
async def test_opinions_shouts_unknown_sort_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="unknown sort"):
        await call_tool(
            server, "senscritique_work_opinions", work=1, kind="shouts", sort="random"
        )


@pytest.mark.anyio
async def test_opinions_shouts_with_opinion_filter_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="opinion_filter applies to reviews"):
        await call_tool(
            server,
            "senscritique_work_opinions",
            work=1,
            kind="shouts",
            opinion_filter="positive",
        )


@pytest.mark.anyio
async def test_opinions_unknown_kind_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="unknown kind"):
        await call_tool(server, "senscritique_work_opinions", work=1, kind="essays")


@pytest.mark.anyio
async def test_opinions_unknown_opinion_filter_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="unknown opinion_filter"):
        await call_tool(
            server,
            "senscritique_work_opinions",
            work=1,
            kind="reviews",
            opinion_filter="furious",
        )


@pytest.mark.anyio
async def test_opinions_unknown_sort_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="unknown sort"):
        await call_tool(
            server, "senscritique_work_opinions", work=1, kind="reviews", sort="random"
        )
