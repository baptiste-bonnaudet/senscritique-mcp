"""Fixtures for the live suite.

Credentials for the authenticated suite come from real environment variables
only; nothing here reads a dotenv file.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from senscritique_mcp.cache import CACHE
from senscritique_mcp.client import close_client


@pytest.fixture
def anyio_backend() -> str:
    """Run every ``@pytest.mark.anyio`` test on asyncio only, not trio."""
    return "asyncio"


@pytest.fixture(autouse=True)
async def fresh_client() -> AsyncIterator[None]:
    """Drop the process-wide client and cache between tests.

    The client holds a connection pool bound to the event loop that built it,
    and every test here runs on its own loop. A server process has exactly one
    loop for its lifetime, so this is a test concern rather than a runtime one.
    """
    CACHE.clear()
    yield
    await close_client()
    CACHE.clear()
