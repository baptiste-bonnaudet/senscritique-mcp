"""Server configuration, sourced from environment variables.

Every setting has a working default: a personal install can start the server
with no environment at all. ``SENSCRITIQUE_USERNAME`` is the one worth setting,
since it makes "my collection" need no argument.

Credentials are optional too. Configuring them (a token, or an email and
password) unlocks the authenticated reads; adding
``SENSCRITIQUE_ENABLE_WRITES`` on top of that arms the write tools as well.
When both a token and an email/password pair are set, the token wins: it is
the narrower credential, good for one session rather than the account's
password.
"""

from __future__ import annotations

import logging
import os
from typing import Final

_TRUTHY = {"1", "true", "t", "yes", "y", "on"}

_LOG_LEVELS: dict[str, int] = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}

ENV_USERNAME: Final = "SENSCRITIQUE_USERNAME"
# The sibling CLI spells the same idea SENSCRITIQUE_USER; accepted as a
# fallback so one shell profile can configure both.
ENV_USERNAME_FALLBACK: Final = "SENSCRITIQUE_USER"
ENV_RATE_LIMIT: Final = "SENSCRITIQUE_RATE_LIMIT"
ENV_CACHE_TTL: Final = "SENSCRITIQUE_CACHE_TTL"
ENV_MAX_COLLECTION_ITEMS: Final = "SENSCRITIQUE_MAX_COLLECTION_ITEMS"
ENV_EMAIL: Final = "SENSCRITIQUE_EMAIL"
ENV_PASSWORD: Final = "SENSCRITIQUE_PASSWORD"
ENV_TOKEN: Final = "SENSCRITIQUE_TOKEN"
ENV_ENABLE_WRITES: Final = "SENSCRITIQUE_ENABLE_WRITES"

DEFAULT_CACHE_TTL: Final = 900.0
DEFAULT_MAX_COLLECTION_ITEMS: Final = 1500

# One page of a collection crawl. Larger pages mean fewer rate-limited
# round-trips; the API tolerates 100 comfortably.
CRAWL_PAGE_SIZE: Final = 100


def _as_bool(value: str | None, *, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in _TRUTHY


def _as_float(name: str, default: float, *, minimum: float = 0.0) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return max(value, minimum)


def _as_int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(value, minimum)


def default_username() -> str | None:
    """The Default User, when the install configured one."""
    return os.getenv(ENV_USERNAME) or os.getenv(ENV_USERNAME_FALLBACK) or None


def rate_limit_interval() -> float | None:
    """Seconds between requests, or None to keep the library's own default."""
    raw = os.getenv(ENV_RATE_LIMIT)
    if raw is None or not raw.strip():
        return None
    try:
        interval = float(raw)
    except ValueError:
        return None
    return max(interval, 0.0)


def cache_ttl() -> float:
    """How long a cached page or aggregate stays fresh, in seconds."""
    return _as_float(ENV_CACHE_TTL, DEFAULT_CACHE_TTL)


def max_collection_items() -> int:
    """The ceiling on how much of a collection one crawl will read."""
    return _as_int(ENV_MAX_COLLECTION_ITEMS, DEFAULT_MAX_COLLECTION_ITEMS)


def _stripped(name: str) -> str | None:
    """The named variable, stripped, or None when it is absent or blank."""
    raw = os.getenv(name)
    if raw is None:
        return None
    stripped = raw.strip()
    return stripped or None


def credentials() -> tuple[str, str] | None:
    """The configured email and password, or None when either is missing."""
    email = _stripped(ENV_EMAIL)
    password = _stripped(ENV_PASSWORD)
    if email is None or password is None:
        return None
    return email, password


def session_token() -> str | None:
    """A pre-obtained session token, for installs that would rather not put a
    password in a client config file."""
    return _stripped(ENV_TOKEN)


def auth_configured() -> bool:
    """True when either a token or an email/password pair is configured."""
    return session_token() is not None or credentials() is not None


def writes_enabled() -> bool:
    """True only when SENSCRITIQUE_ENABLE_WRITES is explicitly truthy."""
    return _as_bool(os.getenv(ENV_ENABLE_WRITES))


LOG_LEVEL: int = _LOG_LEVELS.get(os.getenv("LOG_LEVEL", "INFO").upper(), logging.INFO)
