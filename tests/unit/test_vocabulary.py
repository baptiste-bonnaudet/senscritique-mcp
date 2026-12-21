"""Unit tests for the vocabulary translation layer."""

from __future__ import annotations

import pytest
from senscritique import CollectionAction, Universe

from senscritique_mcp.errors import ToolFailure
from senscritique_mcp.vocabulary import (
    STATUSES,
    UNIVERSES,
    resolve_status,
    resolve_universe,
    status_label,
    universe_label,
)

UNIVERSE_SYNONYMS = {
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

STATUS_SYNONYMS = {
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


@pytest.mark.parametrize("alias", list(UNIVERSES))
def test_resolve_universe_accepts_every_canonical_alias(alias: str) -> None:
    assert resolve_universe(alias) == UNIVERSES[alias]


@pytest.mark.parametrize(("synonym", "canonical"), list(UNIVERSE_SYNONYMS.items()))
def test_resolve_universe_folds_synonyms(synonym: str, canonical: str) -> None:
    assert resolve_universe(synonym) == UNIVERSES[canonical]


def test_resolve_universe_is_case_and_space_insensitive() -> None:
    assert resolve_universe("TV Show") == Universe.TV_SHOW
    assert resolve_universe("  Movie  ") == Universe.MOVIE


def test_resolve_universe_falls_back_to_default_when_blank() -> None:
    assert resolve_universe(None) == Universe.MOVIE
    assert resolve_universe("") == Universe.MOVIE
    assert resolve_universe("   ") == Universe.MOVIE
    assert resolve_universe(None, default=Universe.BOOK) == Universe.BOOK


def test_resolve_universe_rejects_unknown_value() -> None:
    with pytest.raises(ToolFailure) as excinfo:
        resolve_universe("podcast")
    message = str(excinfo.value)
    assert "podcast" in message
    for alias in UNIVERSES:
        assert alias in message


@pytest.mark.parametrize("alias", list(STATUSES))
def test_resolve_status_accepts_every_canonical_alias(alias: str) -> None:
    assert resolve_status(alias) == STATUSES[alias]


@pytest.mark.parametrize(("synonym", "canonical"), list(STATUS_SYNONYMS.items()))
def test_resolve_status_folds_synonyms(synonym: str, canonical: str) -> None:
    assert resolve_status(synonym) == STATUSES[canonical]


def test_resolve_status_falls_back_to_default_when_blank() -> None:
    assert resolve_status(None) == CollectionAction.DONE
    assert resolve_status("") == CollectionAction.DONE
    assert resolve_status(None, default=CollectionAction.WISH) == CollectionAction.WISH


def test_resolve_status_rejects_unknown_value() -> None:
    with pytest.raises(ToolFailure) as excinfo:
        resolve_status("archived")
    message = str(excinfo.value)
    assert "archived" in message
    for alias in STATUSES:
        assert alias in message


@pytest.mark.parametrize("alias", list(UNIVERSES))
def test_universe_label_round_trips(alias: str) -> None:
    assert universe_label(resolve_universe(alias)) == alias


def test_universe_label_of_none_is_none() -> None:
    assert universe_label(None) is None


def test_universe_label_accepts_the_raw_api_string() -> None:
    assert universe_label("tvShow") == "tv-show"


def test_universe_label_names_the_universes_the_library_added() -> None:
    assert universe_label("game") == "game"
    assert universe_label("musicAlbum") == "album"
    assert universe_label("comicBook") == "comic"
    assert universe_label("musicTrack") == "track"


def test_universe_label_passes_unmapped_universes_through() -> None:
    assert universe_label("season") == "season"


@pytest.mark.parametrize("alias", list(STATUSES))
def test_status_label_round_trips(alias: str) -> None:
    assert status_label(resolve_status(alias)) == alias


def test_status_label_accepts_the_raw_api_string() -> None:
    assert status_label("DONE") == "finished"


def test_status_label_of_done_is_finished() -> None:
    """The glossary forbids "seen"/"watched": DONE must read as "finished"."""
    assert status_label(CollectionAction.DONE) == "finished"


@pytest.mark.parametrize("synonym", ["seen", "watched"])
def test_forbidden_synonyms_fold_to_finished(synonym: str) -> None:
    resolved = resolve_status(synonym)
    assert resolved == CollectionAction.DONE
    assert status_label(resolved) == "finished"


@pytest.mark.parametrize(
    ("alias", "member"),
    [
        ("game", Universe.GAME),
        ("comic", Universe.COMIC_BOOK),
        ("album", Universe.MUSIC_ALBUM),
        ("track", Universe.MUSIC_TRACK),
    ],
)
def test_resolve_universe_maps_the_new_universes(alias: str, member: Universe) -> None:
    assert resolve_universe(alias) is member
