"""Unit tests for senscritique_browse and senscritique_roulette."""

from __future__ import annotations

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from senscritique import (
    DiscoveryMood,
    DiscoveryType,
    GenreSort,
    ReleaseSort,
    StreamingSort,
    Universe,
)

from senscritique_mcp.server import build_server

from .fakes import (
    FakeAuthClient,
    FakeClient,
    call_tool,
    install_fake_auth_client,
    install_fake_client,
    make_discovery,
    make_genre,
    make_list_item,
    make_list_summary,
    make_streaming_provider,
    make_topchart_entry,
    make_work,
)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    return install_fake_client(monkeypatch, "senscritique_mcp.tools.browse.get_client")


@pytest.fixture
def fake_auth(monkeypatch: pytest.MonkeyPatch) -> FakeAuthClient:
    return install_fake_auth_client(
        monkeypatch, "senscritique_mcp.tools.browse.authenticated_client"
    )


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


# -- each kind reaches the right library call -----------------------------


@pytest.mark.anyio
async def test_kind_providers_calls_providers_unpaginated(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.providers_result = [make_streaming_provider(1, "Netflix")]

    payload = await call_tool(server, "senscritique_browse", kind="providers")

    assert fake.calls_named("providers")
    assert payload["count"] == 1
    assert "has_more" not in payload
    assert "offset" not in payload


@pytest.mark.anyio
async def test_kind_providers_rejects_a_non_default_universe(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="universe does not apply to kind='providers'"):
        await call_tool(
            server, "senscritique_browse", kind="providers", universe="tv-show"
        )


@pytest.mark.anyio
async def test_kind_genres_calls_genres_unpaginated(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.genres_result = [make_genre(1, "Drama")]

    payload = await call_tool(
        server, "senscritique_browse", kind="genres", universe="tv-show"
    )

    call = fake.calls_named("genres")[0]
    assert call.args[0] == Universe.TV_SHOW
    assert payload["universe"] == "tv-show"
    assert payload["count"] == 1
    assert "has_more" not in payload


@pytest.mark.anyio
async def test_kind_topchart_calls_topchart_with_limit_and_offset(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.topchart_result = [make_topchart_entry(i) for i in range(1, 4)]

    payload = await call_tool(
        server, "senscritique_browse", kind="topchart", limit=3, offset=2
    )

    call = fake.calls_named("topchart")[0]
    assert call.args[0] == Universe.MOVIE
    assert call.kwargs == {"limit": 3, "offset": 2}
    assert payload["count"] == 3
    # a full page is the only has_more signal topchart gets.
    assert payload["has_more"] is True


@pytest.mark.anyio
async def test_kind_top10_calls_top10_list_then_pages_its_items(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.top10_list_result = make_list_summary(id=99, label="Top 100 of Top 10s")
    fake.list_items_items = [make_list_item(make_work(i)) for i in range(5)]

    payload = await call_tool(
        server, "senscritique_browse", kind="top10", limit=2, offset=1
    )

    assert fake.calls_named("top10_list")[0].args[0] == Universe.MOVIE
    assert fake.calls_named("list_items")[0].args[0] == 99
    assert [item["id"] for item in payload["items"]] == [1, 2]
    assert payload["list"]["id"] == 99


@pytest.mark.anyio
async def test_kind_genre_passes_genre_id_and_sort(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.genre_products_items = [make_work(1)]

    await call_tool(
        server, "senscritique_browse", kind="genre", genre_id=7, sort="rating"
    )

    call = fake.calls_named("genre_products")[0]
    assert call.args == (Universe.MOVIE, 7)
    assert call.kwargs["order"] == GenreSort.RATING_DESC


@pytest.mark.anyio
async def test_kind_releases_passes_year_and_sort(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.products_by_release_items = [make_work(1)]

    await call_tool(
        server, "senscritique_browse", kind="releases", year=2020, sort="popularity"
    )

    call = fake.calls_named("products_by_release")[0]
    assert call.args[0] == Universe.MOVIE
    assert call.kwargs["year"] == 2020
    assert call.kwargs["sort_by"] == ReleaseSort.POPULARITY


@pytest.mark.anyio
async def test_kind_streaming_passes_providers_genre_year_and_sort(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.streaming_explorer_items = [make_work(1)]

    await call_tool(
        server,
        "senscritique_browse",
        kind="streaming",
        provider_ids=[1, 2],
        genre_id=5,
        year=2021,
        sort="release_date",
    )

    call = fake.calls_named("streaming_explorer")[0]
    assert call.kwargs["provider_ids"] == [1, 2]
    assert call.kwargs["genre_ids"] == [5]
    assert call.kwargs["years"] == [2021, 2021]
    assert call.kwargs["order"] == StreamingSort.DATE_RELEASE_DESC


# -- validation --------------------------------------------------------


@pytest.mark.anyio
async def test_a_param_that_does_not_apply_to_the_kind_fails_naming_where_it_does(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="genre_id only applies to"):
        await call_tool(server, "senscritique_browse", kind="topchart", genre_id=5)


@pytest.mark.anyio
async def test_unknown_kind_fails(server: MCPServer[None], fake: FakeClient) -> None:
    with pytest.raises(ToolError, match="unknown kind"):
        await call_tool(server, "senscritique_browse", kind="bogus")


@pytest.mark.anyio
async def test_sort_on_a_kind_that_takes_no_sort_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="does not take sort"):
        await call_tool(
            server, "senscritique_browse", kind="topchart", sort="popularity"
        )


@pytest.mark.anyio
async def test_unsupported_sort_value_for_a_kind_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="unknown sort"):
        await call_tool(server, "senscritique_browse", kind="genre", sort="bogus")


# -- senscritique_roulette ---------------------------------------------------


@pytest.mark.anyio
async def test_roulette_maps_mood_and_quality_onto_library_enums(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.discover_result = make_discovery()

    await call_tool(
        server,
        "senscritique_roulette",
        universe="movie",
        mood="good-vibes",
        quality="banger",
    )

    call = fake.calls_named("discover_products")[0]
    assert call.kwargs["mood"] == DiscoveryMood.GOOD_VIBES
    assert call.kwargs["type"] == DiscoveryType.BANGER


@pytest.mark.anyio
async def test_roulette_unknown_mood_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="unknown mood"):
        await call_tool(server, "senscritique_roulette", mood="ecstatic")


@pytest.mark.anyio
async def test_roulette_unknown_quality_fails(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="unknown quality"):
        await call_tool(server, "senscritique_roulette", quality="awesome")


@pytest.mark.anyio
async def test_roulette_hide_finished_false_does_not_touch_the_authenticated_client(
    server: MCPServer[None], fake: FakeClient
) -> None:
    """The unauthenticated path stays exactly as before: only get_client is used."""
    fake.discover_result = make_discovery()

    await call_tool(server, "senscritique_roulette", hide_finished=False)

    assert fake.calls_named("discover_products")
    call = fake.calls_named("discover_products")[0]
    assert "hide_seen" not in call.kwargs


@pytest.mark.anyio
async def test_roulette_hide_finished_needs_a_session(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="no credentials configured"):
        await call_tool(server, "senscritique_roulette", hide_finished=True)


@pytest.mark.anyio
async def test_roulette_hide_finished_calls_the_authenticated_client_with_hide_seen(
    server: MCPServer[None], fake_auth: FakeAuthClient
) -> None:
    fake_auth.discover_result = make_discovery()

    await call_tool(server, "senscritique_roulette", hide_finished=True)

    call = fake_auth.calls_named("discover_products")[0]
    assert call.kwargs["hide_seen"] is True
