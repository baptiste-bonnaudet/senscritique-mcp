"""Unit tests for the Taste Profile build engine.

``profile.py`` is exercised directly here, below the tool layer: sampling,
batch enrichment (and its caching), and the payload the agent eventually
saves.
"""

from __future__ import annotations

import datetime

import pytest
from senscritique import CollectionAction, Universe, UserCollectionItem

from senscritique_mcp import profile
from senscritique_mcp.profile import (
    Accumulator,
    Credit,
    Enrichment,
    ProfileQuery,
    Sample,
    build_payload,
    enrich_batch,
    select_sample,
)

from .fakes import (
    FakeClient,
    install_fake_client,
    make_cast_member,
    make_collection_item,
    make_contact_summary,
    make_work,
    make_work_details,
)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeClient:
    return install_fake_client(
        monkeypatch,
        "senscritique_mcp.crawl.get_client",
        "senscritique_mcp.profile.get_client",
    )


def _query(**overrides: object) -> ProfileQuery:
    defaults: dict[str, object] = {
        "username": "bbo8",
        "universe": Universe.MOVIE,
        "loved": 2,
        "disliked": 2,
    }
    defaults.update(overrides)
    return ProfileQuery(**defaults)  # type: ignore[arg-type]


def _rated_item(work_id: int, rating: int) -> UserCollectionItem:
    return make_collection_item(
        make_work(work_id, f"Work {work_id}"),
        action=CollectionAction.RATING,
        user_rating=rating,
    )


def _enrichment(
    work_id: int,
    rating: int,
    *,
    genres: tuple[str, ...] = (),
    directors: tuple[Credit, ...] = (),
    writers: tuple[Credit, ...] = (),
    actors: tuple[Credit, ...] = (),
    year: int | None = None,
) -> Enrichment:
    return Enrichment(
        work_id=work_id,
        title=f"Work {work_id}",
        year=year,
        url=f"/film/work/{work_id}",
        user_rating=rating,
        genres=genres,
        directors=directors,
        writers=writers,
        actors=actors,
    )


# -- select_sample -----------------------------------------------------------


@pytest.mark.anyio
async def test_select_sample_takes_top_and_bottom_highest_first(
    fake: FakeClient,
) -> None:
    """Six rated works and one unrated one; loved=2, disliked=2.

    Ordered by rating descending: 1(10), 2(8), 3(6), 7(5), 4(4), 5(2).
    loved is the top two: 1, 2. disliked is the bottom two of that order,
    4 and 5, reversed (worst first): 5, 4. The unrated work 6 never appears.
    """
    fake.collection_items = [
        make_collection_item(
            make_work(1), action=CollectionAction.RATING, user_rating=10
        ),
        make_collection_item(
            make_work(2), action=CollectionAction.RATING, user_rating=8
        ),
        make_collection_item(
            make_work(3), action=CollectionAction.RATING, user_rating=6
        ),
        make_collection_item(
            make_work(4), action=CollectionAction.RATING, user_rating=4
        ),
        make_collection_item(
            make_work(5), action=CollectionAction.RATING, user_rating=2
        ),
        make_collection_item(
            make_work(6), action=CollectionAction.RATING, user_rating=None
        ),
        make_collection_item(
            make_work(7), action=CollectionAction.RATING, user_rating=5
        ),
    ]

    sample = await select_sample(_query(loved=2, disliked=2))

    assert [item.work.id for item in sample.items] == [1, 2, 5, 4]
    assert sample.rated_count == 6
    assert sample.collection_complete is True


@pytest.mark.anyio
async def test_select_sample_never_repeats_a_work_on_overlap(
    fake: FakeClient,
) -> None:
    """Three rated works, loved=2 and disliked=2 overlap on the middle one."""
    fake.collection_items = [
        make_collection_item(
            make_work(1), action=CollectionAction.RATING, user_rating=9
        ),
        make_collection_item(
            make_work(2), action=CollectionAction.RATING, user_rating=5
        ),
        make_collection_item(
            make_work(3), action=CollectionAction.RATING, user_rating=1
        ),
    ]

    sample = await select_sample(_query(loved=2, disliked=2))

    ids = [item.work.id for item in sample.items]
    assert ids == [1, 2, 3]
    assert len(ids) == len(set(ids))
    assert sample.rated_count == 3


