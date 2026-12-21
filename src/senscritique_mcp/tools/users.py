"""Users: a profile, one page of a collection, and its computed summary."""

from __future__ import annotations

import datetime
from collections import Counter
from typing import Annotated, Any, Final

from mcp.server.mcpserver import MCPServer
from pydantic import Field
from senscritique import CollectionAction, CollectionSort, Universe, UserCollectionItem

from ..cache import CACHE, cache_key
from ..client import get_client, resolve_username
from ..config import max_collection_items
from ..crawl import MAX_PAGE_OFFSET, CollectionQuery, CollectionSlice, fetch_collection
from ..errors import ToolFailure, guard
from ..serialize import collection_item, compact
from ..serialize import user_profile as serialize_user_profile
from ..vocabulary import resolve_status, resolve_universe, status_label, universe_label

MAX_LIMIT = 50

_STATUS_HINT: Final = (
    "One of finished, wishlist, in-progress, recommended, rated, to-buy, recent."
)
_GENRE_HINT: Final = "A genre id from senscritique_browse (kind='genres')."

_SORTS: Final[dict[str, CollectionSort]] = {
    "last_action": CollectionSort.LAST_ACTION_DESC,
    "user_rating": CollectionSort.USER_RATING_DESC,
    "site_rating": CollectionSort.RATING_DESC,
    "title": CollectionSort.TITLE_ASC,
    "release_date": CollectionSort.DATE_RELEASE_DESC,
    "popularity": CollectionSort.POPULARITY_DESC,
}


def _resolve_sort(value: str | None) -> CollectionSort | None:
    """Map the tool's sort word onto ``CollectionSort``.

    ``MY_RATING_DESC`` is per-viewer and meaningless without an authenticated
    session, so ``user_rating`` maps onto ``USER_RATING_DESC`` instead.
    """
    if value is None:
        return None
    resolved = _SORTS.get(value.strip().lower())
    if resolved is None:
        valid = ", ".join(_SORTS)
        raise ToolFailure(f"unknown sort {value!r}; expected one of: {valid}")
    return resolved


