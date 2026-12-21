"""Browse: walking the catalogue without a search query, and the roulette."""

from __future__ import annotations

from typing import Annotated, Any, Final

from mcp.server.mcpserver import MCPServer
from pydantic import Field
from senscritique import (
    DiscoveryMood,
    DiscoveryType,
    GenreSort,
    ReleaseSort,
    StreamingSort,
    Universe,
)

from ..client import authenticated_client, get_client
from ..crawl import take
from ..errors import ToolFailure, guard
from ..serialize import compact, work_summary
from ..serialize import discovery as serialize_discovery
from ..serialize import genre as serialize_genre
from ..serialize import list_item as serialize_list_item
from ..serialize import list_summary as serialize_list_summary
from ..serialize import streaming_provider as serialize_streaming_provider
from ..serialize import topchart_entry as serialize_topchart_entry
from ..vocabulary import resolve_universe, universe_label

MAX_LIMIT: Final = 50
MAX_OFFSET: Final = 500
# How far past offset + limit one page read is willing to ask the API for,
# same ceiling as the collection crawler uses.
PAGE_SIZE_CAP: Final = 100

_KINDS: Final = (
    "topchart",
    "top10",
    "genre",
    "releases",
    "streaming",
    "genres",
    "providers",
)

_GENRE_SORTS: Final[dict[str, GenreSort]] = {
    "popularity": GenreSort.POPULARITY_DESC,
    "rating": GenreSort.RATING_DESC,
    "release_date": GenreSort.DATE_RELEASE_DESC,
    "title": GenreSort.TITLE_ASC,
}
_RELEASE_SORTS: Final[dict[str, ReleaseSort]] = {
    "popularity": ReleaseSort.POPULARITY,
    "rating": ReleaseSort.RATING,
}
_STREAMING_SORTS: Final[dict[str, StreamingSort]] = {
    "popularity": StreamingSort.POPULARITY_DESC,
    "rating": StreamingSort.RATING_DESC,
    "release_date": StreamingSort.DATE_RELEASE_DESC,
}


def _kebab(name: str) -> str:
    return name.lower().replace("_", "-")


_MOODS: Final[dict[str, DiscoveryMood]] = {_kebab(m.name): m for m in DiscoveryMood}
_QUALITIES: Final[dict[str, DiscoveryType]] = {_kebab(t.name): t for t in DiscoveryType}


