"""In-memory TTL cache (see ``docs/adr/0001-in-memory-cache-only.md``).

A collection crawl costs one polite request per page, so a taste conversation
that re-reads the same collection would spend a minute re-fetching it for every
follow-up question. Entries live in the process only, never on disk, and expire
on a TTL rather than on process age.

Per-key locks matter as much as the cache itself: without them, two tool calls
racing on the same cold key would both crawl.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Final

from .config import cache_ttl

MAX_ENTRIES: Final = 256


def cache_key(*parts: object) -> str:
    """Build a cache key from ordered parts, with a stable spelling of None."""
    return "|".join("~" if part is None else str(part) for part in parts)


@dataclass(slots=True)
class _Entry:
    value: Any
    expires_at: float


class TTLCache:
    """A small bounded cache with per-key locking."""

    def __init__(self, max_entries: int = MAX_ENTRIES) -> None:
        self._entries: OrderedDict[str, _Entry] = OrderedDict()
        self._locks: dict[str, asyncio.Lock] = {}
        self._max_entries = max_entries

    def get(self, key: str) -> Any | None:
        """The cached value, or None when absent or stale."""
        entry = self._entries.get(key)
        if entry is None:
            return None
        if entry.expires_at <= time.monotonic():
            del self._entries[key]
            return None
        self._entries.move_to_end(key)
        return entry.value

    def set(self, key: str, value: Any) -> None:
        """Cache ``value`` for the configured TTL."""
        ttl = cache_ttl()
        if ttl <= 0:
            return
        self._entries[key] = _Entry(value=value, expires_at=time.monotonic() + ttl)
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    def lock(self, key: str) -> asyncio.Lock:
        """The lock guarding ``key``, for callers whose freshness test is their
        own (a cached collection prefix may be long enough, or not)."""
        return self._locks.setdefault(key, asyncio.Lock())

    async def get_or_compute[T](
        self, key: str, factory: Callable[[], Awaitable[T]]
    ) -> T:
        """Return the cached value, computing it once if several callers race."""
        cached = self.get(key)
        if cached is not None:
            return cached  # type: ignore[no-any-return]

        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            cached = self.get(key)
            if cached is not None:
                return cached  # type: ignore[no-any-return]
            value = await factory()
            self.set(key, value)
        # Drop the lock entry so the dict cannot grow without bound. Anyone
        # already queued on this key holds its own reference to the same Lock,
        # and the value was cached before the release, so a caller arriving
        # after this point finds a warm cache and never needs the lock at all.
        self._locks.pop(key, None)
        return value

    def invalidate_user(self, username: str) -> int:
        """Drop every entry derived from ``username``'s collection.

        Returns how many entries went. Every cache key that depends on a user
        carries the lowercased username as one of its ``|`` separated parts
        (``collection``, ``collection_summary``, ``taste_profile``,
        ``taste-comparison``), so an exact part match is precise: it never
        drops an unrelated key, and it catches a comparison where the user is
        the second party. ``work_details|<id>`` entries are untouched, since a
        write does not change a work's page; the lock dict is untouched too.
        """
        target = username.strip().lower()
        stale = [key for key in self._entries if target in key.split("|")]
        for key in stale:
            del self._entries[key]
        return len(stale)

    def clear(self) -> None:
        """Forget everything. Used by tests, and harmless in production."""
        self._entries.clear()
        self._locks.clear()


CACHE: Final = TTLCache()
