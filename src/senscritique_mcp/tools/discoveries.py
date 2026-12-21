"""Discoveries: what a person you like has worked on that you have not got to."""

from __future__ import annotations

from typing import Annotated, Any, Final

from mcp.server.mcpserver import MCPServer
from pydantic import Field
from senscritique import CollectionAction, ContactProductSort

from ..client import get_client, resolve_username
from ..config import max_collection_items
from ..crawl import CollectionQuery, fetch_collection, take
from ..errors import ToolFailure, guard
from ..serialize import work_summary
from ..vocabulary import resolve_universe, universe_label

MAX_LIMIT: Final = 25
MAX_PEOPLE: Final = 8
# How much headroom to ask a person's credit list for, so filtering out
# whatever the user already rated or wishlisted still leaves ``limit`` works.
ASK_MULTIPLIER: Final = 3
ASK_CAP: Final = 60

_SORTS: Final[dict[str, ContactProductSort]] = {
    "rating": ContactProductSort.RATING_DESC,
    "release_date": ContactProductSort.DATE_RELEASE_DESC,
    "popularity": ContactProductSort.POPULARITY_DESC,
}

# The API's own profession tags, as they appear on a person's professions
# field. Following the role that earned someone a place in the profile is what
# keeps a beloved director from coming back with documentaries he was merely
# interviewed for.
_ROLES: Final[dict[str, str]] = {
    "director": "directors",
    "screenwriter": "screenwriters",
    "producer": "producers",
    "actor": "actors",
}


def _resolve_role(value: str | None) -> str | None:
    """Map the tool's role word onto the API's profession tag."""
    if value is None:
        return None
    resolved = _ROLES.get(value.strip().lower())
    if resolved is None:
        valid = ", ".join(_ROLES)
        raise ToolFailure(f"unknown role {value!r}; expected one of: {valid}")
    return resolved


def _resolve_sort(value: str | None) -> ContactProductSort | None:
    """Map the tool's sort word onto ``ContactProductSort``.

    Only the universe-wide orders are exposed: ``LAST_ACTION_DESC``,
    ``MY_RATING_DESC`` and ``SCOUT_RATING_DESC`` are per-viewer and meaningless
    without an authenticated session.
    """
    if value is None:
        return None
    resolved = _SORTS.get(value.strip().lower())
    if resolved is None:
        valid = ", ".join(_SORTS)
        raise ToolFailure(f"unknown sort {value!r}; expected one of: {valid}")
    return resolved


def register(server: MCPServer[None]) -> None:
    """Register the discoveries tool."""

    @server.tool(
        name="senscritique_discoveries",
        description=(
            "For each person id, everything credited to them in this universe "
            "that is absent from a user's collection: not rated and not "
            "wishlisted (see excluded_statuses on every answer). Pass the "
            "person ids from a Taste Profile's people section (directors, "
            "screenwriters, actors) to surface what that person has made that "
            "the user has not gotten to yet. Does not return each person's "
            "name: the underlying listing does not carry it, and fetching it "
            "would cost a request per person, so the caller is expected to "
            "already have the names from the Taste Profile that supplied "
            "these ids. Each person costs one or more rate-limited requests, "
            "so at most 8 people per call; ask for the most promising ones "
            "first. The first call also reads the user's rated and wishlisted "
            "works to know what to exclude, which is already cached when a "
            "Taste Profile was built in this session."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_discoveries(
        people: Annotated[
            list[int],
            Field(description="Person ids, from a Taste Profile's people section."),
        ],
        username: Annotated[
            str | None,
            Field(
                description=(
                    "The user whose collection to check against; defaults to "
                    "the Default User."
                )
            ),
        ] = None,
        universe: Annotated[
            str,
            Field(
                description="One of movie, tv-show, book, game, comic, album or track."
            ),
        ] = "movie",
        limit: Annotated[
            int,
            Field(
                description="How many works to return per person.", ge=1, le=MAX_LIMIT
            ),
        ] = 10,
        role: Annotated[
            str | None,
            Field(
                description=(
                    "Follow one role only: director, screenwriter, producer or "
                    "actor. Pass the section of the Taste Profile these ids "
                    "came from. Without it, every credit counts, which returns "
                    "documentaries a director merely appeared in."
                )
            ),
        ] = None,
        sort: Annotated[
            str | None,
            Field(
                description=(
                    "Order per person's works: rating, release_date, popularity."
                )
            ),
        ] = None,
    ) -> dict[str, Any]:
        if len(people) > MAX_PEOPLE:
            raise ToolFailure(
                f"{len(people)} people given; at most {MAX_PEOPLE} per call, "
                "since each person costs requests. Ask for the most promising "
                "people first."
            )
        resolved_username = resolve_username(username)
        resolved_universe = resolve_universe(universe)
        resolved_sort = _resolve_sort(sort)
        resolved_role = _resolve_role(role)

        rated_slice = await fetch_collection(
            CollectionQuery(
                username=resolved_username,
                universe=resolved_universe,
                status=CollectionAction.RATING,
            ),
            max_collection_items(),
        )
        wishlist_slice = await fetch_collection(
            CollectionQuery(
                username=resolved_username,
                universe=resolved_universe,
                status=CollectionAction.WISH,
            ),
            max_collection_items(),
        )
        excluded_ids = {item.work.id for item in rated_slice.items}
        excluded_ids.update(item.work.id for item in wishlist_slice.items)

        client = get_client()
        ask = min(limit * ASK_MULTIPLIER, ASK_CAP)
        people_payload: list[dict[str, Any]] = []
        for person_id in people:
            iterator = client.contact_products(
                person_id,
                resolved_universe,
                profession=resolved_role,
                order=resolved_sort,
                page_size=min(ask, 100),
            )
            candidates, crawl_has_more = await take(iterator, offset=0, limit=ask)
            filtered = [work for work in candidates if work.id not in excluded_ids]
            kept = filtered[:limit]
            people_payload.append(
                {
                    "person_id": person_id,
                    "count": len(kept),
                    "has_more": len(filtered) > limit or crawl_has_more,
                    "items": [work_summary(work) for work in kept],
                }
            )

        return {
            "username": resolved_username,
            "universe": universe_label(resolved_universe),
            "excluded_statuses": ["rated", "wishlist"],
            "count": sum(entry["count"] for entry in people_payload),
            "people": people_payload,
        }