def register(server: MCPServer[None]) -> None:
    """Register the browse tools."""

    @server.tool(
        name="senscritique_browse",
        description=(
            "Walk the SensCritique catalogue without a search query; kind "
            "picks how. 'topchart' is SensCritique's own Top 111 ranking of a "
            "universe. 'top10' is the site's aggregated Top 100 of Top 10s "
            "list. 'genre' browses a universe, optionally narrowed to one "
            "genre (ids come from kind='genres'). 'releases' browses a "
            "universe by release date, newest first, optionally narrowed to "
            "one year. 'streaming' browses what is streaming, filtered by "
            "provider, genre and year (provider ids come from "
            "kind='providers'). 'genres' lists a universe's genre catalogue, "
            "one cheap request. 'providers' lists the streaming services "
            "SensCritique knows about, one cheap request, universe-"
            "independent. topchart, genres and providers cost a single "
            "request; top10, genre, releases and streaming page through "
            "results and may cost several, subject to the 2.5 second rate "
            "limit."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_browse(
        kind: Annotated[
            str,
            Field(
                description=(
                    "One of: topchart, top10, genre, releases, streaming, "
                    "genres, providers."
                )
            ),
        ],
        universe: Annotated[
            str,
            Field(
                description=(
                    "movie, tv-show, book, game, comic, album or track. "
                    "Ignored by kind='providers', "
                    "which is universe-independent."
                )
            ),
        ] = "movie",
        limit: Annotated[
            int,
            Field(
                description=(
                    "How many items to return. Ignored by kind='genres' and "
                    "kind='providers', which always return the whole list."
                ),
                ge=1,
                le=MAX_LIMIT,
            ),
        ] = 20,
        offset: Annotated[
            int,
            Field(
                description=(
                    "How many items to skip. Ignored by kind='genres' and "
                    "kind='providers'."
                ),
                ge=0,
                le=MAX_OFFSET,
            ),
        ] = 0,
        genre_id: Annotated[
            int | None,
            Field(
                description=(
                    "Narrow to one genre; ids come from kind='genres'. "
                    "Applies to kind='genre' and kind='streaming'."
                )
            ),
        ] = None,
        year: Annotated[
            int | None,
            Field(
                description=(
                    "Narrow to one release year. Applies to kind='releases' "
                    "and kind='streaming'."
                )
            ),
        ] = None,
        provider_ids: Annotated[
            list[int] | None,
            Field(
                description=(
                    "Narrow to these streaming providers; ids come from "
                    "kind='providers'. Applies to kind='streaming' only."
                )
            ),
        ] = None,
        sort: Annotated[
            str | None,
            Field(
                description=(
                    "One of popularity, rating, release_date, title, "
                    "whichever the kind supports: kind='genre' takes all "
                    "four, kind='releases' takes popularity and rating, "
                    "kind='streaming' takes popularity, rating and "
                    "release_date."
                )
            ),
        ] = None,
    ) -> dict[str, Any]:
        if kind not in _KINDS:
            raise ToolFailure(
                f"unknown kind {kind!r}; expected one of: {', '.join(_KINDS)}"
            )

        client = get_client()

        if kind == "providers":
            if universe != "movie":
                raise ToolFailure(
                    "universe does not apply to kind='providers'; providers "
                    "are universe-independent"
                )
            _reject(genre_id, "genre_id", kind, ("genre", "streaming"))
            _reject(year, "year", kind, ("releases", "streaming"))
            _reject(provider_ids, "provider_ids", kind, ("streaming",))
            _sort_for(kind, sort, {})
            providers = await client.providers()
            return {
                "kind": kind,
                "count": len(providers),
                "items": [serialize_streaming_provider(p) for p in providers],
            }

        target = resolve_universe(universe)

        if kind == "genres":
            _reject(genre_id, "genre_id", kind, ("genre", "streaming"))
            _reject(year, "year", kind, ("releases", "streaming"))
            _reject(provider_ids, "provider_ids", kind, ("streaming",))
            _sort_for(kind, sort, {})
            genres = await client.genres(target)
            return {
                "kind": kind,
                "universe": universe_label(target),
                "count": len(genres),
                "items": [serialize_genre(g) for g in genres],
            }

        if kind == "topchart":
            _reject(genre_id, "genre_id", kind, ("genre", "streaming"))
            _reject(year, "year", kind, ("releases", "streaming"))
            _reject(provider_ids, "provider_ids", kind, ("streaming",))
            _sort_for(kind, sort, {})
            ranked = await client.topchart(target, limit=limit, offset=offset)
            items = [serialize_topchart_entry(e) for e in ranked]
            # The client returns exactly the requested window with no total;
            # a full page is the only signal that more may follow.
            has_more = len(ranked) == limit
            return _listing_payload(
                kind=kind,
                universe=target,
                filters={},
                items=items,
                has_more=has_more,
                offset=offset,
            )

        if kind == "top10":
            _reject(genre_id, "genre_id", kind, ("genre", "streaming"))
            _reject(year, "year", kind, ("releases", "streaming"))
            _reject(provider_ids, "provider_ids", kind, ("streaming",))
            _sort_for(kind, sort, {})
            list_ = await client.top10_list(target)
            page_size = min(offset + limit, PAGE_SIZE_CAP)
            list_entries, has_more = await take(
                client.list_items(list_.id, page_size=page_size),
                offset=offset,
                limit=limit,
            )
            items = [serialize_list_item(e) for e in list_entries]
            payload = _listing_payload(
                kind=kind,
                universe=target,
                filters={},
                items=items,
                has_more=has_more,
                offset=offset,
            )
            payload["list"] = serialize_list_summary(list_)
            return payload

        if kind == "genre":
            _reject(year, "year", kind, ("releases", "streaming"))
            _reject(provider_ids, "provider_ids", kind, ("streaming",))
            genre_sort = _sort_for(kind, sort, _GENRE_SORTS)
            page_size = min(offset + limit, PAGE_SIZE_CAP)
            works, has_more = await take(
                client.genre_products(
                    target, genre_id, order=genre_sort, page_size=page_size
                ),
                offset=offset,
                limit=limit,
            )
            items = [work_summary(w) for w in works]
            filters = compact({"genre_id": genre_id, "sort": _normalize(sort)})
            return _listing_payload(
                kind=kind,
                universe=target,
                filters=filters,
                items=items,
                has_more=has_more,
                offset=offset,
            )

        if kind == "releases":
            _reject(genre_id, "genre_id", kind, ("genre", "streaming"))
            _reject(provider_ids, "provider_ids", kind, ("streaming",))
            release_sort = _sort_for(kind, sort, _RELEASE_SORTS)
            page_size = min(offset + limit, PAGE_SIZE_CAP)
            works, has_more = await take(
                client.products_by_release(
                    target, year=year, sort_by=release_sort, page_size=page_size
                ),
                offset=offset,
                limit=limit,
            )
            items = [work_summary(w) for w in works]
            filters = compact({"year": year, "sort": _normalize(sort)})
            return _listing_payload(
                kind=kind,
                universe=target,
                filters=filters,
                items=items,
                has_more=has_more,
                offset=offset,
            )

        # kind == "streaming"
        streaming_sort = _sort_for(kind, sort, _STREAMING_SORTS)
        page_size = min(offset + limit, PAGE_SIZE_CAP)
        works, has_more = await take(
            client.streaming_explorer(
                target,
                provider_ids=provider_ids,
                genre_ids=[genre_id] if genre_id is not None else None,
                years=[year, year] if year is not None else None,
                order=streaming_sort,
                page_size=page_size,
            ),
            offset=offset,
            limit=limit,
        )
        items = [work_summary(w) for w in works]
        filters = compact(
            {
                "provider_ids": provider_ids,
                "genre_id": genre_id,
                "year": year,
                "sort": _normalize(sort),
            }
        )
        return _listing_payload(
            kind=kind,
            universe=target,
            filters=filters,
            items=items,
            has_more=has_more,
            offset=offset,
        )

    @server.tool(
        name="senscritique_roulette",
        description=(
            "Spin SensCritique's own roulette. Returns two public picks: a "
            "fresh release and a popular work, steered by mood and quality "
            "bucket. The wish and recommendation slots populate when the "
            "server has credentials configured (the wishlist slot also "
            "needs a non-empty wishlist); hide_finished drops works the "
            "account already marked finished. Pass exclude_ids to re-roll "
            "without works already offered."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_roulette(
        universe: Annotated[
            str, Field(description="movie, tv-show, book, game, comic, album or track.")
        ] = "movie",
        mood: Annotated[
            str | None,
            Field(description=f"One of: {', '.join(_MOODS)}."),
        ] = None,
        quality: Annotated[
            str | None,
            Field(description=f"One of: {', '.join(_QUALITIES)}."),
        ] = None,
        exclude_ids: Annotated[
            list[int] | None,
            Field(
                description=(
                    "Work ids to exclude, so a re-roll skips works already offered."
                )
            ),
        ] = None,
        hide_finished: Annotated[
            bool,
            Field(
                description=(
                    "Drop works the authenticated account already marked "
                    "finished. Needs server credentials."
                )
            ),
        ] = False,
    ) -> dict[str, Any]:
        target = resolve_universe(universe)
        if hide_finished:
            auth_client = await authenticated_client()
            result = await auth_client.discover_products(
                target,
                mood=_resolve_choice(mood, _MOODS, "mood"),
                type=_resolve_choice(quality, _QUALITIES, "quality"),
                excluded_ids=exclude_ids,
                hide_seen=True,
            )
        else:
            client = get_client()
            result = await client.discover_products(
                target,
                mood=_resolve_choice(mood, _MOODS, "mood"),
                type=_resolve_choice(quality, _QUALITIES, "quality"),
                excluded_ids=exclude_ids,
            )
        return {"universe": universe_label(target)} | serialize_discovery(result)


def _reject(value: object, name: str, kind: str, applicable: tuple[str, ...]) -> None:
    """Fail loudly when a filter is passed to a kind that ignores it."""
    if value is None:
        return
    where = " or ".join(f"kind={k!r}" for k in applicable)
    raise ToolFailure(f"{name} only applies to {where}, not kind={kind!r}")


def _sort_for[T](kind: str, sort: str | None, mapping: dict[str, T]) -> T | None:
    """Map a friendly sort word onto the library enum ``kind`` accepts."""
    if sort is None:
        return None
    if not mapping:
        raise ToolFailure(
            f"kind={kind!r} does not take sort; sort applies to kind='genre', "
            "kind='releases' or kind='streaming'"
        )
    resolved = mapping.get(sort.strip().lower())
    if resolved is None:
        valid = ", ".join(mapping)
        raise ToolFailure(
            f"unknown sort {sort!r} for kind={kind!r}; expected one of: {valid}"
        )
    return resolved


def _normalize(sort: str | None) -> str | None:
    return sort.strip().lower() if sort else None


def _resolve_choice[T](
    value: str | None, mapping: dict[str, T], label: str
) -> T | None:
    if value is None:
        return None
    resolved = mapping.get(value.strip().lower())
    if resolved is None:
        valid = ", ".join(mapping)
        raise ToolFailure(f"unknown {label} {value!r}; expected one of: {valid}")
    return resolved


def _listing_payload(
    *,
    kind: str,
    universe: Universe,
    filters: dict[str, Any],
    items: list[dict[str, Any]],
    has_more: bool,
    offset: int,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "universe": universe_label(universe),
        "filters": filters,
        "count": len(items),
        "has_more": has_more,
        "next_offset": offset + len(items) if has_more else None,
        "items": items,
    }
