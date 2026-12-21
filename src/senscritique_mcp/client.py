"""The boundary with the ``senscritique`` library.

One client for the life of the process: the library holds the rate-limit token
bucket, so a fresh client per tool call would let concurrent calls outrun the
one-request-per-2.5s budget.

That client binds to the event loop that builds it, which is exactly right for
a server that runs one loop until it exits. Anything driving several loops in
one process (a test suite, mostly) has to call :func:`close_client` between
them.

The same process client carries the session once credentials are configured:
:func:`get_client` returns an :class:`AuthenticatedSensCritique` instead of a
plain :class:`SensCritique` whenever :func:`~.config.auth_configured` is true.
It subclasses the read-only client, so every existing read keeps working
whether or not credentials were ever set.
"""

from __future__ import annotations

import asyncio

from senscritique import AuthenticatedSensCritique, RateLimit, SensCritique, Session

from .config import (
    ENV_EMAIL,
    ENV_PASSWORD,
    ENV_TOKEN,
    ENV_USERNAME,
    auth_configured,
    credentials,
    default_username,
    rate_limit_interval,
    session_token,
    writes_enabled,
)
from .errors import ToolFailure
from .logger import build_logger

logger = build_logger(__name__)

_client: SensCritique | None = None

# Guards the one login an authenticated_client() call may have to perform, so
# two tool calls racing on a cold client cannot both post the password.
_login_lock = asyncio.Lock()

# The authenticated account's username, resolved once by authenticated_username()
# and remembered for the life of the process.
_username: str | None = None


def get_client() -> SensCritique:
    """The process-wide client, built on first use.

    Returns an :class:`AuthenticatedSensCritique` once credentials are
    configured. A token starts that client with a session already attached,
    since a token carries no password to log in with; an email and password
    pair logs in lazily, the first time :func:`authenticated_client` is
    called, so a read-only tool never pays for a login it does not need.
    When both are configured the pair wins, because the library can only
    re-login after an expired session if it was given the password.
    """
    global _client
    if _client is None:
        interval = rate_limit_interval()
        limit = RateLimit(min_interval=interval) if interval is not None else None
        if auth_configured():
            token = session_token()
            session = (
                Session(token=token, user_id=0, username="")
                if token is not None and credentials() is None
                else None
            )
            _client = AuthenticatedSensCritique(session=session, rate_limit=limit)
        else:
            _client = SensCritique(rate_limit=limit)
    return _client


async def close_client() -> None:
    """Close the client, if one was ever built, and forget the auth state."""
    global _client, _username
    if _client is not None:
        await _client.aclose()
        _client = None
    _username = None


async def authenticated_client() -> AuthenticatedSensCritique:
    """The process client with a live session, logging in once on first use.

    Raises ``ToolFailure(kind="auth_not_configured")`` when no credentials are
    configured, naming the environment variables to set.
    """
    if not auth_configured():
        raise ToolFailure(
            f"no credentials configured; set {ENV_TOKEN}, or both {ENV_EMAIL} "
            f"and {ENV_PASSWORD}",
            kind="auth_not_configured",
        )
    client = get_client()
    # auth_configured() guarantees get_client() built the authenticated subclass.
    assert isinstance(client, AuthenticatedSensCritique)
    if client.session is not None:
        return client

    async with _login_lock:
        if client.session is not None:  # another call won the race
            return client
        # A token alone was attached in get_client(); reaching here means an
        # email and password pair is configured.
        pair = credentials()
        assert pair is not None  # auth_configured() checked token or this pair
        email, password = pair
        await client.login(email, password)
        logger.info(
            "authenticated with SensCritique",
            extra={"authenticated": True, "writes_enabled": writes_enabled()},
        )
    return client


async def authenticated_username() -> str:
    """The authenticated account's username, resolved once and remembered.

    Prefers ``client.session.username``, which the email/password login path
    already knows, so it costs no extra request. A token carries no identity
    (see :func:`get_client`, which attaches it with a placeholder empty
    username), so the first call after a token login makes one ``me()`` call
    instead and caches the result.
    """
    global _username
    if _username is not None:
        return _username
    client = await authenticated_client()
    if client.session is not None and client.session.username:
        _username = client.session.username
        return _username
    me = await client.me()
    _username = me.username
    return _username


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
