"""Live integration tests for the authenticated tools, through the MCP surface.

Marked ``integration`` and ``auth``. Skipped entirely, at module level,
whenever ``SENSCRITIQUE_EMAIL`` / ``SENSCRITIQUE_PASSWORD`` are not set in the
environment (loaded either from the real environment or from a gitignored
``.env`` at this repo's root, via ``tests/integration/conftest.py``; see
``.env.example``). Never runs in default CI. Run manually with
``make test-integration-auth``.

This writes to a real SensCritique profile. Every write test undoes what it
did in a ``try``/``finally`` teardown that runs even on failure, and stays
scoped to "Le Voyage dans la Lune" (id 364792), a stable, obscure silent film
that the read-only live suite (``test_live.py``) never touches.

Testing through the tool surface, rather than the library client directly, is
the point: the library already has its own live suite for that
(``../senscritique-python-library/tests/integration/test_live_auth.py``). This
suite exists to catch a failure the unit tests cannot: a tool argument name
that drifted from the library's, a serializer that assumed a field the API
stopped sending, or a registration bug that leaves a write tool unreachable
when the server is armed.

One authenticated session is shared by the whole module (see the ``_armed``
and ``fresh_client`` fixtures below), which keeps this under the default rate
limiter (1 request / 2.5 s): roughly eleven requests, so well under a minute.
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from typing import Any

import pytest

_EMAIL = os.environ.get("SENSCRITIQUE_EMAIL")
_PASSWORD = os.environ.get("SENSCRITIQUE_PASSWORD")

if not _EMAIL or not _PASSWORD:
    pytest.skip(
        "SENSCRITIQUE_EMAIL / SENSCRITIQUE_PASSWORD not set: skipping the live "
        "authenticated suite (it writes to a real profile). See .env.example.",
        allow_module_level=True,
    )

# Imports of names that only exist once the authenticated surface is wired up
# come after the skip guard above, so a missing env stays a clean skip even
# if the rest of the package is mid-change.
from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp_types import CallToolResult  # noqa: E402

from senscritique_mcp.client import close_client  # noqa: E402
from senscritique_mcp.config import ENV_ENABLE_WRITES  # noqa: E402
from senscritique_mcp.server import build_server  # noqa: E402

pytestmark = [pytest.mark.integration, pytest.mark.auth, pytest.mark.anyio]

# "Le Voyage dans la Lune" (Méliès, 1902): stable, obscure, safe to write to
# and undo repeatedly. Distinct from test_live.py's DUNE_ID on purpose.
WORK_ID = 364792

# Public account used for the versus() comparison (same one the library's live
# suite uses, so it is known to have a populated collection).
VERSUS_USERNAME = "bbo8"

RATING = 7
# senscritique_set_finished_date interprets "YYYY-MM-DD" in Europe/Paris, not
# UTC (see the tool's own description); this suite never reads the date back,
# so it does not need to account for the day it can shift by.
DATE_SENT = "2024-03-15"


@pytest.fixture(scope="module")
def anyio_backend() -> str:
    """Module-scoped override of conftest.py's function-scoped default.

    The ``_armed`` fixture below is an async, module-scoped fixture (it logs
    out once for the whole module rather than after every test); anyio
    requires ``anyio_backend`` to be at least as broadly scoped as any async
    fixture that depends on it.
    """
    return "asyncio"


@pytest.fixture(autouse=True)
def fresh_client() -> None:
    """Override conftest.py's per-test client teardown for this module.

    The default ``fresh_client`` fixture (``tests/integration/conftest.py``)
    closes the process-wide client after every test, which is right for
    isolating reads in ``test_live.py`` but wrong here: it would force a fresh
    login, a rate-limited request, before nearly every test in this module.
    The ``_armed`` fixture below manages the client's lifecycle for the whole
    module instead, logging in once (lazily, on the first authenticated tool
    call) and logging out once, after every test here has run.
    """
    return None


@pytest.fixture(scope="module", autouse=True)
async def _armed() -> AsyncIterator[None]:
    """Arm the server for the whole module, then log out and undo the arming.

    ``SENSCRITIQUE_ENABLE_WRITES`` has to be truthy in ``os.environ`` before
    ``build_server()`` runs: the write tools are registered at that moment
    (see ``tools/account.py``), not re-checked per call. Setting it here,
    ahead of the module-scoped ``server`` fixture below, is what makes the
    write tools exist for this suite at all.
    """
    previous = os.environ.get(ENV_ENABLE_WRITES)
    os.environ[ENV_ENABLE_WRITES] = "true"
    try:
        yield
    finally:
        await close_client()
        if previous is None:
            os.environ.pop(ENV_ENABLE_WRITES, None)
        else:
            os.environ[ENV_ENABLE_WRITES] = previous


@pytest.fixture(scope="module")
def server(_armed: None) -> MCPServer[None]:
    """One server, built once writes are armed, shared by every test here."""
    return build_server()


async def call(server: MCPServer[None], name: str, args: dict[str, Any]) -> Any:
    """Call a tool the way a client does and parse its JSON answer."""
    result = await server.call_tool(name, args)
    assert isinstance(result, CallToolResult), f"{name} asked for more input"
    assert not result.is_error, result.content
    assert result.content, f"{name} returned no content"
    text = getattr(result.content[0], "text", "")
    return json.loads(text)


async def test_account_reports_the_authenticated_user_with_a_validated_email(
    server: MCPServer[None],
) -> None:
    payload = await call(server, "senscritique_account", {})
    assert payload["username"]
    assert isinstance(payload["id"], int)
    # Every write in this suite depends on this being true: SensCritique
    # refuses every write until the account's own email is validated.
    assert payload["email_validated"] is True
    assert "email" not in payload
    assert payload["writes_enabled"] is True


async def test_rate_then_unrate_roundtrip(server: MCPServer[None]) -> None:
    try:
        payload = await call(
            server, "senscritique_rate", {"work": WORK_ID, "rating": RATING}
        )
        assert payload["ok"] is True
        assert payload["work"] == WORK_ID
        assert payload["change"] == f"rated {RATING}"
    finally:
        payload = await call(
            server, "senscritique_rate", {"work": WORK_ID, "rating": None}
        )
        assert payload["ok"] is True
        assert payload["change"] == "rating removed"


async def test_wishlist_add_then_remove(server: MCPServer[None]) -> None:
    try:
        payload = await call(
            server,
            "senscritique_set_status",
            {"work": WORK_ID, "status": "wishlist", "value": True},
        )
        assert payload["ok"] is True
        assert payload["change"] == "added to wishlist"
    finally:
        payload = await call(
            server,
            "senscritique_set_status",
            {"work": WORK_ID, "status": "wishlist", "value": False},
        )
        assert payload["ok"] is True
        assert payload["change"] == "removed from wishlist"


async def test_set_finished_date(server: MCPServer[None]) -> None:
    # The date only means anything once the work is marked finished; undoing
    # that mark in the finally also clears the date, mirroring the library's
    # own live suite (unrate() alone does not unmark "finished").
    await call(
        server,
        "senscritique_set_status",
        {"work": WORK_ID, "status": "finished", "value": True},
    )
    try:
        payload = await call(
            server,
            "senscritique_set_finished_date",
            {"work": WORK_ID, "date": DATE_SENT},
        )
        assert payload["ok"] is True
        assert payload["work"] == WORK_ID
        assert DATE_SENT in payload["change"]
    finally:
        await call(
            server,
            "senscritique_set_status",
            {"work": WORK_ID, "status": "finished", "value": False},
        )


async def test_roulette_hide_finished(server: MCPServer[None]) -> None:
    payload = await call(
        server,
        "senscritique_roulette",
        {"universe": "movie", "hide_finished": True},
    )
    assert "fresh" in payload or "popular" in payload


async def test_call_versus_against_a_public_account(server: MCPServer[None]) -> None:
    payload = await call(
        server,
        "senscritique_call",
        {"operation": "versus", "params": {"username": VERSUS_USERNAME}},
    )
    assert payload["username"] == VERSUS_USERNAME
    assert isinstance(payload["perfect_match"], list)
