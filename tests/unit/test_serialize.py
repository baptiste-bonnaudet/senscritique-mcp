"""Unit tests for the trimmed JSON shapes in ``serialize.py``."""

from __future__ import annotations

import datetime
from typing import Any

from senscritique import (
    CastMember,
    CollectionAction,
    ContactSummary,
    Provider,
    RatingHistogram,
    Review,
    SeasonSummary,
    ShoutSummary,
    Universe,
    UserCollectionItem,
    WorkDetails,
    WorkSummary,
)

from senscritique_mcp.serialize import (
    BODY_LIMIT,
    absolute_url,
    collection_item,
    compact,
    review,
    shout,
    work_details,
    work_summary,
)


def test_absolute_url_prefixes_a_site_relative_path() -> None:
    assert (
        absolute_url("/film/parasite/123456")
        == "https://www.senscritique.com/film/parasite/123456"
    )


def test_absolute_url_leaves_an_already_absolute_url_alone() -> None:
    assert absolute_url("https://example.com/x") == "https://example.com/x"
    assert absolute_url("http://example.com/x") == "http://example.com/x"


def test_absolute_url_returns_none_for_empty_input() -> None:
    assert absolute_url(None) is None
    assert absolute_url("") is None


def test_compact_drops_none_empty_string_and_empty_collections() -> None:
    payload: dict[str, Any] = {"a": None, "b": "", "c": [], "d": {}, "e": "kept"}
    assert compact(payload) == {"e": "kept"}


def test_compact_keeps_zero_and_false() -> None:
    payload: dict[str, Any] = {"count": 0, "flag": False, "dropped": None}
    assert compact(payload) == {"count": 0, "flag": False}


def _work_summary(**overrides: object) -> WorkSummary:
    defaults: dict[str, object] = {
        "id": 1,
        "title": "Parasite",
        "original_title": "Parasite",
        "year": 2019,
        "url": "/film/parasite/123456",
        "rating": 8.5,
        "universe": Universe.MOVIE,
    }
    defaults.update(overrides)
    return WorkSummary(**defaults)  # type: ignore[arg-type]


def test_work_summary_drops_original_title_when_it_equals_the_title() -> None:
    work = _work_summary(title="Parasite", original_title="Parasite")
    payload = work_summary(work)
    assert "original_title" not in payload


def test_work_summary_keeps_original_title_when_it_differs() -> None:
    work = _work_summary(title="Parasite", original_title="Gisaengchung")
    payload = work_summary(work)
    assert payload["original_title"] == "Gisaengchung"


def test_work_summary_relabels_universe_to_tv_show() -> None:
    work = _work_summary(universe=Universe.TV_SHOW)
    payload = work_summary(work)
    assert payload["universe"] == "tv-show"


def test_work_summary_carries_an_absolute_url() -> None:
    work = _work_summary(url="/film/parasite/123456")
    payload = work_summary(work)
    assert payload["url"] == "https://www.senscritique.com/film/parasite/123456"


def _work_details(**overrides: object) -> WorkDetails:
    defaults: dict[str, object] = {
        "id": 1,
        "title": "The Wire",
        "original_title": "The Wire",
        "year": 2002,
        "universe": Universe.TV_SHOW,
        "rating": 9.2,
        "rating_count": 1000,
        "synopsis": "A show about Baltimore.",
        "duration_seconds": 3600,
        "release_date": datetime.date(2002, 6, 2),
        "genres": ("drama",),
        "creators": ("David Simon",),
        "number_of_seasons": 5,
        "url": "/serie/the-wire/12345",
    }
    defaults.update(overrides)
    return WorkDetails(**defaults)  # type: ignore[arg-type]