def register(server: MCPServer[None]) -> None:
    """Register the user tools."""

    @server.tool(
        name="senscritique_user_profile",
        description=(
            "Read a user's public profile: display name, member since, and "
            "per-universe rated and wishlisted counts. One request, cheap. "
            "Those counts are the cheapest way to size up a collection before "
            "crawling it with senscritique_collection or "
            "senscritique_collection_summary."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_user_profile(
        username: Annotated[
            str | None,
            Field(description="The user to look up; defaults to the Default User."),
        ] = None,
    ) -> dict[str, Any]:
        resolved = resolve_username(username)
        profile = await get_client().user_profile(resolved)
        return serialize_user_profile(profile)

    @server.tool(
        name="senscritique_collection",
        description=(
            "Read one bounded page of a user's collection: each work with the "
            "status, rating and date the user gave it. Filter with genre_id, "
            "year_done (the year a work was marked, only meaningful for "
            "finished works) and keywords (a title search inside the "
            "collection). "
            f"offset is capped at {MAX_PAGE_OFFSET}: paging deep re-walks the "
            "whole collection prefix, so use senscritique_collection_summary "
            "instead for a question about the whole collection."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_collection(
        username: Annotated[
            str | None,
            Field(
                description=(
                    "The user whose collection to read; defaults to the Default User."
                )
            ),
        ] = None,
        universe: Annotated[
            str,
            Field(
                description="One of movie, tv-show, book, game, comic, album or track."
            ),
        ] = "movie",
        status: Annotated[str, Field(description=_STATUS_HINT)] = "finished",
        limit: Annotated[
            int, Field(description="How many entries to return.", ge=1, le=MAX_LIMIT)
        ] = 25,
        offset: Annotated[
            int,
            # No le= here on purpose: the schema would reject a deep offset
            # with a bare pydantic message, and the body's own error is the
            # one worth reading, since it points at the summary tool.
            Field(description="How many entries to skip.", ge=0),
        ] = 0,
        genre_id: Annotated[int | None, Field(description=_GENRE_HINT)] = None,
        year_done: Annotated[
            int | None,
            Field(description="Restrict to the year the user marked the work."),
        ] = None,
        keywords: Annotated[
            str | None, Field(description="Search titles within the collection.")
        ] = None,
        sort: Annotated[
            str | None,
            Field(
                description=(
                    "Server-side order: last_action, user_rating, site_rating, "
                    "title, release_date, popularity."
                )
            ),
        ] = None,
    ) -> dict[str, Any]:
        if offset > MAX_PAGE_OFFSET:
            raise ToolFailure(
                f"offset {offset} is past the {MAX_PAGE_OFFSET} paging limit; "
                "deep paging re-walks the whole collection prefix. Use "
                "senscritique_collection_summary to answer a whole-collection "
                "question in one call instead."
            )
        resolved_username = resolve_username(username)
        resolved_universe = resolve_universe(universe)
        resolved_status = resolve_status(status)
        resolved_sort = _resolve_sort(sort)

        query = CollectionQuery(
            username=resolved_username,
            universe=resolved_universe,
            status=resolved_status,
            genre_id=genre_id,
            year_done=year_done,
            keywords=keywords,
            sort=resolved_sort,
        )
        slice_ = await fetch_collection(query, offset + limit + 1)
        window = slice_.items[offset : offset + limit]
        has_more = len(slice_.items) > offset + limit or not slice_.exhausted
        return {
            "username": resolved_username,
            "universe": universe_label(resolved_universe),
            "status": status_label(resolved_status),
            "offset": offset,
            "count": len(window),
            "has_more": has_more,
            "next_offset": offset + len(window) if has_more else None,
            "items": [collection_item(item) for item in window],
        }

    @server.tool(
        name="senscritique_collection_summary",
        description=(
            "Compute a server-side aggregate over a whole collection in one "
            "call: rating distribution, harshness against the site average, "
            "decades, years active, recent activity, favourites, and the "
            "biggest disagreements with the crowd. Expensive on a cold cache "
            "(one request per 100 works, one every 2.5 seconds), but a repeat "
            "call with the same arguments within a few minutes is served from "
            "memory. The collection listing carries no genre per work, so "
            "this does not break genres down; use the genre_id filter to "
            "count one genre at a time instead."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_collection_summary(
        username: Annotated[
            str | None,
            Field(
                description=(
                    "The user whose collection to summarize; defaults to the "
                    "Default User."
                )
            ),
        ] = None,
        universe: Annotated[
            str,
            Field(
                description="One of movie, tv-show, book, game, comic, album or track."
            ),
        ] = "movie",
        status: Annotated[str, Field(description=_STATUS_HINT)] = "finished",
        genre_id: Annotated[int | None, Field(description=_GENRE_HINT)] = None,
        year_done: Annotated[
            int | None,
            Field(description="Restrict to the year the user marked the work."),
        ] = None,
    ) -> dict[str, Any]:
        resolved_username = resolve_username(username)
        resolved_universe = resolve_universe(universe)
        resolved_status = resolve_status(status)

        key = cache_key(
            "collection_summary",
            resolved_username.lower(),
            resolved_universe.value,
            resolved_status.value,
            genre_id,
            year_done,
        )

        async def factory() -> dict[str, Any]:
            query = CollectionQuery(
                username=resolved_username,
                universe=resolved_universe,
                status=resolved_status,
                genre_id=genre_id,
                year_done=year_done,
            )
            slice_ = await fetch_collection(query, max_collection_items())
            return _summarize(
                resolved_username, resolved_universe, resolved_status, slice_
            )

        return await CACHE.get_or_compute(key, factory)


def _date_key(item: UserCollectionItem) -> datetime.date:
    """Sort key for date-based ordering; callers pre-filter for ``None``."""
    return item.date_done or datetime.date.min


def _rating_key(item: UserCollectionItem) -> tuple[int, float]:
    """Sort key for favourites: highest user rating, ties by site rating."""
    return (item.user_rating or 0, item.work.rating or 0.0)


def _summarize(
    username: str,
    universe: Universe,
    status: CollectionAction,
    slice_: CollectionSlice,
) -> dict[str, Any]:
    """Build the collection summary payload from an already-walked slice."""
    items = slice_.items

    rated: list[UserCollectionItem] = []
    rating_counter: Counter[int] = Counter()
    rating_sum = 0
    for item in items:
        if item.user_rating is not None:
            rated.append(item)
            rating_counter[item.user_rating] += 1
            rating_sum += item.user_rating
    rated_count = len(rated)
    average_user_rating = round(rating_sum / rated_count, 2) if rated_count else None
    rating_distribution = dict(sorted(rating_counter.items()))

    diffs: list[tuple[UserCollectionItem, float]] = []
    for item in items:
        if item.user_rating is not None and item.work.rating is not None:
            diffs.append((item, item.user_rating - item.work.rating))
    gaps = [gap for _, gap in diffs]
    harshness = round(sum(gaps) / len(gaps), 2) if gaps else None
    works_compared = len(gaps)
    harshness_reading = _harshness_reading(username, harshness)

    decade_counter: Counter[int] = Counter()
    for item in items:
        if item.work.year is not None:
            decade_counter[(item.work.year // 10) * 10] += 1
    decades = {f"{decade}s": count for decade, count in sorted(decade_counter.items())}

    year_counter: Counter[int] = Counter()
    for item in items:
        if item.date_done is not None:
            year_counter[item.date_done.year] += 1
    years_active = dict(sorted(year_counter.items(), reverse=True)[:10])

    with_date = [item for item in items if item.date_done is not None]
    recent = sorted(with_date, key=_date_key, reverse=True)[:5]

    favourites = sorted(rated, key=_rating_key, reverse=True)[:10]

    most_divergent_pairs = sorted(diffs, key=lambda pair: abs(pair[1]), reverse=True)[
        :5
    ]
    most_divergent = []
    for item, gap in most_divergent_pairs:
        payload = collection_item(item)
        payload["gap"] = round(gap, 2)
        most_divergent.append(payload)

    summary: dict[str, Any] = {
        "username": username,
        "universe": universe_label(universe),
        "status": status_label(status),
        "works_counted": slice_.count,
        "complete": slice_.exhausted,
        "truncated": slice_.truncated,
        "rated_count": rated_count,
        "average_user_rating": average_user_rating,
        "rating_distribution": rating_distribution,
        "harshness": harshness,
        "works_compared": works_compared,
        "harshness_reading": harshness_reading,
        "decades": decades,
        "years_active": years_active,
        "recent": [collection_item(item) for item in recent],
        "favourites": [collection_item(item) for item in favourites],
        "most_divergent": most_divergent,
    }
    if slice_.truncated:
        summary["note"] = (
            f"stopped after {slice_.count} works at the configured ceiling; this "
            "summary covers only that prefix, not the whole collection."
        )
    return compact(summary)


def _harshness_reading(username: str, harshness: float | None) -> str:
    """A one-line explanation of the harshness sign for this user."""
    if harshness is None:
        return "no works with both a user rating and a site rating to compare."
    if harshness > 0:
        return (
            f"{username} rates {harshness:.2f} points above the site average on "
            "average: more generous than the crowd."
        )
    if harshness < 0:
        return (
            f"{username} rates {abs(harshness):.2f} points below the site average "
            "on average: harsher than the crowd."
        )
    return f"{username} rates in line with the site average."
