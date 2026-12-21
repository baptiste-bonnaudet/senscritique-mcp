"""Unit tests for the account tools: the profile read and the four writes."""

from __future__ import annotations

from typing import Any

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from senscritique_mcp.cache import CACHE
from senscritique_mcp.config import ENV_EMAIL, ENV_ENABLE_WRITES, ENV_PASSWORD
from senscritique_mcp.server import build_server

from .fakes import (
    FakeAuthClient,
    call_tool,
    install_fake_auth_client,
    make_authenticated_user,
)

_WRITE_TOOLS = (
    "senscritique_rate",
    "senscritique_set_status",
    "senscritique_set_finished_date",
    "senscritique_like_person",
)


def _arm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure credentials and arm the write tools."""
    monkeypatch.setenv(ENV_EMAIL, "alice@example.com")
    monkeypatch.setenv(ENV_PASSWORD, "hunter2")
    monkeypatch.setenv(ENV_ENABLE_WRITES, "true")


def _configure_reads_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure credentials without arming writes."""
    monkeypatch.setenv(ENV_EMAIL, "alice@example.com")
    monkeypatch.setenv(ENV_PASSWORD, "hunter2")


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeAuthClient:
    client = install_fake_auth_client(
        monkeypatch, "senscritique_mcp.tools.account.authenticated_client"
    )
    client.me_result = make_authenticated_user()
    return client


