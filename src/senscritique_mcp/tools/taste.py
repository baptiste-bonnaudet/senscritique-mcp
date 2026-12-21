"""Taste: how two users' collections relate inside one universe."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field
from senscritique import CollectionAction, Universe, UserCollectionItem

from ..cache import CACHE, cache_key
from ..client import resolve_username
from ..config import max_collection_items
from ..crawl import CollectionQuery, CollectionSlice, fetch_collection
from ..errors import ToolFailure, guard
from ..serialize import work_summary
from ..vocabulary import resolve_status, resolve_universe, status_label, universe_label

MAX_LIMIT = 50

# Ratings this close still count as agreement, not disagreement.
_AGREEMENT_TOLERANCE = 1

# The rating floor for a "love": high enough that both users clearly rate a
# work well, not merely tolerate it.
_LOVE_THRESHOLD = 8


def register(server: MCPServer[None]) -> None:
    """Register the taste tools."""

    @server.tool(
        name="senscritique_taste_comparison",
        description=(
            "Compare how two users' tastes relate in one universe: works they "
            "both finished, where their ratings disagree, and what each loves "
            "that the other has not touched at all. Reach for this when the "
            "question is about taste, not about a single work. A cold "
            "comparison walks both users' collections and can take a minute; "
            "comparing the same pair again is served from cache."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_taste_comparison(
        other_username: Annotated[
            str, Field(description="The second user to compare against.")
        ],
        username: Annotated[
            str | None,
            Field(
                description=("The first user to compare. Defaults to the Default User.")
            ),
        ] = None,
        universe: Annotated[
            str,
            Field(
                description=(
                    "Universe to compare: movie, tv-show, book, game, comic, "
                    "album or track."
                )
            ),
        ] = "movie",
        status: Annotated[
            str,
            Field(description="Collection status to compare, e.g. finished."),
        ] = "finished",
        limit: Annotated[
            int,
            Field(
                description="Cap on the length of each returned list.",
                ge=1,
                le=MAX_LIMIT,
            ),
        ] = 15,
    ) -> dict[str, Any]:
        first = resolve_username(username)
        second = other_username.strip()
        if not second:
            raise ToolFailure("other_username is required")

        resolved_universe = resolve_universe(universe)
        resolved_status = resolve_status(status)

        key = cache_key(
            "taste-comparison",
            first.lower(),
            second.lower(),
            resolved_universe.value,
            resolved_status.value,
            limit,
        )

        async def compute() -> dict[str, Any]:
            return await _compare(
                first, second, resolved_universe, resolved_status, limit
            )

        return await CACHE.get_or_compute(key, compute)


async def _compare(
    first: str,
    second: str,
    universe: Universe,
    status: CollectionAction,
    limit: int,
) -> dict[str, Any]:
    # Sequential on purpose: the library rate limits globally, so running
    # these concurrently would not speed anything up and only makes a
    # mid-crawl failure harder to reason about.
    first_slice = await fetch_collection(
        CollectionQuery(username=first, universe=universe, status=status),
        max_collection_items(),
    )
    second_slice = await fetch_collection(
        CollectionQuery(username=second, universe=universe, status=status),
        max_collection_items(),
    )

    first_index = _index_by_work(first_slice)
    second_index = _index_by_work(second_slice)

    shared_ids = first_index.keys() & second_index.keys()
    only_first_ids = first_index.keys() - second_index.keys()
    only_second_ids = second_index.keys() - first_index.keys()

    both_rated = [
        (first_index[work_id], second_index[work_id])
        for work_id in shared_ids
        if first_index[work_id].user_rating is not None
        and second_index[work_id].user_rating is not None
    ]

    return {
        "universe": universe_label(universe),
        "status": status_label(status),
        "users": {
            "first": {
                "username": first,
                "works_counted": first_slice.count,
                "complete": first_slice.exhausted,
            },
            "second": {
                "username": second,
                "works_counted": second_slice.count,
                "complete": second_slice.exhausted,
            },
        },
        "shared_count": len(shared_ids),
        "only_first_count": len(only_first_ids),
        "only_second_count": len(only_second_ids),
        "both_rated": len(both_rated),
        **_gap_stats(first, second, both_rated),
        "agreement": _agreement(both_rated),
        "biggest_disagreements": _biggest_disagreements(both_rated, limit),
        "shared_loves": _shared_loves(both_rated, limit),
        "first_only_loves": _one_sided_loves(first_index, only_first_ids, limit),
        "second_only_loves": _one_sided_loves(second_index, only_second_ids, limit),
    }


def _index_by_work(
    collection: CollectionSlice,
) -> dict[int, UserCollectionItem]:
    return {item.work.id: item for item in collection.items}


def _gap_stats(
    first: str,
    second: str,
    both_rated: list[tuple[UserCollectionItem, UserCollectionItem]],
) -> dict[str, Any]:
    if not both_rated:
        return {
            "average_gap": None,
            "average_gap_reading": (
                "no works rated by both users, so no gap to compare."
            ),
        }
    gaps = [_gap(a, b) for a, b in both_rated]
    average = round(sum(gaps) / len(gaps), 2)
    if average > 0:
        reading = (
            f"{first} rates shared works {average} points higher than "
            f"{second} on average."
        )
    elif average < 0:
        reading = (
            f"{second} rates shared works {abs(average)} points higher than "
            f"{first} on average."
        )
    else:
        reading = f"{first} and {second} rate shared works the same on average."
    return {"average_gap": average, "average_gap_reading": reading}


def _gap(first_item: UserCollectionItem, second_item: UserCollectionItem) -> int:
    assert first_item.user_rating is not None
    assert second_item.user_rating is not None
    return first_item.user_rating - second_item.user_rating


def _agreement(
    both_rated: list[tuple[UserCollectionItem, UserCollectionItem]],
) -> dict[str, Any]:
    if not both_rated:
        return {"percentage": None, "agreeing_count": 0, "both_rated_count": 0}
    agreeing = sum(1 for a, b in both_rated if abs(_gap(a, b)) <= _AGREEMENT_TOLERANCE)
    percentage = round(100 * agreeing / len(both_rated))
    return {
        "percentage": percentage,
        "agreeing_count": agreeing,
        "both_rated_count": len(both_rated),
    }


def _biggest_disagreements(
    both_rated: list[tuple[UserCollectionItem, UserCollectionItem]],
    limit: int,
) -> list[dict[str, Any]]:
    ordered = sorted(both_rated, key=lambda pair: abs(_gap(*pair)), reverse=True)
    return [_rated_pair(a, b) for a, b in ordered[:limit]]


def _shared_loves(
    both_rated: list[tuple[UserCollectionItem, UserCollectionItem]],
    limit: int,
) -> list[dict[str, Any]]:
    loved = [
        (a, b)
        for a, b in both_rated
        if a.user_rating is not None
        and b.user_rating is not None
        and a.user_rating >= _LOVE_THRESHOLD
        and b.user_rating >= _LOVE_THRESHOLD
    ]
    ordered = sorted(
        loved,
        key=lambda pair: (pair[0].user_rating or 0) + (pair[1].user_rating or 0),
        reverse=True,
    )
    return [_rated_pair(a, b) for a, b in ordered[:limit]]


def _rated_pair(
    first_item: UserCollectionItem, second_item: UserCollectionItem
) -> dict[str, Any]:
    payload = work_summary(first_item.work)
    payload |= {
        "first_rating": first_item.user_rating,
        "second_rating": second_item.user_rating,
        "gap": _gap(first_item, second_item),
    }
    return payload


def _one_sided_loves(
    index: dict[int, UserCollectionItem],
    only_ids: set[int],
    limit: int,
) -> list[dict[str, Any]]:
    loved = [
        index[work_id]
        for work_id in only_ids
        if (index[work_id].user_rating or 0) >= _LOVE_THRESHOLD
    ]
    ordered = sorted(loved, key=lambda item: item.user_rating or 0, reverse=True)
    return [_love(item) for item in ordered[:limit]]


def _love(item: UserCollectionItem) -> dict[str, Any]:
    payload = work_summary(item.work)
    # Named like the shared-work keys: a bare "rating" would read as the
    # site average, which work_summary already carries as site_rating.
    payload["user_rating"] = item.user_rating
    return payload
