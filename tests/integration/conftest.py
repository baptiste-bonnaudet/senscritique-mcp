"""Fixtures for the live suite.

Also loads a gitignored ``.env`` file at the repo root, if present, into the
process environment before test collection. This server never reads env vars
or dotenv files itself outside of ``config.py`` reading plain environment
variables; only this test suite parses a dotenv file, so
``tests/integration/test_live_auth.py`` can pick up ``SENSCRITIQUE_EMAIL`` /
``SENSCRITIQUE_PASSWORD`` without adding a python-dotenv dependency. Real
environment variables always win: this never overwrites a value that is
already set.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from senscritique_mcp.cache import CACHE
from senscritique_mcp.client import close_client

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILE = _REPO_ROOT / ".env"


def _load_dotenv(path: Path) -> None:
    """Parse a minimal ``KEY=VALUE`` dotenv file into ``os.environ``.

    Blank lines and lines starting with ``#`` are skipped. Values may be
    wrapped in matching single or double quotes, which are stripped. This is
    intentionally not a full dotenv parser (no interpolation, no export
    keyword, no multiline values): just enough for a couple of plain
    credential lines. Existing environment variables are never overwritten.
    """
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


_load_dotenv(_ENV_FILE)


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