@pytest.mark.anyio
async def test_select_sample_reports_incomplete_collection(
    fake: FakeClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("senscritique_mcp.crawl.max_collection_items", lambda: 2)
    monkeypatch.setattr("senscritique_mcp.profile.max_collection_items", lambda: 2)
    fake.collection_items = [
        make_collection_item(
            make_work(i), action=CollectionAction.RATING, user_rating=10 - i
        )
        for i in range(5)
    ]

    sample = await select_sample(_query(loved=2, disliked=0))

    assert sample.collection_complete is False


# -- enrich_batch --------------------------------------------------------


@pytest.mark.anyio
async def test_enrich_batch_fetches_only_its_window_and_advances_the_cursor(
    fake: FakeClient,
) -> None:
    items = [_rated_item(i, 10 - i) for i in range(1, 6)]  # ids 1..5
    sample = Sample(items=items, collection_complete=True, rated_count=5)
    query = _query()
    for i in range(1, 6):
        fake.work_details_by_id[i] = make_work_details(id=i, title=f"Work {i}")

    accumulator, cursor = await enrich_batch(query, sample, cursor=0, batch=2)
    assert cursor == 2
    assert set(accumulator.enriched) == {1, 2}
    assert [c.args[0] for c in fake.calls_named("work_details")] == [1, 2]

    accumulator, cursor = await enrich_batch(query, sample, cursor=2, batch=2)
    assert cursor == 4
    assert set(accumulator.enriched) == {1, 2, 3, 4}

    # Short final window: only one work remains, so the cursor advances by 1.
    accumulator, cursor = await enrich_batch(query, sample, cursor=4, batch=2)
    assert cursor == 5
    assert set(accumulator.enriched) == {1, 2, 3, 4, 5}
    assert [c.args[0] for c in fake.calls_named("work_details")] == [1, 2, 3, 4, 5]


@pytest.mark.anyio
async def test_enrich_batch_skips_works_already_enriched(fake: FakeClient) -> None:
    items = [_rated_item(i, 10 - i) for i in range(1, 4)]  # ids 1..3
    sample = Sample(items=items, collection_complete=True, rated_count=3)
    query = _query()
    for i in range(1, 4):
        fake.work_details_by_id[i] = make_work_details(id=i)

    await enrich_batch(query, sample, cursor=0, batch=1)  # enriches work 1
    accumulator, _ = await enrich_batch(query, sample, cursor=0, batch=3)

    assert set(accumulator.enriched) == {1, 2, 3}
    # Work 1 was already enriched: it must not be fetched a second time.
    assert [c.args[0] for c in fake.calls_named("work_details")] == [1, 2, 3]


@pytest.mark.anyio
async def test_enrich_batch_caches_work_details_across_overlapping_profiles(
    fake: FakeClient,
) -> None:
    """A second profile over an overlapping sample re-reads nothing already
    fetched by the first, since work details are cached by work id alone."""
    for i in range(1, 4):
        fake.work_details_by_id[i] = make_work_details(id=i, title=f"Work {i}")

    query_a = _query(username="alice")
    sample_a = Sample(
        items=[_rated_item(1, 9), _rated_item(2, 8)],
        collection_complete=True,
        rated_count=2,
    )
    await enrich_batch(query_a, sample_a, cursor=0, batch=2)
    assert len(fake.calls_named("work_details")) == 2

    query_b = _query(username="bob")
    sample_b = Sample(
        items=[_rated_item(2, 7), _rated_item(3, 6)],
        collection_complete=True,
        rated_count=2,
    )
    accumulator_b, cursor_b = await enrich_batch(query_b, sample_b, cursor=0, batch=2)

    assert cursor_b == 2
    assert set(accumulator_b.enriched) == {2, 3}
    # Work 2 was already cached by profile A's run: only work 3 is a new call.
    assert len(fake.calls_named("work_details")) == 3


@pytest.mark.anyio
async def test_enrich_batch_drops_uncredited_cast_and_caps_at_top_billed(
    fake: FakeClient,
) -> None:
    """Only the top-billed eight of a cast are considered, and a cast member
    with no person id (a name the API could not resolve to a Person) is
    dropped outright."""
    cast = (
        *(make_cast_member(f"Actor {i}", person_id=i) for i in range(1, 10)),
        make_cast_member("Uncredited Extra", person_id=None),
    )
    assert len(cast) == 10
    fake.work_details_by_id[1] = make_work_details(id=1, cast=cast)

    items = [_rated_item(1, 9)]
    sample = Sample(items=items, collection_complete=True, rated_count=1)
    accumulator, _ = await enrich_batch(_query(), sample, cursor=0, batch=1)

    actor_ids = [a.id for a in accumulator.enriched[1].actors]
    assert actor_ids == list(range(1, 9))  # only the first eight, in order
    assert 9 not in actor_ids  # ninth-billed: past the cap


@pytest.mark.anyio
async def test_enrich_batch_reads_directors_and_writers_from_contact_summaries(
    fake: FakeClient,
) -> None:
    """Directors and screenwriters come from ``directed_by``/``written_by``,
    the new id-carrying fields, not the older plain-name ``creators`` and
    ``screenwriters``."""
    fake.work_details_by_id[1] = make_work_details(
        id=1,
        creators=("Ignored Plain Name",),
        screenwriters=("Also Ignored",),
        directed_by=(make_contact_summary(101, "Bong Joon-ho", url="/contact/101"),),
        written_by=(make_contact_summary(102, "Han Jin-won"),),
    )
    items = [_rated_item(1, 9)]
    sample = Sample(items=items, collection_complete=True, rated_count=1)

    accumulator, _ = await enrich_batch(_query(), sample, cursor=0, batch=1)

    enrichment = accumulator.enriched[1]
    assert enrichment.directors == (
        Credit(id=101, name="Bong Joon-ho", url="/contact/101"),
    )
    assert enrichment.writers == (Credit(id=102, name="Han Jin-won", url=None),)


# -- build_payload: pivot and verdict margins --------------------------------


def test_build_payload_pivot_and_verdicts() -> None:
    """Five works averaging to a pivot of 6.0. Thriller sits 2.0 above (a
    seek, since SEEK_MARGIN is 0.5), Drama 2.0 below (an avoid, since
    AVOID_MARGIN is 1.0), and Comedy sits right on the pivot (mixed)."""
    enriched = {
        1: _enrichment(1, 9, genres=("Thriller",)),
        2: _enrichment(2, 7, genres=("Thriller",)),
        3: _enrichment(3, 5, genres=("Drama",)),
        4: _enrichment(4, 3, genres=("Drama",)),
        5: _enrichment(5, 6, genres=("Comedy",)),
    }
    accumulator = Accumulator(enriched=enriched)
    sample = Sample(items=[], collection_complete=True, rated_count=5)
    query = _query(loved=5, disliked=0)

    payload = build_payload(
        query, accumulator, sample, cursor=0, built_at=datetime.date(2026, 1, 1)
    )

    assert payload["average_rating_in_sample"] == 6.0

    seek = {g["name"]: g for g in payload["genres"]["seek"]}
    avoid = {g["name"]: g for g in payload["genres"]["avoid"]}
    assert seek["Thriller"]["average_rating"] == 8.0
    assert seek["Thriller"]["verdict"] == "seek"
    assert avoid["Drama"]["average_rating"] == 4.0
    assert avoid["Drama"]["verdict"] == "avoid"
    # Comedy sits on the pivot, so it says nothing either way and neither
    # list carries it.
    assert "Comedy" not in seek
    assert "Comedy" not in avoid

    assert "6.0" in payload["reading"]
    assert "0.5" in payload["reading"]
    assert "1.0" in payload["reading"]


# -- build_payload: inclusion rules -------------------------------------


def test_build_payload_inclusion_rules_for_people() -> None:
    """A director and a screenwriter appear even with a single work behind
    them; an actor needs two appearances to be kept."""
    director = Credit(id=1, name="Dir A", url=None)
    writer = Credit(id=2, name="Writer A", url=None)
    actor_once = Credit(id=10, name="Actor Once", url=None)
    actor_twice = Credit(id=11, name="Actor Twice", url=None)

    enriched = {
        1: _enrichment(
            1, 8, directors=(director,), writers=(writer,), actors=(actor_once,)
        ),
        2: _enrichment(2, 6, actors=(actor_twice,)),
        3: _enrichment(3, 4, actors=(actor_twice,)),
    }
    accumulator = Accumulator(enriched=enriched)
    sample = Sample(items=[], collection_complete=True, rated_count=3)
    query = _query(loved=3, disliked=0)

    payload = build_payload(
        query, accumulator, sample, cursor=0, built_at=datetime.date(2026, 1, 1)
    )

    people = payload["people"]
    # Pivot is 6.0: the director and writer sit at 8.0 and are sought, the
    # twice-seen actor averages 5.0 and is avoided, the once-seen actor is
    # dropped for want of a second appearance.
    assert [d["id"] for d in people["directors"]["seek"]] == [1]
    assert people["directors"]["avoid"] == []
    assert [s["id"] for s in people["screenwriters"]["seek"]] == [2]
    assert [a["id"] for a in people["actors"]["avoid"]] == [11]
    assert people["actors"]["seek"] == []


# -- build_payload: done flag and schema fields ------------------------------


def test_build_payload_done_flag_tracks_the_cursor() -> None:
    sample = Sample(
        items=[_rated_item(1, 9), _rated_item(2, 8)],
        collection_complete=True,
        rated_count=2,
    )
    query = _query(loved=2, disliked=0)
    accumulator = Accumulator()

    mid = build_payload(
        query, accumulator, sample, cursor=1, built_at=datetime.date(2026, 1, 1)
    )
    assert mid["done"] is False
    assert mid["cursor"] == 1

    done = build_payload(
        query, accumulator, sample, cursor=2, built_at=datetime.date(2026, 1, 1)
    )
    assert done["done"] is True
    assert done["cursor"] == 2


def test_build_payload_carries_the_documented_bookkeeping_fields() -> None:
    sample = Sample(
        items=[_rated_item(1, 9)], collection_complete=False, rated_count=42
    )
    query = _query(loved=1, disliked=0)
    accumulator = Accumulator(enriched={1: _enrichment(1, 9)})

    payload = build_payload(
        query, accumulator, sample, cursor=1, built_at=datetime.date(2026, 1, 1)
    )

    assert payload["schema_version"] == profile.SCHEMA_VERSION
    assert payload["built_at"] == "2026-01-01"
    assert payload["built_from_rating_count"] == 42
    assert payload["works_enriched"] == 1