@pytest.fixture(autouse=True)
def _fake_authenticated_username(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stand in for the real, session-derived username: always "alice" here."""

    async def _authenticated_username() -> str:
        return "alice"

    monkeypatch.setattr(
        "senscritique_mcp.tools.account.authenticated_username",
        _authenticated_username,
    )


# -- registration: the write tools appear only when the server is armed ----


@pytest.mark.anyio
async def test_no_credentials_registers_neither_account_nor_writes() -> None:
    server = build_server()

    names = {tool.name for tool in await server.list_tools()}

    assert "senscritique_account" not in names
    for name in _WRITE_TOOLS:
        assert name not in names


@pytest.mark.anyio
async def test_credentials_without_arming_registers_account_but_not_writes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_reads_only(monkeypatch)

    server = build_server()

    names = {tool.name for tool in await server.list_tools()}

    assert "senscritique_account" in names
    for name in _WRITE_TOOLS:
        assert name not in names


@pytest.mark.anyio
async def test_armed_server_registers_the_account_tool_and_every_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _arm(monkeypatch)

    server = build_server()

    names = {tool.name for tool in await server.list_tools()}

    assert "senscritique_account" in names
    for name in _WRITE_TOOLS:
        assert name in names


@pytest.mark.anyio
async def test_writes_armed_without_credentials_registers_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV_ENABLE_WRITES, "true")

    server = build_server()

    names = {tool.name for tool in await server.list_tools()}

    assert "senscritique_account" not in names
    for name in _WRITE_TOOLS:
        assert name not in names


# -- senscritique_account ---------------------------------------------------


@pytest.mark.anyio
async def test_account_payload_never_leaks_the_email(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _configure_reads_only(monkeypatch)
    server = build_server()
    fake.me_result = make_authenticated_user(
        username="alice", email="alice@example.com", email_validated=True
    )

    payload = await call_tool(server, "senscritique_account")

    assert payload["username"] == "alice"
    assert payload["email_validated"] is True
    assert "email" not in payload
    assert payload["url"] == "https://www.senscritique.com/membre/alice"
    assert payload["writes_enabled"] is False


@pytest.mark.anyio
async def test_account_reports_writes_enabled_when_armed(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    payload = await call_tool(server, "senscritique_account")

    assert payload["writes_enabled"] is True


# -- senscritique_rate --------------------------------------------------


@pytest.mark.anyio
async def test_rate_rejects_a_rating_below_the_range(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    with pytest.raises(ToolError, match=r"1\.\.10"):
        await call_tool(server, "senscritique_rate", work=1, rating=0)

    assert fake.calls_named("rate") == []


@pytest.mark.anyio
async def test_rate_rejects_a_rating_above_the_range(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    with pytest.raises(ToolError, match=r"1\.\.10"):
        await call_tool(server, "senscritique_rate", work=1, rating=11)

    assert fake.calls_named("rate") == []


@pytest.mark.anyio
async def test_rate_sets_the_rating(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    payload = await call_tool(server, "senscritique_rate", work=451178, rating=7)

    call = fake.calls_named("rate")[0]
    assert call.args == (451178, 7)
    assert payload == {
        "ok": True,
        "account": "alice",
        "work": 451178,
        "change": "rated 7",
        "note": (
            "rating also marks the work finished; the finished date stays "
            "unset until senscritique_set_finished_date."
        ),
    }


@pytest.mark.anyio
async def test_rate_with_null_rating_removes_it(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    payload = await call_tool(server, "senscritique_rate", work=451178, rating=None)

    assert fake.calls_named("unrate")[0].args == (451178,)
    assert fake.calls_named("rate") == []
    assert payload["change"] == "rating removed"
    assert "does not unmark" in payload["note"]


# -- senscritique_set_status ----------------------------------------------


@pytest.mark.parametrize("status", ["rated", "to-buy", "recent"])
@pytest.mark.anyio
async def test_set_status_rejects_the_read_only_filters(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient, status: str
) -> None:
    _arm(monkeypatch)
    server = build_server()

    with pytest.raises(ToolError, match="read-only"):
        await call_tool(server, "senscritique_set_status", work=1, status=status)


@pytest.mark.anyio
async def test_set_status_rated_points_at_senscritique_rate(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    with pytest.raises(ToolError, match="senscritique_rate"):
        await call_tool(server, "senscritique_set_status", work=1, status="rated")


@pytest.mark.anyio
async def test_set_status_finished_true_calls_mark_done(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    payload = await call_tool(
        server, "senscritique_set_status", work=1, status="finished", value=True
    )

    assert fake.calls_named("mark_done")[0].args == (1,)
    assert payload["change"] == "marked finished"


@pytest.mark.anyio
async def test_set_status_finished_false_calls_unmark_done(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    payload = await call_tool(
        server, "senscritique_set_status", work=1, status="finished", value=False
    )

    assert fake.calls_named("unmark_done")[0].args == (1,)
    assert payload["change"] == "unmarked finished"


@pytest.mark.anyio
async def test_set_status_false_mark_done_surfaces_as_a_tool_error(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()
    fake.done_result = False

    with pytest.raises(ToolError, match="reported no change"):
        await call_tool(server, "senscritique_set_status", work=1, status="finished")


@pytest.mark.anyio
async def test_set_status_wishlist_calls_wish_and_unwish(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    await call_tool(
        server, "senscritique_set_status", work=1, status="wishlist", value=True
    )
    await call_tool(
        server, "senscritique_set_status", work=1, status="wishlist", value=False
    )

    assert fake.calls_named("wish")[0].args == (1,)
    assert fake.calls_named("unwish")[0].args == (1,)


@pytest.mark.anyio
async def test_set_status_in_progress_calls_set_and_remove_current(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    await call_tool(
        server, "senscritique_set_status", work=1, status="in-progress", value=True
    )
    await call_tool(
        server, "senscritique_set_status", work=1, status="in-progress", value=False
    )

    assert fake.calls_named("set_current")[0].args == (1,)
    assert fake.calls_named("remove_current")[0].args == (1,)


@pytest.mark.anyio
async def test_set_status_recommended_calls_recommend_and_unrecommend(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    await call_tool(
        server, "senscritique_set_status", work=1, status="recommended", value=True
    )
    await call_tool(
        server, "senscritique_set_status", work=1, status="recommended", value=False
    )

    assert fake.calls_named("recommend")[0].args == (1,)
    assert fake.calls_named("unrecommend")[0].args == (1,)


@pytest.mark.anyio
async def test_set_status_unknown_status_fails(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    with pytest.raises(ToolError, match="unknown status"):
        await call_tool(server, "senscritique_set_status", work=1, status="lost")


# -- senscritique_set_finished_date ----------------------------------------


@pytest.mark.anyio
async def test_set_finished_date_parses_the_date(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    payload = await call_tool(
        server, "senscritique_set_finished_date", work=1, date="2024-03-05"
    )

    call = fake.calls_named("set_date_done")[0]
    assert call.args[0] == 1
    assert call.args[1].isoformat() == "2024-03-05"
    assert payload["change"] == "finished date set to 2024-03-05"
    assert "Europe/Paris" in payload["note"]


@pytest.mark.anyio
async def test_set_finished_date_rejects_a_bad_format(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    with pytest.raises(ToolError, match="YYYY-MM-DD"):
        await call_tool(
            server, "senscritique_set_finished_date", work=1, date="not-a-date"
        )

    assert fake.calls_named("set_date_done") == []


# -- senscritique_like_person ----------------------------------------------


@pytest.mark.anyio
async def test_like_person_likes_by_default(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    payload = await call_tool(server, "senscritique_like_person", person=42)

    assert fake.calls_named("like_contact")[0].args == (42,)
    assert payload == {
        "ok": True,
        "account": "alice",
        "person": 42,
        "change": "liked",
    }


@pytest.mark.anyio
async def test_like_person_unlikes_when_value_is_false(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()

    payload = await call_tool(
        server, "senscritique_like_person", person=42, value=False
    )

    assert fake.calls_named("unlike_contact")[0].args == (42,)
    assert payload["change"] == "unliked"


# -- cache invalidation ------------------------------------------------------


@pytest.mark.anyio
async def test_a_write_invalidates_the_authenticated_users_cache_only(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    _arm(monkeypatch)
    server = build_server()
    CACHE.set("collection|alice|movie|DONE|~|~|~|~", ["stale"])
    CACHE.set("collection|bob|movie|DONE|~|~|~|~", ["untouched"])

    await call_tool(server, "senscritique_rate", work=1, rating=7)

    assert CACHE.get("collection|alice|movie|DONE|~|~|~|~") is None
    assert CACHE.get("collection|bob|movie|DONE|~|~|~|~") == ["untouched"]


@pytest.mark.anyio
async def test_liking_a_person_leaves_the_cache_alone(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    """A like changes nothing this server caches, so it drops nothing.

    The Taste Profile is built from ratings, not from likes; invalidating here
    would cost the next caller a collection re-crawl for no reason.
    """
    _arm(monkeypatch)
    server = build_server()
    CACHE.set("collection|alice|movie|DONE|~|~|~|~", ["kept"])

    await call_tool(server, "senscritique_like_person", person=1)

    assert CACHE.get("collection|alice|movie|DONE|~|~|~|~") == ["kept"]


@pytest.mark.anyio
async def test_a_blank_status_is_refused_rather_than_defaulted(
    monkeypatch: pytest.MonkeyPatch, fake: FakeAuthClient
) -> None:
    """resolve_status() defaults a blank value to finished, which a write must not."""
    _arm(monkeypatch)
    server = build_server()

    with pytest.raises(ToolError, match="status is required"):
        await call_tool(server, "senscritique_set_status", work=1, status="  ")

    assert fake.calls_named("mark_done") == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("tool", "arguments", "library_call"),
    [
        ("senscritique_rate", {"work": 1, "rating": 8}, "rate"),
        ("senscritique_rate", {"work": 1, "rating": None}, "unrate"),
        ("senscritique_set_status", {"work": 1, "status": "finished"}, "mark_done"),
        (
            "senscritique_set_finished_date",
            {"work": 1, "date": "2024-03-15"},
            "set_date_done",
        ),
        (
            "senscritique_set_status",
            {"work": 1, "status": "finished", "value": False},
            "unmark_done",
        ),
        ("senscritique_like_person", {"person": 1}, "like_contact"),
        (
            "senscritique_like_person",
            {"person": 1, "value": False},
            "unlike_contact",
        ),
    ],
)
async def test_a_failing_username_lookup_happens_before_the_write(
    monkeypatch: pytest.MonkeyPatch,
    fake: FakeAuthClient,
    tool: str,
    arguments: dict[str, Any],
    library_call: str,
) -> None:
    """A write that landed and then errored would be retried by the agent."""
    _arm(monkeypatch)

    async def _boom() -> str:
        raise RuntimeError("me() failed")

    monkeypatch.setattr("senscritique_mcp.tools.account.authenticated_username", _boom)
    server = build_server()

    with pytest.raises(ToolError) as raised:
        await call_tool(server, tool, **arguments)

    cause = raised.value.__cause__
    assert isinstance(cause, RuntimeError)
    assert "me() failed" in str(cause)

    assert fake.calls_named(library_call) == []
