"""Unit tests for ``senscritique_discoveries``."""

from __future__ import annotations

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from senscritique import CollectionAction, ContactProductSort

from senscritique_mcp.config import ENV_USERNAME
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
    return install_fake_client(
        monkeypatch,
        "senscritique_mcp.crawl.get_client",
        "senscritique_mcp.tools.discoveries.get_client",
    )


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


@pytest.fixture(autouse=True)
def _default_user(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test here has a Default User, so it can call the tool with just
    the arguments it actually means to exercise."""
    monkeypatch.setenv(ENV_USERNAME, "bbo8")


# -- exclusion ----------------------------------------------------------


@pytest.mark.anyio
async def test_works_already_rated_or_wishlisted_are_excluded(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items = [
        make_collection_item(
            make_work(1), action=CollectionAction.RATING, user_rating=8
        ),
        make_collection_item(make_work(2), action=CollectionAction.WISH),
    ]
    fake.contact_products_items_by_id[500] = [make_work(1), make_work(2), make_work(3)]

    payload = await call_tool(server, "senscritique_discoveries", people=[500])

    person = payload["people"][0]
    assert [item["id"] for item in person["items"]] == [3]
    assert person["count"] == 1


@pytest.mark.anyio
async def test_excluded_statuses_names_rated_and_wishlist_on_every_answer(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.contact_products_items_by_id[500] = [make_work(1)]

    payload = await call_tool(server, "senscritique_discoveries", people=[500])

    assert payload["excluded_statuses"] == ["rated", "wishlist"]


# -- per-person entries ---------------------------------------------------


@pytest.mark.anyio
async def test_each_person_gets_its_own_entry(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.contact_products_items_by_id[10] = [make_work(1), make_work(2)]
    fake.contact_products_items_by_id[20] = [make_work(3)]

    payload = await call_tool(server, "senscritique_discoveries", people=[10, 20])

    by_id = {p["person_id"]: p for p in payload["people"]}
    assert set(by_id) == {10, 20}
    assert [item["id"] for item in by_id[10]["items"]] == [1, 2]
    assert by_id[10]["count"] == 2
    assert [item["id"] for item in by_id[20]["items"]] == [3]
    assert by_id[20]["count"] == 1


@pytest.mark.anyio
async def test_a_fully_collected_filmography_comes_back_as_zero_not_dropped(
    server: MCPServer[None], fake: FakeClient
) -> None:
    """A person whose every credit is already rated or wishlisted still gets
    an entry, with count 0 and an explicit empty items list, rather than
    being left out of the answer."""
    fake.collection_items = [
        make_collection_item(
            make_work(1), action=CollectionAction.RATING, user_rating=7
        )
    ]
    fake.contact_products_items_by_id[10] = [make_work(1)]

    payload = await call_tool(server, "senscritique_discoveries", people=[10])

    assert len(payload["people"]) == 1
    person = payload["people"][0]
    assert person["person_id"] == 10
    assert person["count"] == 0
    assert person["has_more"] is False
    assert "items" in person
    assert person["items"] == []


# -- people count cap -----------------------------------------------------


@pytest.mark.anyio
async def test_more_than_eight_people_fails_with_the_cost_explained(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="at most 8"):
        await call_tool(server, "senscritique_discoveries", people=list(range(1, 10)))
    assert not fake.calls, "a rejected call must not reach the API"


# -- sort -----------------------------------------------------------------


@pytest.mark.anyio
async def test_unknown_sort_fails_listing_the_valid_values(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="unknown sort") as excinfo:
        await call_tool(server, "senscritique_discoveries", people=[1], sort="bogus")
    message = str(excinfo.value)
    assert "rating" in message
    assert "release_date" in message
    assert "popularity" in message


@pytest.mark.anyio
async def test_a_valid_sort_reaches_the_library_as_the_right_enum_member(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.contact_products_items_by_id[1] = [make_work(1)]

    await call_tool(server, "senscritique_discoveries", people=[1], sort="rating")
    assert fake.calls_named("contact_products")[0].kwargs["order"] == (
        ContactProductSort.RATING_DESC
    )

    await call_tool(server, "senscritique_discoveries", people=[1], sort="release_date")
    assert fake.calls_named("contact_products")[1].kwargs["order"] == (
        ContactProductSort.DATE_RELEASE_DESC
    )

    await call_tool(server, "senscritique_discoveries", people=[1], sort="popularity")
    assert fake.calls_named("contact_products")[2].kwargs["order"] == (
        ContactProductSort.POPULARITY_DESC
    )


# -- role ------------------------------------------------------------------


@pytest.mark.anyio
async def test_unknown_role_fails_listing_the_valid_values(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="unknown role") as excinfo:
        await call_tool(server, "senscritique_discoveries", people=[1], role="cameo")
    message = str(excinfo.value)
    assert "director" in message
    assert "screenwriter" in message
    assert "actor" in message


@pytest.mark.anyio
async def test_a_role_reaches_the_library_as_its_profession_tag(
    server: MCPServer[None], fake: FakeClient
) -> None:
    """Following the role someone earned their place with is the difference
    between a director's films and documentaries they were interviewed for."""
    fake.contact_products_items_by_id[1] = [make_work(1)]

    await call_tool(server, "senscritique_discoveries", people=[1], role="director")
    assert fake.calls_named("contact_products")[0].kwargs["profession"] == "directors"

    await call_tool(server, "senscritique_discoveries", people=[1], role="actor")
    assert fake.calls_named("contact_products")[1].kwargs["profession"] == "actors"


@pytest.mark.anyio
async def test_without_a_role_every_credit_counts(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.contact_products_items_by_id[1] = [make_work(1)]

    await call_tool(server, "senscritique_discoveries", people=[1])
    assert fake.calls_named("contact_products")[0].kwargs["profession"] is None


# -- the per-person limit bug guard ----------------------------------------


@pytest.mark.anyio
async def test_per_person_limit_is_respected_after_subtraction_not_before(
    server: MCPServer[None], fake: FakeClient
) -> None:
    """A person with 15 credits, the first 10 of which are already rated,
    must still return up to ``limit`` unseen works: the limit has to apply
    to what is left after filtering, not to the raw credit list before it.

    A buggy implementation that sliced the raw list down to ``limit`` before
    filtering out the collection would see only already-rated works here and
    return none.
    """
    fake.collection_items = [
        make_collection_item(
            make_work(i), action=CollectionAction.RATING, user_rating=5
        )
        for i in range(1, 11)
    ]
    fake.contact_products_items_by_id[500] = [make_work(i) for i in range(1, 16)]

    payload = await call_tool(server, "senscritique_discoveries", people=[500], limit=5)

    person = payload["people"][0]
    assert person["count"] == 5
    assert [item["id"] for item in person["items"]] == [11, 12, 13, 14, 15]
    assert person["has_more"] is False