def test_work_details_returns_basic_block_by_default() -> None:
    details = _work_details(
        cast=(CastMember(name="Dominic West"),),
        rating_histogram=RatingHistogram(counts=(1, 1, 1, 1, 1, 1, 1, 1, 1, 1)),
        seasons=(SeasonSummary(id=1, title="Season 1"),),
        similar=(_work_summary(),),
        providers=(Provider(web_url="https://example.com", provider_id=1),),
    )
    payload = work_details(details)

    assert payload["universe"] == "tv-show"
    for heavy_key in (
        "cast",
        "rating_histogram",
        "seasons",
        "similar",
        "streaming_on",
        "vod_offers",
        "alternative_titles",
        "screenwriters",
        "producers",
        "stats",
    ):
        assert heavy_key not in payload


def test_work_details_grows_heavy_keys_when_full() -> None:
    details = _work_details(
        cast=(CastMember(name="Dominic West"),),
        rating_histogram=RatingHistogram(counts=(1, 1, 1, 1, 1, 1, 1, 1, 1, 1)),
        seasons=(SeasonSummary(id=1, title="Season 1"),),
        similar=(_work_summary(),),
        providers=(Provider(web_url="https://example.com", provider_id=1),),
    )
    payload = work_details(details, full=True)

    assert payload["cast"] == [{"name": "Dominic West"}]
    assert payload["rating_histogram"] == {
        "counts_by_score": dict(enumerate((1, 1, 1, 1, 1, 1, 1, 1, 1, 1), start=1))
    }
    assert payload["seasons"] == [{"id": 1, "title": "Season 1"}]
    assert payload["similar"] == [work_summary(_work_summary())]
    assert payload["streaming_on"] == [{"url": "https://example.com"}]


def test_work_details_carries_director_ids_so_person_works_can_follow_them() -> None:
    details = _work_details(
        directed_by=(ContactSummary(id=7, name="Bong Joon-ho", url="/personne/7"),),
        written_by=(ContactSummary(id=8, name="Han Jin-won"),),
        produced_by=(ContactSummary(id=9, name="Kwak Sin-ae"),),
    )

    basic = work_details(details)
    full = work_details(details, full=True)

    assert basic["directed_by"] == [
        {
            "id": 7,
            "name": "Bong Joon-ho",
            "url": "https://www.senscritique.com/personne/7",
        }
    ]
    assert "written_by" not in basic
    assert full["written_by"] == [{"id": 8, "name": "Han Jin-won"}]
    assert full["produced_by"] == [{"id": 9, "name": "Kwak Sin-ae"}]


def test_work_details_full_omits_empty_heavy_blocks() -> None:
    details = _work_details()
    payload = work_details(details, full=True)

    for heavy_key in ("cast", "rating_histogram", "seasons", "similar", "streaming_on"):
        assert heavy_key not in payload


def test_collection_item_carries_status_and_both_ratings() -> None:
    work = _work_summary(rating=7.9)
    item = UserCollectionItem(
        work=work,
        action=CollectionAction.DONE,
        user_rating=8,
        date_done=datetime.date(2024, 1, 1),
        review_url="/film/parasite/123456/critique/1",
    )
    payload = collection_item(item)

    assert payload["status"] == "finished"
    assert payload["user_rating"] == 8
    assert payload["site_rating"] == 7.9
    assert payload["date_done"] == "2024-01-01"
    assert payload["review_url"] == (
        "https://www.senscritique.com/film/parasite/123456/critique/1"
    )


def test_review_truncates_a_long_body_only_when_asked() -> None:
    long_body = "x" * (BODY_LIMIT + 100)
    item = Review(id=1, url="/film/x/1/critique/1", title="Great", body_raw=long_body)

    without_body = review(item)
    assert "body" not in without_body

    with_body = review(item, with_body=True)
    assert with_body["body"].endswith("...")
    assert len(with_body["body"]) == BODY_LIMIT + len("...")


def test_shout_truncates_a_long_body() -> None:
    long_body = "y" * (BODY_LIMIT + 50)
    item = ShoutSummary(id=1, body=long_body, url="/film/x/1")

    payload = shout(item)
    assert payload["body"].endswith("...")
    assert len(payload["body"]) == BODY_LIMIT + len("...")
