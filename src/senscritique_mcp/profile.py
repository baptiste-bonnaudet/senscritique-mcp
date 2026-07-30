"""Building a Taste Profile out of the works a user rated highest and lowest.

Genres and people both come from ``work_details``, one request per sampled
work, so the two halves cost a single pass. The middle of someone's ratings
says little, so the sample is the two ends: what they loved, and what they did
not.

A whole profile is a few minutes of rate-limited fetching, which outlasts the
patience of some MCP clients. The build is therefore resumable: each batch
enriches a slice of the sample, keeps what it learned in memory, and returns
the aggregate over everything enriched so far. A caller loops until ``done``,
and a lost batch costs one batch.

Nothing is written to disk here. The profile is handed back and the agent owns
the file (see ``docs/adr/0002-the-agent-owns-the-taste-profile.md``).
"""

from __future__ import annotations

import datetime
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Final

from senscritique import (
    CollectionAction,
    ContactSummary,
    Universe,
    UserCollectionItem,
    WorkDetails,
)

from .cache import CACHE, cache_key
from .client import get_client
from .config import max_collection_items
from .crawl import CollectionQuery, fetch_collection
from .logger import build_logger
from .serialize import absolute_url, compact
from .vocabulary import universe_label

logger = build_logger(__name__)

SCHEMA_VERSION: Final = 1

DEFAULT_LOVED: Final = 50
DEFAULT_DISLIKED: Final = 15
MAX_SAMPLE_SIDE: Final = 100

DEFAULT_BATCH: Final = 20
MAX_BATCH: Final = 30

# A film credits a couple of directors and twenty actors. Beyond the top of the
# bill, a name says more about the production than about anybody's taste.
TOP_BILLED: Final = 8
MIN_ACTOR_APPEARANCES: Final = 2

# How far a person's average has to sit from the user's own average before the
# profile calls it. Measuring against their average rather than a fixed score
# is what keeps this honest for a harsh rater, whose 7 is somebody else's 9.
SEEK_MARGIN: Final = 0.5
AVOID_MARGIN: Final = 1.0

# How many entries each side of a list keeps. A profile is read back into an
# agent's context, so the long tail of one-work names is not worth the tokens.
MAX_ENTRIES_PER_SIDE: Final = 25


@dataclass(frozen=True, slots=True)
class ProfileQuery:
    """Whose profile, in which universe, and how wide the sample is."""

    username: str
    universe: Universe
    loved: int = DEFAULT_LOVED
    disliked: int = DEFAULT_DISLIKED

    def key(self) -> str:
        return cache_key(
            "taste_profile",
            self.username.lower(),
            self.universe.value,
            self.loved,
            self.disliked,
        )


@dataclass(frozen=True, slots=True)
class Credit:
    """One person as they appear on one sampled work."""

    id: int
    name: str
    url: str | None


@dataclass(frozen=True, slots=True)
class Enrichment:
    """What one sampled work contributes to a profile."""

    work_id: int
    title: str
    year: int | None
    url: str | None
    user_rating: int
    genres: tuple[str, ...]
    directors: tuple[Credit, ...]
    writers: tuple[Credit, ...]
    actors: tuple[Credit, ...]


@dataclass(slots=True)
class Accumulator:
    """Everything learned about one profile so far, across batches."""

    enriched: dict[int, Enrichment] = field(default_factory=dict)


def _credits(people: tuple[ContactSummary, ...]) -> tuple[Credit, ...]:
    return tuple(Credit(id=p.id, name=p.name, url=p.url) for p in people)


def _enrich(item: UserCollectionItem, details: WorkDetails) -> Enrichment:
    """Fold one work's details together with the rating its owner gave it."""
    actors = tuple(
        Credit(id=member.person_id, name=member.name, url=member.url)
        for member in details.cast[:TOP_BILLED]
        if member.person_id is not None
    )
    return Enrichment(
        work_id=details.id,
        title=details.title,
        year=details.year,
        url=details.url,
        # The sample is drawn from rated works, so this is never None.
        user_rating=item.user_rating or 0,
        genres=details.genres,
        directors=_credits(details.directed_by),
        writers=_credits(details.written_by),
        actors=actors,
    )


