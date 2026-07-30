"""Shared unit-test fixtures."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from senscritique_mcp.cache import CACHE


@pytest.fixture
def anyio_backend() -> str:
    """Run every ``@pytest.mark.anyio`` test on asyncio only, not trio."""
    return "asyncio"


@pytest.fixture(autouse=True)
def clear_cache() -> Iterator[None]:
    """Keep the process-wide cache from leaking state between tests."""
    CACHE.clear()
    yield
    CACHE.clear()
