"""Reading collections without spending the rate-limit budget twice.

The library exposes a collection as an async iterator that always starts at the
beginning, so paging and aggregating both walk the same prefix. This module
walks it once, caches what it read, and serves every later request that fits
inside that prefix from memory.

Nothing here ever calls ``collection_all``: an agent asking for one page must
not trigger an unbounded crawl.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass
from typing import Final

from senscritique import CollectionAction, CollectionSort, Universe, UserCollectionItem

from .cache import CACHE, cache_key
from .client import get_client
from .config import CRAWL_PAGE_SIZE, max_collection_items
from .logger import build_logger

logger = build_logger(__name__)

# How much of a collection one page read is willing to walk past. Paging deep
# into a collection re-walks the prefix, so the cursor is bounded.
MAX_PAGE_OFFSET: Final = 1000


async def take[T](
    iterator: AsyncIterator[T], *, offset: int = 0, limit: int
) -> tuple[list[T], bool]:
    """Consume one window of a library iterator.

    Returns the items in ``[offset, offset + limit)`` and whether at least one
    more item follows. The library's iterators always start at the beginning,
    so a caller paging deep pays for the skipped prefix again; build the
    iterator with a ``page_size`` close to ``offset + limit`` to keep that to
    as few requests as possible.
    """
    window: list[T] = []
    has_more = False
    seen = 0
    try:
        async for item in iterator:
            seen += 1
            if seen <= offset:
                continue
            if len(window) < limit:
                window.append(item)
                continue
            has_more = True
            break
    finally:
        await close_iterator(iterator)
    return window, has_more


async def close_iterator(iterator: AsyncIterator[object]) -> None:
    """Stop a library iterator early without leaving the generator suspended."""
    if isinstance(iterator, AsyncGenerator):
        await iterator.aclose()


@dataclass(frozen=True, slots=True)
class CollectionQuery:
    """One user's collection under one status, with the server-side filters."""

    username: str
    universe: Universe
    status: CollectionAction
    genre_id: int | None = None
    year_done: int | None = None
    keywords: str | None = None
    sort: CollectionSort | None = None

    def key(self) -> str:
        return cache_key(
            "collection",
            self.username.lower(),
            self.universe.value,
            self.status.value,
            self.genre_id,
            self.year_done,
            (self.keywords or "").lower() or None,
            self.sort.value if self.sort else None,
        )


@dataclass(slots=True)
class CollectionSlice:
    """The prefix of a collection that has actually been read.

    ``exhausted`` says the walk reached the end, so the prefix is the whole
    collection under these filters. ``truncated`` says it stopped at the
    configured ceiling instead, and any aggregate over it is partial.
    """

    items: list[UserCollectionItem]
    exhausted: bool
    truncated: bool = False

    @property
    def count(self) -> int:
        return len(self.items)


async def _walk(query: CollectionQuery, limit: int) -> CollectionSlice:
    client = get_client()
    items: list[UserCollectionItem] = []
    iterator = client.collection(
        query.username,
        query.universe,
        query.status,
        genre_id=query.genre_id,
        year_date_done=query.year_done,
        keywords=query.keywords,
        order=query.sort,
        page_size=CRAWL_PAGE_SIZE,
    )
    exhausted = True
    try:
        async for item in iterator:
            items.append(item)
            if len(items) >= limit:
                exhausted = False
                break
    finally:
        await close_iterator(iterator)
    logger.info(
        "collection walked",
        extra={
            "username": query.username,
            "universe": query.universe.value,
            "status": query.status.value,
            "items": len(items),
            "exhausted": exhausted,
        },
    )
    return CollectionSlice(
        items=items,
        exhausted=exhausted,
        truncated=not exhausted and len(items) >= max_collection_items(),
    )


async def fetch_collection(query: CollectionQuery, count: int) -> CollectionSlice:
    """Read at least ``count`` items of a collection, reusing what is cached.

    A cached prefix long enough to answer, or one that already reached the end
    of the collection, is served as is; otherwise the walk starts over and the
    longer prefix replaces it.
    """
    wanted = min(max(count, 1), max_collection_items())
    key = query.key()

    cached = _usable(CACHE.get(key), wanted)
    if cached is not None:
        return cached

    async with CACHE.lock(key):
        # Another call may have walked this collection while we waited.
        cached = _usable(CACHE.get(key), wanted)
        if cached is not None:
            return cached
        slice_ = await _walk(query, wanted)
        CACHE.set(key, slice_)
        return slice_


def _usable(cached: object, wanted: int) -> CollectionSlice | None:
    """A cached prefix, when it answers a request for ``wanted`` items."""
    if isinstance(cached, CollectionSlice) and (
        cached.exhausted or cached.count >= wanted
    ):
        return cached
    return None