@dataclass(frozen=True, slots=True)
class Sample:
    """The works a profile will be built from, and where they came from.

    ``rated_count`` is what a later session compares against to decide the
    profile has gone stale.
    """

    items: list[UserCollectionItem]
    collection_complete: bool
    rated_count: int

    def __len__(self) -> int:
        return len(self.items)


async def select_sample(query: ProfileQuery) -> Sample:
    """The rated works at both ends of a user's scale, highest first.

    Only rated works are considered: a work with no rating says nothing about
    what its owner is drawn to.
    """
    slice_ = await fetch_collection(
        CollectionQuery(
            username=query.username,
            universe=query.universe,
            status=CollectionAction.RATING,
        ),
        max_collection_items(),
    )
    rated = [item for item in slice_.items if item.user_rating is not None]
    # Ties broken by work id so a resumed build sees the same sample it
    # started with.
    ordered = sorted(rated, key=lambda i: (-(i.user_rating or 0), i.work.id))
    loved = ordered[: query.loved]
    disliked = ordered[len(ordered) - query.disliked :] if query.disliked else []
    seen: set[int] = set()
    sample: list[UserCollectionItem] = []
    for item in [*loved, *reversed(disliked)]:
        if item.work.id not in seen:
            seen.add(item.work.id)
            sample.append(item)
    return Sample(
        items=sample,
        collection_complete=slice_.exhausted,
        rated_count=len(rated),
    )


def load_accumulator(query: ProfileQuery) -> Accumulator:
    """What a build already learned, or an empty accumulator.

    Callers that resume a build read it through here rather than reaching into
    the cache, so where a partial profile lives stays one module's business.
    """
    cached = CACHE.get(query.key())
    return cached if isinstance(cached, Accumulator) else Accumulator()


async def enrich_batch(
    query: ProfileQuery,
    sample: Sample,
    cursor: int,
    batch: int,
) -> tuple[Accumulator, int]:
    """Fetch details for one slice of the sample and remember them.

    Returns the accumulator covering every work enriched so far, and the new
    cursor. Work details are cached individually too, so a second profile over
    an overlapping sample re-reads almost nothing.
    """
    accumulator = load_accumulator(query)
    client = get_client()
    window = sample.items[cursor : cursor + batch]
    for item in window:
        if item.work.id in accumulator.enriched:
            continue
        details_key = cache_key("work_details", item.work.id)
        details = CACHE.get(details_key)
        if not isinstance(details, WorkDetails):
            details = await client.work_details(item.work.id)
            CACHE.set(details_key, details)
        accumulator.enriched[item.work.id] = _enrich(item, details)

    # Re-setting refreshes the TTL, so a build that keeps moving keeps its
    # accumulator alive even when the whole loop outlasts one TTL window.
    CACHE.set(query.key(), accumulator)
    logger.info(
        "profile batch enriched",
        extra={
            "username": query.username,
            "universe": query.universe.value,
            "enriched": len(accumulator.enriched),
            "sample": len(sample),
        },
    )
    return accumulator, cursor + len(window)


@dataclass(slots=True)
class _Tally:
    """Running totals for one genre or one person."""

    label: str
    works: list[Enrichment] = field(default_factory=list)
    url: str | None = None
    person_id: int | None = None

    @property
    def count(self) -> int:
        return len(self.works)

    @property
    def average(self) -> float:
        return sum(w.user_rating for w in self.works) / len(self.works)


def _verdict(average: float, pivot: float) -> str:
    """Whether this is something to seek out, avoid, or neither."""
    if average >= pivot + SEEK_MARGIN:
        return "seek"
    if average <= pivot - AVOID_MARGIN:
        return "avoid"
    return "mixed"


def _tally_entry(tally: _Tally, pivot: float) -> dict[str, Any]:
    return compact(
        {
            "id": tally.person_id,
            "name": tally.label,
            "works": tally.count,
            "average_rating": round(tally.average, 2),
            "verdict": _verdict(tally.average, pivot),
            "titles": [w.title for w in sorted(tally.works, key=_by_rating)][:5],
            "url": absolute_url(tally.url),
        }
    )


