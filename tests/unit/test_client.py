"""How the process client is built from the configured credentials."""

from __future__ import annotations

import pytest
from senscritique import AuthenticatedSensCritique, SensCritique

from senscritique_mcp.client import close_client, get_client
from senscritique_mcp.config import ENV_EMAIL, ENV_PASSWORD, ENV_TOKEN


@pytest.fixture(autouse=True)
async def _close() -> None:
    await close_client()


@pytest.mark.anyio
async def test_no_credentials_builds_the_plain_read_only_client() -> None:
    client = get_client()
    try:
        assert type(client) is SensCritique
    finally:
        await close_client()


@pytest.mark.anyio
async def test_a_token_alone_starts_with_a_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV_TOKEN, "t0ken")
    client = get_client()
    try:
        assert isinstance(client, AuthenticatedSensCritique)
        assert client.session is not None
    finally:
        await close_client()


@pytest.mark.anyio
async def test_a_password_pair_wins_over_a_token_so_a_relogin_is_possible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(ENV_TOKEN, "t0ken")
    monkeypatch.setenv(ENV_EMAIL, "alice@example.com")
    monkeypatch.setenv(ENV_PASSWORD, "hunter2")
    client = get_client()
    try:
        assert isinstance(client, AuthenticatedSensCritique)
        assert client.session is None
    finally:
        await close_client()
