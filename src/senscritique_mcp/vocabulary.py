"""The translation layer between the agent's words and the library's.

Agents say ``tv-show`` and ``wishlist``; the API says ``tvShow`` and ``WISH``.
Every alias accepted here is listed in ``CONTEXT.md``: one friendly,
universe-neutral name per collection status, kebab-case universes. Unknown
input fails loudly with the list of valid values, because a silent fallback
would send an agent a confidently wrong answer.
"""

from __future__ import annotations

from typing import Final

from senscritique import CollectionAction, Universe

from .errors import ToolFailure

UNIVERSES: Final[dict[str, Universe]] = {
    "movie": Universe.MOVIE,
    "tv-show": Universe.TV_SHOW,
    "book": Universe.BOOK,
    "game": Universe.GAME,
    "comic": Universe.COMIC_BOOK,
    "album": Universe.MUSIC_ALBUM,
    "track": Universe.MUSIC_TRACK,
}

# Spellings an agent may reach for, folded onto the canonical ones above.
_UNIVERSE_SYNONYMS: Final[dict[str, str]] = {
    "film": "movie",
    "movies": "movie",
    "tv": "tv-show",
    "tvshow": "tv-show",
    "tv_show": "tv-show",
    "series": "tv-show",
    "show": "tv-show",
    "books": "book",
    "games": "game",
    "video-game": "game",
    "comics": "comic",
    "comic-book": "comic",
    "albums": "album",
    "tracks": "track",
    "song": "track",
}

STATUSES: Final[dict[str, CollectionAction]] = {
    "finished": CollectionAction.DONE,
    "wishlist": CollectionAction.WISH,
    "in-progress": CollectionAction.CURRENT,
    "recommended": CollectionAction.RECOMMEND,
    "rated": CollectionAction.RATING,
    "to-buy": CollectionAction.SHOPPING_LIST,
    "recent": CollectionAction.RECENT,
}

_STATUS_SYNONYMS: Final[dict[str, str]] = {
    "done": "finished",
    "seen": "finished",
    "watched": "finished",
    "read": "finished",
    "wish": "wishlist",
    "want": "wishlist",
    "current": "in-progress",
    "in_progress": "in-progress",
    "watching": "in-progress",
    "reading": "in-progress",
    "recommend": "recommended",
    "rating": "rated",
    "shopping-list": "to-buy",
    "shopping_list": "to-buy",
    "to_buy": "to-buy",
}

_STATUS_LABELS: Final[dict[CollectionAction, str]] = {
    action: alias for alias, action in STATUSES.items()
}

_UNIVERSE_LABELS: Final[dict[str, str]] = {
    universe.value: alias for alias, universe in UNIVERSES.items()
}


def _normalize(value: str) -> str:
    return value.strip().lower().replace(" ", "-")


def resolve_universe(
    value: str | None, *, default: Universe = Universe.MOVIE
) -> Universe:
    """Map a universe alias onto the library enum."""
    if value is None or not value.strip():
        return default
    key = _normalize(value)
    key = _UNIVERSE_SYNONYMS.get(key, key)
    universe = UNIVERSES.get(key)
    if universe is None:
        valid = ", ".join(UNIVERSES)
        raise ToolFailure(f"unknown universe {value!r}; expected one of: {valid}")
    return universe


def universe_label(universe: Universe | str | None) -> str | None:
    """The agent-facing spelling of a universe.

    A universe the library does not map keeps the API's own spelling rather
    than raising, so a universe SensCritique adds later never breaks a read.
    """
    if universe is None:
        return None
    key = universe.value if isinstance(universe, Universe) else str(universe)
    return _UNIVERSE_LABELS.get(key, key)


def resolve_status(
    value: str | None, *, default: CollectionAction = CollectionAction.DONE
) -> CollectionAction:
    """Map a collection status alias onto the library enum."""
    if value is None or not value.strip():
        return default
    key = _normalize(value)
    key = _STATUS_SYNONYMS.get(key, key)
    status = STATUSES.get(key)
    if status is None:
        valid = ", ".join(STATUSES)
        raise ToolFailure(f"unknown status {value!r}; expected one of: {valid}")
    return status


def status_label(action: CollectionAction | str) -> str:
    """The agent-facing spelling of a collection status."""
    if isinstance(action, CollectionAction):
        return _STATUS_LABELS.get(action, action.value.lower())
    return _STATUS_LABELS.get(CollectionAction(action), str(action).lower())
