"""Unit tests for the ``senscritique_taste_profile`` tool: the resumable
batch loop a caller drives, layered over the engine tested in
``test_profile.py``."""

from __future__ import annotations

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from senscritique import CollectionAction

from senscritique_mcp.config import ENV_USERNAME, ENV_USERNAME_FALLBACK
from senscritique_mcp.server import build_server

from .fakes import (
    FakeClient,
    call_tool,
    install_fake_client,
    make_collection_item,
    make_work,
    make_work_details,
)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    return install_fake_client(
        monkeypatch,
        "senscritique_mcp.crawl.get_client",
        "senscritique_mcp.profile.get_client",
    )


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


@pytest.fixture(autouse=True)
def _no_default_user(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_USERNAME, raising=False)
    monkeypatch.delenv(ENV_USERNAME_FALLBACK, raising=False)


def _rated_collection(count: int) -> list[object]:
    return [
        make_collection_item(
            make_work(i, f"Work {i}"),
            action=CollectionAction.RATING,
            user_rating=10 - i,
        )
        for i in range(1, count + 1)
    ]


# -- the resumable loop -------------------------------------------------


@pytest.mark.anyio
async def test_the_loop_reaches_done_with_every_sampled_work_enriched_once(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items = _rated_collection(5)  # type: ignore[assignment]
    for i in range(1, 6):
        fake.work_details_by_id[i] = make_work_details(id=i, title=f"Work {i}")

    cursor = 0
    payload = None
    calls = 0
    while True:
        payload = await call_tool(
            server,
            "senscritique_taste_profile",
            username="bbo8",
            loved=5,
            disliked=0,
            batch=2,  # forces more than one round for 5 sampled works
            cursor=cursor,
        )
        calls += 1
        if payload["done"]:
            break
        cursor = payload["cursor"]
        assert calls < 10, "the loop should have finished well before this"

    assert payload["works_enriched"] == 5
    assert payload["sample"]["size"] == 5
    fetched_ids = [c.args[0] for c in fake.calls_named("work_details")]
    assert sorted(fetched_ids) == [1, 2, 3, 4, 5]
    assert len(fetched_ids) == len(set(fetched_ids)), "every work fetched exactly once"


@pytest.mark.anyio
async def test_a_user_with_no_rated_works_gets_an_honest_empty_profile(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items = []

    payload = await call_tool(server, "senscritique_taste_profile", username="bbo8")

    assert payload["done"] is True
    assert payload["works_enriched"] == 0
    assert payload["sample"]["size"] == 0
    assert not fake.calls_named("work_details")


@pytest.mark.anyio
async def test_cursor_at_or_past_the_sample_size_does_no_fetching(
    server: MCPServer[None], fake: FakeClient
) -> None:
    fake.collection_items = _rated_collection(3)  # type: ignore[assignment]
    for i in range(1, 4):
        fake.work_details_by_id[i] = make_work_details(id=i, title=f"Work {i}")

    first = await call_tool(
        server,
        "senscritique_taste_profile",
        username="bbo8",
        loved=3,
        disliked=0,
        batch=10,
        cursor=0,
    )
    assert first["done"] is True
    assert first["cursor"] == 3
    calls_after_build = len(fake.calls)

    # A cursor sitting exactly at the sample size: no more fetching.
    at_end = await call_tool(
        server,
        "senscritique_taste_profile",
        username="bbo8",
        loved=3,
        disliked=0,
        batch=10,
        cursor=3,
    )
    assert len(fake.calls) == calls_after_build
    assert at_end["works_enriched"] == 3
    assert at_end["done"] is True

    # A cursor well past the sample size: same story.
    past_end = await call_tool(
        server,
        "senscritique_taste_profile",
        username="bbo8",
        loved=3,
        disliked=0,
        batch=10,
        cursor=999,
    )
    assert len(fake.calls) == calls_after_build
    assert past_end["works_enriched"] == 3
    assert past_end["done"] is True


# -- schema bounds --------------------------------------------------------


@pytest.mark.anyio
async def test_batch_bounds_are_enforced_by_the_schema(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError):
        await call_tool(server, "senscritique_taste_profile", username="bbo8", batch=0)
    with pytest.raises(ToolError):
        await call_tool(server, "senscritique_taste_profile", username="bbo8", batch=31)


@pytest.mark.anyio
async def test_loved_and_disliked_bounds_are_enforced_by_the_schema(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError):
        await call_tool(server, "senscritique_taste_profile", username="bbo8", loved=0)
    with pytest.raises(ToolError):
        await call_tool(
            server, "senscritique_taste_profile", username="bbo8", loved=101
        )
    with pytest.raises(ToolError):
        await call_tool(
            server, "senscritique_taste_profile", username="bbo8", disliked=-1
        )
    with pytest.raises(ToolError):
        await call_tool(
            server, "senscritique_taste_profile", username="bbo8", disliked=101
        )


@pytest.mark.anyio
async def test_cursor_bound_is_enforced_by_the_schema(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError):
        await call_tool(
            server, "senscritique_taste_profile", username="bbo8", cursor=-1
        )


# -- default user fallback -------------------------------------------------


@pytest.mark.anyio
async def test_falls_back_to_the_default_user(
    server: MCPServer[None], fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENV_USERNAME, "bbo8")
    fake.collection_items = []

    payload = await call_tool(server, "senscritique_taste_profile")

    assert payload["username"] == "bbo8"
    assert fake.calls_named("collection")[0].args[0] == "bbo8"


@pytest.mark.anyio
async def test_fails_with_no_username_and_no_default_user(
    server: MCPServer[None], fake: FakeClient
) -> None:
    with pytest.raises(ToolError, match="no username given"):
        await call_tool(server, "senscritique_taste_profile")