def _by_rating(work: Enrichment) -> tuple[int, int]:
    return (-work.user_rating, work.work_id)


def _split(
    tallies: dict[Any, _Tally], pivot: float, minimum: int
) -> dict[str, list[dict[str, Any]]]:
    """Seek and avoid as separate lists, strongest signal first in each.

    One list ordered by strength buries the seek side: a hated film reaches 1
    while a loved one stops at 10, so the largest distances from the pivot are
    almost always dislikes. Splitting keeps the half that answers "what should
    I look for" at the top of its own list. Entries that sit near the pivot
    say nothing either way and are dropped.
    """
    kept = [t for t in tallies.values() if t.count >= minimum]
    kept.sort(key=lambda t: (-abs(t.average - pivot), -t.count, t.label))
    sides: dict[str, list[dict[str, Any]]] = {"seek": [], "avoid": []}
    for tally in kept:
        entry = _tally_entry(tally, pivot)
        side = sides.get(str(entry["verdict"]))
        if side is not None and len(side) < MAX_ENTRIES_PER_SIDE:
            side.append(entry)
    return sides


def _people_tallies(enriched: list[Enrichment], credits: str) -> dict[int, _Tally]:
    tallies: dict[int, _Tally] = {}
    for work in enriched:
        for credit in getattr(work, credits):
            tally = tallies.get(credit.id)
            if tally is None:
                tally = _Tally(label=credit.name, url=credit.url, person_id=credit.id)
                tallies[credit.id] = tally
            tally.works.append(work)
    return tallies


def build_payload(
    query: ProfileQuery,
    accumulator: Accumulator,
    sample: Sample,
    cursor: int,
    *,
    built_at: datetime.date,
) -> dict[str, Any]:
    """The profile as the agent will store it.

    Every batch returns the aggregate over everything enriched so far, so a
    caller saves the latest answer rather than merging partial ones itself.
    """
    enriched = list(accumulator.enriched.values())
    ratings = [work.user_rating for work in enriched]
    pivot = sum(ratings) / len(ratings) if ratings else 0.0

    genres: dict[str, _Tally] = defaultdict(lambda: _Tally(label=""))
    for work in enriched:
        for label in work.genres:
            tally = genres.setdefault(label, _Tally(label=label))
            tally.label = label
            tally.works.append(work)

    return compact(
        {
            "schema_version": SCHEMA_VERSION,
            "username": query.username,
            "universe": universe_label(query.universe),
            "built_at": built_at.isoformat(),
            "built_from_rating_count": sample.rated_count,
            "collection_complete": sample.collection_complete,
            "sample": {
                "loved": query.loved,
                "disliked": query.disliked,
                "size": len(sample),
            },
            "works_enriched": len(enriched),
            "cursor": cursor,
            "done": cursor >= len(sample),
            "average_rating_in_sample": round(pivot, 2) if ratings else None,
            "reading": (
                "genres and people are split into seek and avoid, each "
                "strongest signal first, and judged against this user's own "
                f"average across the sample ({round(pivot, 2)}): seek means "
                f"they rate it at least {SEEK_MARGIN} above that, avoid at "
                f"least {AVOID_MARGIN} below. Anything in between says nothing "
                "either way and is left out."
            ),
            "genres": _split(genres, pivot, minimum=1),
            "people": {
                "directors": _split(
                    _people_tallies(enriched, "directors"), pivot, minimum=1
                ),
                "screenwriters": _split(
                    _people_tallies(enriched, "writers"), pivot, minimum=1
                ),
                "actors": _split(
                    _people_tallies(enriched, "actors"),
                    pivot,
                    minimum=MIN_ACTOR_APPEARANCES,
                ),
            },
            "decades": _decades(enriched),
        }
    )


def _decades(enriched: list[Enrichment]) -> dict[str, dict[str, Any]]:
    tallies: dict[int, _Tally] = {}
    for work in enriched:
        if work.year is None:
            continue
        decade = (work.year // 10) * 10
        tally = tallies.setdefault(decade, _Tally(label=f"{decade}s"))
        tally.works.append(work)
    return {
        tally.label: {"works": tally.count, "average_rating": round(tally.average, 2)}
        for _, tally in sorted(tallies.items())
    }
