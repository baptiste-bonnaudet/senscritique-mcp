"""The escape hatch: one dispatcher tool reaching the rest of the library.

Ten core tools cover what an agent asks for most; everything else the library
exposes (lists, polls, people, franchises, release calendars) is whitelisted
here as data, one :class:`Operation` per entry, so the catalogue an agent
reads and the validation a call goes through are generated from the same
declaration and can never drift apart.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, Final

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from .. import serialize
from ..client import authenticated_client, get_client
from ..crawl import take
from ..errors import ToolFailure, guard
from ..vocabulary import resolve_universe

DEFAULT_LIMIT: Final = 20
MAX_LIMIT: Final = 50
DEFAULT_OFFSET: Final = 0
MAX_OFFSET: Final = 500
MAX_PAGE_SIZE: Final = 100

_UNIVERSE_DESCRIPTION: Final = (
    "Restrict to one universe: movie, tv-show, book, game, comic, album or track."
)


@dataclass(frozen=True, slots=True)
class ParamSpec:
    """One parameter of a whitelisted operation."""

    name: str
    type: str
    required: bool
    description: str
    default: Any = None


@dataclass(frozen=True, slots=True)
class Operation:
    """One whitelisted library operation reachable through senscritique_call."""

    name: str
    summary: str
    params: tuple[ParamSpec, ...]
    handler: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


_TYPE_CHECKERS: Final[dict[str, Callable[[Any], bool]]] = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "id": lambda v: isinstance(v, int | str) and not isinstance(v, bool),
}


def _clamp_limit(value: int) -> int:
    return max(1, min(value, MAX_LIMIT))


def _clamp_offset(value: int) -> int:
    return max(0, min(value, MAX_OFFSET))


def _page_size(offset: int, limit: int) -> int:
    """A crawl page size close to the window asked for, capped at 100."""
    return min(offset + limit, MAX_PAGE_SIZE)


def _listing(
    items: list[Any], offset: int, has_more: bool, serializer: Callable[[Any], Any]
) -> dict[str, Any]:
    """The envelope every paginated dispatch operation answers with."""
    payload = [serializer(item) for item in items]
    return {
        "count": len(payload),
        "has_more": has_more,
        "next_offset": offset + len(payload) if has_more else None,
        "items": payload,
    }


async def _native_page[T](
    fetch: Callable[[int, int], Awaitable[list[T]]], *, offset: int, limit: int
) -> tuple[list[T], bool]:
    """One window from a library call that already accepts limit and offset.

    Asks for one extra item to learn whether more follow, the same trick
    :func:`~..crawl.take` plays on an iterator, without an unbounded walk.
    """
    items = await fetch(limit + 1, offset)
    has_more = len(items) > limit
    return items[:limit], has_more


def _optional_universe(value: str | None) -> Any:
    """A resolved universe, or None when the caller wants every universe."""
    return resolve_universe(value) if value else None


# -- operation handlers -------------------------------------------------------


async def _autocomplete(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    hits = await client.autocomplete(
        p["keywords"], _optional_universe(p["universe"]), limit=_clamp_limit(p["limit"])
    )
    return {"count": len(hits), "items": [serialize.autocomplete_hit(h) for h in hits]}


async def _search_users(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    hits, has_more = await _native_page(
        lambda lim, off: client.search_users(p["query"], limit=lim, offset=off),
        offset=offset,
        limit=limit,
    )
    return _listing(hits, offset, has_more, serialize.user_search_hit)


async def _search_lists(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    hits, has_more = await _native_page(
        lambda lim, off: client.search_lists(p["query"], limit=lim, offset=off),
        offset=offset,
        limit=limit,
    )
    return _listing(hits, offset, has_more, serialize.list_search_hit)


async def _list_details(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    result = await client.list_details(p["id"])
    return serialize.list_summary(result)


async def _list_items(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    iterator = client.list_items(p["id"], page_size=_page_size(offset, limit))
    items, has_more = await take(iterator, offset=offset, limit=limit)
    return _listing(items, offset, has_more, serialize.list_item)


async def _search_polls(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    hits, has_more = await _native_page(
        lambda lim, off: client.search_polls(p["query"], limit=lim, offset=off),
        offset=offset,
        limit=limit,
    )
    return _listing(hits, offset, has_more, serialize.poll_search_hit)


async def _polls(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    universe = _optional_universe(p["universe"])
    hits, has_more = await _native_page(
        lambda lim, off: client.polls(universe, limit=lim, offset=off),
        offset=offset,
        limit=limit,
    )
    return _listing(hits, offset, has_more, serialize.poll_summary)


async def _top_polls(_: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    polls = await client.top_polls()
    return {"count": len(polls), "items": [serialize.poll_summary(p) for p in polls]}


async def _poll(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    result = await client.poll(p["id"])
    return serialize.poll_summary(result)


async def _poll_works(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    iterator = client.poll_works(p["id"], page_size=_page_size(offset, limit))
    items, has_more = await take(iterator, offset=offset, limit=limit)
    return _listing(items, offset, has_more, serialize.work_summary)


async def _review(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    result = await client.review(p["id"])
    return serialize.review(result, with_body=True)


async def _person(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    result = await client.contact(p["id"])
    return serialize.contact_details(result)


async def _person_works(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    iterator = client.contact_products(
        p["id"],
        _optional_universe(p["universe"]),
        profession=p["profession"],
        page_size=_page_size(offset, limit),
    )
    items, has_more = await take(iterator, offset=offset, limit=limit)
    return _listing(items, offset, has_more, serialize.work_summary)


async def _search_people(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    hits, has_more = await _native_page(
        lambda lim, off: client.search_contacts(p["query"], limit=lim, offset=off),
        offset=offset,
        limit=limit,
    )
    return _listing(hits, offset, has_more, serialize.contact_search_hit)


async def _franchise_works(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    iterator = client.group_products(
        p["franchise_id"],
        _optional_universe(p["universe"]),
        page_size=_page_size(offset, limit),
    )
    items, has_more = await take(iterator, offset=offset, limit=limit)
    return _listing(items, offset, has_more, serialize.work_summary)


async def _releases_by_month(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    iterator = client.products_by_month(
        p["year"],
        p["month"],
        resolve_universe(p["universe"]),
        page_size=_page_size(offset, limit),
    )
    items, has_more = await take(iterator, offset=offset, limit=limit)
    return _listing(items, offset, has_more, serialize.work_summary)


async def _releases_by_day(p: dict[str, Any]) -> dict[str, Any]:
    client = get_client()
    offset = _clamp_offset(p["offset"])
    limit = _clamp_limit(p["limit"])
    iterator = client.products_by_day(
        p["year"],
        p["month"],
        p["day"],
        resolve_universe(p["universe"]),
        page_size=_page_size(offset, limit),
    )
    items, has_more = await take(iterator, offset=offset, limit=limit)
    return _listing(items, offset, has_more, serialize.work_summary)


async def _versus(p: dict[str, Any]) -> dict[str, Any]:
    client = await authenticated_client()
    result = await client.versus(p["username"], resolve_universe(p["universe"]))
    return serialize.versus(result)


async def _my_list_items(p: dict[str, Any]) -> dict[str, Any]:
    client = await authenticated_client()
    items = await client.list_items_minimal(p["list_id"])
    return {
        "count": len(items),
        "items": [serialize.list_item_minimal(i) for i in items],
    }


# -- the whitelist --------------------------------------------------------

_ID_PARAM: Final = "The numeric id, or the senscritique.com URL, of the {thing}."
_LIMIT_PARAM: Final = ParamSpec(
    "limit", "integer", False, "How many results to return (max 50).", DEFAULT_LIMIT
)
_OFFSET_PARAM: Final = ParamSpec(
    "offset", "integer", False, "How many results to skip (max 500).", DEFAULT_OFFSET
)

WHITELIST: Final[tuple[Operation, ...]] = (
    Operation(
        "autocomplete",
        "Instant-search suggestions mixing works and people for one query.",
        (
            ParamSpec(
                "keywords",
                "string",
                True,
                "Words to search for; matches works and people.",
            ),
            ParamSpec(
                "universe",
                "string",
                False,
                f"{_UNIVERSE_DESCRIPTION} Omit to search every universe.",
                None,
            ),
            _LIMIT_PARAM,
        ),
        _autocomplete,
    ),
    Operation(
        "search_users",
        "Search SensCritique user accounts by name.",
        (
            ParamSpec("query", "string", True, "Words to search for in usernames."),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _search_users,
    ),
    Operation(
        "search_lists",
        "Search SensCritique lists by title.",
        (
            ParamSpec("query", "string", True, "Words to search for in list titles."),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _search_lists,
    ),
    Operation(
        "list_details",
        "Read a list's metadata (label, author, work count) without its items.",
        (ParamSpec("id", "id", True, _ID_PARAM.format(thing="list")),),
        _list_details,
    ),
    Operation(
        "list_items",
        "Read a list's works, in order.",
        (
            ParamSpec("id", "id", True, _ID_PARAM.format(thing="list")),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _list_items,
    ),
    Operation(
        "search_polls",
        "Search polls by title.",
        (
            ParamSpec("query", "string", True, "Words to search for in poll titles."),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _search_polls,
    ),
    Operation(
        "polls",
        "Browse polls, optionally by universe.",
        (
            ParamSpec(
                "universe",
                "string",
                False,
                f"{_UNIVERSE_DESCRIPTION} Omit to browse every universe.",
                None,
            ),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _polls,
    ),
    Operation(
        "top_polls",
        "Read the currently featured polls.",
        (),
        _top_polls,
    ),
    Operation(
        "poll",
        "Read a poll's metadata without its ranked works.",
        (ParamSpec("id", "id", True, _ID_PARAM.format(thing="poll")),),
        _poll,
    ),
    Operation(
        "poll_works",
        "Read a poll's ranked works.",
        (
            ParamSpec("id", "id", True, _ID_PARAM.format(thing="poll")),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _poll_works,
    ),
    Operation(
        "review",
        "Read one review in full, including its body.",
        (
            ParamSpec(
                "id",
                "id",
                True,
                "The review's numeric id, or its senscritique.com URL (as found "
                "in a collection item's review_url).",
            ),
        ),
        _review,
    ),
    Operation(
        "person",
        "Read a person's (or company's) profile: professions, bio, credited "
        "work counts.",
        (ParamSpec("id", "id", True, _ID_PARAM.format(thing="person or company")),),
        _person,
    ),
    Operation(
        "person_works",
        "Read the works a person is credited on, optionally filtered by profession.",
        (
            ParamSpec("id", "id", True, _ID_PARAM.format(thing="person or company")),
            ParamSpec(
                "universe",
                "string",
                False,
                f"{_UNIVERSE_DESCRIPTION} Omit for every universe.",
                None,
            ),
            ParamSpec(
                "profession",
                "string",
                False,
                "One of the raw API tags from a person call's professions "
                "field (for example directors, actors, producers); read them "
                "from a person call first. Omit for every credit.",
                None,
            ),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _person_works,
    ),
    Operation(
        "search_people",
        "Search people, companies, labels and studios by name.",
        (
            ParamSpec("query", "string", True, "Words to search for in names."),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _search_people,
    ),
    Operation(
        "franchise_works",
        "Read the works belonging to a franchise.",
        (
            ParamSpec(
                "franchise_id",
                "integer",
                True,
                "The franchise's numeric id, from a work's franchises field.",
            ),
            ParamSpec(
                "universe",
                "string",
                False,
                f"{_UNIVERSE_DESCRIPTION} Omit for every universe.",
                None,
            ),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _franchise_works,
    ),
    Operation(
        "releases_by_month",
        "Browse the works released in one calendar month.",
        (
            ParamSpec("year", "integer", True, "The calendar year, for example 2026."),
            ParamSpec("month", "integer", True, "The calendar month, 1 through 12."),
            ParamSpec(
                "universe",
                "string",
                False,
                f"{_UNIVERSE_DESCRIPTION} Defaults to movie.",
                None,
            ),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _releases_by_month,
    ),
    Operation(
        "releases_by_day",
        "Browse the works released on one exact date.",
        (
            ParamSpec("year", "integer", True, "The calendar year, for example 2026."),
            ParamSpec("month", "integer", True, "The calendar month, 1 through 12."),
            ParamSpec("day", "integer", True, "The day of the month, 1 through 31."),
            ParamSpec(
                "universe",
                "string",
                False,
                f"{_UNIVERSE_DESCRIPTION} Defaults to movie.",
                None,
            ),
            _LIMIT_PARAM,
            _OFFSET_PARAM,
        ),
        _releases_by_day,
    ),
    Operation(
        "versus",
        "Compare the server's authenticated account's tastes against another "
        "user's, not the Default User's. Needs server credentials (fails "
        "with auth_not_configured otherwise); only the perfect_match slot "
        "has verified population semantics, the other five are unverified.",
        (
            ParamSpec("username", "string", True, "The other user to compare against."),
            ParamSpec(
                "universe",
                "string",
                False,
                f"{_UNIVERSE_DESCRIPTION} Defaults to movie.",
                None,
            ),
        ),
        _versus,
    ),
    Operation(
        "my_list_items",
        "Read a list's items in the cheap, unhydrated view: id and position "
        "only, no work details. Author-only: it works only on lists the "
        "authenticated account created and refuses any other, even a public "
        "one. Needs server credentials. For a hydrated view of any public "
        "list, use the list_items operation instead.",
        (
            ParamSpec(
                "list_id",
                "id",
                True,
                "The numeric id, or the senscritique.com URL, of a list the "
                "authenticated account authored.",
            ),
        ),
        _my_list_items,
    ),
)

_BY_NAME: Final[dict[str, Operation]] = {op.name: op for op in WHITELIST}


def _catalogue_entry(op: Operation) -> dict[str, Any]:
    return {
        "name": op.name,
        "summary": op.summary,
        "params": [
            {
                "name": spec.name,
                "type": spec.type,
                "required": spec.required,
                "description": spec.description,
            }
            for spec in op.params
        ],
    }


def _catalogue(requested: str | None = None) -> dict[str, Any]:
    """The whitelist, agent-readable: every operation, its params, one line each."""
    result: dict[str, Any] = {"operations": [_catalogue_entry(op) for op in WHITELIST]}
    if requested is not None:
        result["requested"] = requested
        result["message"] = (
            f"{requested!r} is not a senscritique_call operation; see "
            "operations for the whitelist."
        )
    return result


def _validate(op: Operation, params: dict[str, Any]) -> dict[str, Any]:
    """Resolved params for ``op``, or a ToolFailure naming what is wrong."""
    accepted = ", ".join(spec.name for spec in op.params) or "(none)"
    unknown = sorted(set(params) - {spec.name for spec in op.params})
    if unknown:
        raise ToolFailure(
            f"unknown param {unknown[0]!r} for operation {op.name!r}; "
            f"accepted params: {accepted}"
        )
    resolved: dict[str, Any] = {}
    for spec in op.params:
        if spec.name in params:
            value = params[spec.name]
            if not _TYPE_CHECKERS[spec.type](value):
                raise ToolFailure(
                    f"param {spec.name!r} for operation {op.name!r} must be "
                    f"{spec.type}, got {value!r}; accepted params: {accepted}"
                )
            resolved[spec.name] = value
        elif spec.required:
            raise ToolFailure(
                f"missing required param {spec.name!r} for operation "
                f"{op.name!r}; accepted params: {accepted}"
            )
        else:
            resolved[spec.name] = spec.default
    return resolved


def register(server: MCPServer[None]) -> None:
    """Register the dispatch tool."""

    @server.tool(
        name="senscritique_call",
        description=(
            "Reaches every whitelisted SensCritique operation the core tools "
            "do not cover (lists, polls, people, franchises, release "
            "calendars); any id argument accepts a numeric id or a "
            "senscritique.com URL. Call it with no operation to see the full "
            "catalogue of operation names, params and one-line summaries. "
            "Each operation is capped like the core tools: at most 50 "
            "results per call, page further with offset."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_call(
        operation: Annotated[
            str | None,
            Field(
                description=(
                    "The whitelisted operation to run. Omit to get the "
                    "catalogue of every operation this tool reaches."
                )
            ),
        ] = None,
        params: Annotated[
            dict[str, Any] | None,
            Field(
                description=(
                    "The operation's arguments, by name; see the catalogue "
                    "for each operation's accepted params."
                )
            ),
        ] = None,
    ) -> dict[str, Any]:
        if operation is None:
            return _catalogue()
        op = _BY_NAME.get(operation)
        if op is None:
            return _catalogue(requested=operation)
        resolved = _validate(op, params or {})
        return await op.handler(resolved)
