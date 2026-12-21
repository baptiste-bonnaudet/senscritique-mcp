"""Works: finding one, reading its details, reading what people said about it."""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from ..client import get_client
from ..crawl import take
from ..errors import ToolFailure, guard
from ..serialize import review as serialize_review
from ..serialize import shout as serialize_shout
from ..serialize import work_details, work_summary
from ..vocabulary import resolve_universe, universe_label

MAX_LIMIT = 50


def register(server: MCPServer[None]) -> None:
    """Register the work tools."""

    @server.tool(
        name="senscritique_search",
        description=(
            "Search SensCritique for works by title. Returns compact results "
            "with the work id needed by the other tools, the site's average "
            "rating, and a link. Titles are usually French; the original title "
            "is returned when it differs."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_search(
        query: Annotated[str, Field(description="Words to search for in titles.")],
        universe: Annotated[
            str | None,
            Field(
                description=(
                    "Restrict to one universe: movie, tv-show, book, game, "
                    "comic, album or track."
                )
            ),
        ] = None,
        limit: Annotated[
            int, Field(description="How many results to return.", ge=1, le=MAX_LIMIT)
        ] = 10,
        offset: Annotated[
            int, Field(description="How many results to skip.", ge=0)
        ] = 0,
    ) -> dict[str, Any]:
        client = get_client()
        target = resolve_universe(universe) if universe else None
        results = await client.search(query, target, limit=limit, offset=offset)
        payload: dict[str, Any] = {"query": query}
        if target is not None:
            payload["universe"] = universe_label(target)
        # results stays even when empty: an absent key would read as an error.
        payload |= {
            "count": len(results),
            "results": [work_summary(work) for work in results],
        }
        return payload

    @server.tool(
        name="senscritique_work",
        description=(
            "Read one work's SensCritique page: rating, synopsis, genres, "
            "creators and release date. Pass detail='full' for the heavy "
            "blocks (cast, rating histogram, streaming availability, VOD "
            "offers, seasons, similar works)."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_work(
        work: Annotated[
            int | str,
            Field(description="The work's numeric id, or its senscritique.com URL."),
        ],
        detail: Annotated[
            str,
            Field(description="Depth of the answer: 'basic' or 'full'."),
        ] = "basic",
    ) -> dict[str, Any]:
        if detail not in {"basic", "full"}:
            raise ToolFailure(f"unknown detail {detail!r}; expected basic or full")
        client = get_client()
        details = await client.work_details(work)
        return work_details(details, full=detail == "full")

    @server.tool(
        name="senscritique_work_opinions",
        description=(
            "Read what SensCritique users wrote about a work: long-form "
            "reviews (kind='reviews') or short comments (kind='shouts'). "
            "Review bodies are omitted unless with_body is true, since a page "
            "of full reviews is long."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_work_opinions(
        work: Annotated[
            int | str, Field(description="The work's numeric id, or its URL.")
        ],
        kind: Annotated[
            str,
            Field(description="'reviews' for long-form, 'shouts' for comments."),
        ] = "reviews",
        limit: Annotated[
            int, Field(description="How many to return.", ge=1, le=MAX_LIMIT)
        ] = 10,
        offset: Annotated[int, Field(description="How many to skip.", ge=0)] = 0,
        opinion_filter: Annotated[
            str | None,
            Field(
                description=("Reviews only: positive, negative, recommend or scout.")
            ),
        ] = None,
        sort: Annotated[
            str | None,
            Field(description=("Order: date_desc, date_asc, or likes (reviews only).")),
        ] = None,
        with_body: Annotated[
            bool,
            Field(description="Include review text (truncated). Costs context."),
        ] = False,
    ) -> dict[str, Any]:
        client = get_client()
        page_size = min(offset + limit, MAX_LIMIT)

        payload: list[dict[str, Any]]
        if kind == "reviews":
            reviews, has_more = await take(
                client.work_reviews(
                    work,
                    filter=_review_filter(opinion_filter),
                    sort_by=_review_sort(sort),
                    page_size=page_size,
                ),
                offset=offset,
                limit=limit,
            )
            payload = [serialize_review(item, with_body=with_body) for item in reviews]
        elif kind == "shouts":
            if opinion_filter is not None:
                raise ToolFailure("opinion_filter applies to reviews, not shouts")
            shouts, has_more = await take(
                client.work_shouts(work, order=_shout_sort(sort), page_size=page_size),
                offset=offset,
                limit=limit,
            )
            payload = [serialize_shout(item) for item in shouts]
        else:
            raise ToolFailure(f"unknown kind {kind!r}; expected reviews or shouts")

        return {
            "work": work,
            "kind": kind,
            "offset": offset,
            "count": len(payload),
            "has_more": has_more,
            "next_offset": offset + len(payload) if has_more else None,
            "items": payload,
        }


def _review_filter(value: str | None) -> str | None:
    """Map the tool's filter words onto the library's ReviewFilter."""
    if value is None:
        return None
    allowed = {
        "positive": "POSITIVE",
        "negative": "NEGATIVE",
        "recommend": "RECOMMEND",
        "scout": "SCOUT",
    }
    resolved = allowed.get(value.strip().lower())
    if resolved is None:
        raise ToolFailure(
            f"unknown opinion_filter {value!r}; expected one of: {', '.join(allowed)}"
        )
    return resolved


def _review_sort(value: str | None) -> str | None:
    if value is None:
        return None
    allowed = {
        "date_desc": "DATE_DESC",
        "date_asc": "DATE_ASC",
        "likes": "LIKE_POSITIVE_COUNT",
    }
    resolved = allowed.get(value.strip().lower())
    if resolved is None:
        raise ToolFailure(
            f"unknown sort {value!r}; expected one of: {', '.join(allowed)}"
        )
    return resolved


def _shout_sort(value: str | None) -> str | None:
    if value is None:
        return None
    allowed = {"date_desc": "DATE_DESC", "date_asc": "DATE_ASC"}
    resolved = allowed.get(value.strip().lower())
    if resolved is None:
        raise ToolFailure(
            f"unknown sort {value!r}; expected one of: {', '.join(allowed)}"
        )
    return resolved
