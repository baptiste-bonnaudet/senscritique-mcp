"""The boundary with the ``senscritique`` library.

One client for the life of the process: the library holds the rate-limit token
bucket, so a fresh client per tool call would let concurrent calls outrun the
one-request-per-2.5s budget.

That client binds to the event loop that builds it, which is exactly right for
a server that runs one loop until it exits. Anything driving several loops in
one process (a test suite, mostly) has to call :func:`close_client` between
them.
"""

from __future__ import annotations

from senscritique import RateLimit, SensCritique

from .config import ENV_USERNAME, default_username, rate_limit_interval
from .errors import ToolFailure

_client: SensCritique | None = None


def get_client() -> SensCritique:
    """The process-wide client, built on first use."""
    global _client
    if _client is None:
        interval = rate_limit_interval()
        limit = RateLimit(min_interval=interval) if interval is not None else None
        _client = SensCritique(rate_limit=limit)
    return _client


async def close_client() -> None:
    """Close the client, if one was ever built."""
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


def resolve_username(username: str | None) -> str:
    """The user to query: the argument, else the Default User, else an error."""
    resolved = (username or "").strip() or default_username()
    if not resolved:
        raise ToolFailure(
            f"no username given, and no default user is configured; pass "
            f"username explicitly or set {ENV_USERNAME} on the server",
            kind="missing_username",
        )
    return resolved
