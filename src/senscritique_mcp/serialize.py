"""Trimmed JSON shapes returned to agents.

Every tool answers with plain JSON built here, never a full Pydantic dump: an
agent pays for each field in context, and most of the library's models carry
image URLs and internal ids it cannot use. Two rules hold everywhere:

* empty values are dropped rather than serialized as ``null``;
* anything an agent might want to link to carries an absolute
  ``senscritique.com`` URL.
"""

from __future__ import annotations

import datetime
from typing import Any, Final

from senscritique import (
    AutocompleteHit,
    ContactDetails,
    ContactSearchHit,
    ContactSummary,
    Discovery,
    DiscoveryPick,
    Genre,
    ListItem,
    ListItemMinimal,
    ListSearchHit,
    ListSummary,
    PollSearchHit,
    PollSummary,
    Review,
    ShoutSummary,
    StreamingProvider,
    TopChartEntry,
    UserCollectionItem,
    UserProfile,
    UserSearchHit,
    Versus,
    WorkDetails,
    WorkSummary,
)

from .vocabulary import status_label, universe_label

WEB_BASE_URL: Final = "https://www.senscritique.com"

# Long free text is truncated: an agent asked for opinions, not a novel.
SYNOPSIS_LIMIT: Final = 700
BODY_LIMIT: Final = 1200


def absolute_url(path: str | None) -> str | None:
    """Turn the API's site-relative paths into links an agent can hand over."""
    if not path:
        return None
    if path.startswith(("http://", "https://")):
        return path
    return f"{WEB_BASE_URL}/{path.lstrip('/')}"


def compact(payload: dict[str, Any]) -> dict[str, Any]:
    """Drop keys whose value carries nothing (None, empty string or sequence)."""
    return {
        key: value
        for key, value in payload.items()
        if value is not None and value != "" and value != [] and value != {}
    }


def _date(value: datetime.date | datetime.datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _truncate(text: str | None, limit: int) -> str | None:
    if text is None:
        return None
    text = text.strip()
    if len(text) <= limit:
        return text or None
    return f"{text[:limit].rstrip()}..."


def _counts(counts: dict[str, int]) -> dict[str, int]:
    """Per-universe counts, relabelled into the agent's vocabulary."""
    return {universe_label(key) or key: value for key, value in counts.items()}


def work_summary(work: WorkSummary) -> dict[str, Any]:
    """A work as it appears in any listing."""
    original = work.original_title if work.original_title != work.title else None
    return compact(
        {
            "id": work.id,
            "title": work.title,
            "original_title": original,
            "year": work.year,
            "universe": universe_label(work.universe),
            "site_rating": work.rating,
            "url": absolute_url(work.url),
        }
    )


def _person_ref(person: ContactSummary) -> dict[str, Any]:
    """A credited person with the id ``senscritique_call person_works`` needs."""
    return compact(
        {"id": person.id, "name": person.name, "url": absolute_url(person.url)}
    )


def work_details(work: WorkDetails, *, full: bool = False) -> dict[str, Any]:
    """A work's detail page: essentials by default, heavy blocks on request."""
    original = work.original_title if work.original_title != work.title else None
    payload: dict[str, Any] = {
        "id": work.id,
        "title": work.title,
        "original_title": original,
        "year": work.year,
        "universe": universe_label(work.universe),
        "site_rating": work.rating,
        "rating_count": work.rating_count,
        "release_date": _date(work.release_date),
        "duration_minutes": (
            round(work.duration_seconds / 60) if work.duration_seconds else None
        ),
        "genres": list(work.genres),
        "creators": list(work.creators),
        "directed_by": [_person_ref(c) for c in work.directed_by],
        "synopsis": _truncate(work.synopsis, SYNOPSIS_LIMIT),
        "number_of_seasons": work.number_of_seasons,
        "franchises": [
            compact({"id": f.id, "label": f.label, "url": absolute_url(f.url)})
            for f in work.franchises
        ],
        "url": absolute_url(work.url),
    }

    if not full:
        return compact(payload)

    stats = work.stats
    payload |= {
        "alternative_titles": list(work.alternative_titles),
        "screenwriters": list(work.screenwriters),
        "producers": list(work.producers),
        "written_by": [_person_ref(c) for c in work.written_by],
        "produced_by": [_person_ref(c) for c in work.produced_by],
        "cast": [
            compact({"name": m.name, "role": m.role, "person_id": m.person_id})
            for m in work.cast
        ],
        "rating_histogram": (
            {"counts_by_score": dict(enumerate(work.rating_histogram.counts, start=1))}
            if work.rating_histogram
            else None
        ),
        "stats": (
            compact(
                {
                    "rating_count": stats.rating_count,
                    "review_count": stats.review_count,
                    "wish_count": stats.wish_count,
                    "recommend_count": stats.recommend_count,
                    "current_count": stats.current_count,
                }
            )
            if stats
            else None
        ),
        "streaming_on": [
            compact({"name": p.name, "url": absolute_url(p.web_url)})
            for p in work.providers
        ],
        "vod_offers": [
            compact(
                {
                    "platform": o.platform,
                    "mode": o.mode,
                    "price": o.price,
                    "quality": o.quality,
                    "url": absolute_url(o.url),
                }
            )
            for o in work.vod_offers
        ],
        "seasons": [
            compact(
                {
                    "id": s.id,
                    "title": s.title,
                    "site_rating": s.rating,
                    "url": absolute_url(s.url),
                }
            )
            for s in work.seasons
        ],
        "similar": [work_summary(s) for s in work.similar],
    }
    return compact(payload)


def collection_item(item: UserCollectionItem) -> dict[str, Any]:
    """One entry of a user's collection, flattened for reading."""
    payload = work_summary(item.work)
    payload |= compact(
        {
            "status": status_label(item.action),
            "user_rating": item.user_rating,
            "date_done": _date(item.date_done),
            "review_url": absolute_url(item.review_url),
        }
    )
    return payload


def review(item: Review, *, with_body: bool = False) -> dict[str, Any]:
    """A long-form review; its body only when explicitly asked for."""
    return compact(
        {
            "id": item.id,
            "title": item.title,
            "rating": item.rating,
            "author": item.author_username,
            "date": _date(item.date_created),
            "body": _truncate(item.body_raw, BODY_LIMIT) if with_body else None,
            "url": absolute_url(item.url),
        }
    )


def shout(item: ShoutSummary) -> dict[str, Any]:
    """A short comment on a work."""
    return compact(
        {
            "id": item.id,
            "body": _truncate(item.body, BODY_LIMIT),
            "rating": item.rating,
            "like_count": item.like_count,
            "author": item.author_username,
            "date": _date(item.date_created),
            "url": absolute_url(item.url),
        }
    )


def user_profile(profile: UserProfile) -> dict[str, Any]:
    """A user's public profile and per-universe counts."""
    stats = profile.stats
    return compact(
        {
            "username": profile.username,
            "display_name": profile.display_name,
            "description": _truncate(profile.description, SYNOPSIS_LIMIT),
            "member_since": _date(profile.date_created),
            "stats": (
                compact(
                    {
                        "collection_count": stats.collection_count,
                        "rating_count": stats.rating_count,
                        "review_count": stats.review_count,
                        "list_count": stats.list_count,
                        "follower_count": stats.follower_count,
                        "diary_count": stats.diary_count,
                    }
                )
                if stats
                else None
            ),
            "rated_per_universe": _counts(profile.rating_counts),
            "wishlisted_per_universe": _counts(profile.wish_counts),
            "url": absolute_url(profile.url),
        }
    )


def user_search_hit(hit: UserSearchHit) -> dict[str, Any]:
    return compact(
        {
            "username": hit.username,
            "display_name": hit.display_name,
            "rating_count": hit.rating_count,
            "followers_count": hit.followers_count,
            "url": absolute_url(hit.url),
        }
    )


def list_summary(item: ListSummary) -> dict[str, Any]:
    return compact(
        {
            "id": item.id,
            "label": item.label,
            "description": _truncate(item.description, SYNOPSIS_LIMIT),
            "author": item.author_username,
            "work_count": item.product_count,
            "is_official": item.is_official or None,
            "is_ordered": item.is_ordered or None,
            "last_update": _date(item.date_last_update),
            "url": absolute_url(item.url),
        }
    )


def list_item(item: ListItem) -> dict[str, Any]:
    payload = work_summary(item.work)
    payload |= compact({"position": item.position, "annotation": item.annotation})
    return payload


def list_search_hit(hit: ListSearchHit) -> dict[str, Any]:
    return compact(
        {
            "id": hit.id,
            "title": hit.title,
            "author": hit.author_username,
            "work_count": hit.product_count,
            "like_count": hit.like_count,
            "url": absolute_url(hit.url),
        }
    )


def poll_summary(item: PollSummary) -> dict[str, Any]:
    return compact(
        {
            "id": item.id,
            "label": item.label,
            "description": _truncate(item.description, SYNOPSIS_LIMIT),
            "answers_count": item.answers_count,
            "participation_count": item.participation_count,
            "url": absolute_url(item.url),
        }
    )


def poll_search_hit(hit: PollSearchHit) -> dict[str, Any]:
    return compact(
        {
            "id": hit.id,
            "title": hit.title,
            "universe": hit.universe,
            "description": _truncate(hit.description, SYNOPSIS_LIMIT),
            "url": absolute_url(hit.url),
        }
    )


def contact_details(person: ContactDetails) -> dict[str, Any]:
    """A person, company or studio credited on works."""
    return compact(
        {
            "id": person.id,
            "name": person.name,
            "professions": list(person.professions),
            "nationalities": list(person.nationalities),
            "born": _date(person.date_of_birth),
            "died": _date(person.date_of_death),
            "short_bio": _truncate(person.short_bio, SYNOPSIS_LIMIT),
            "work_count": person.product_count,
            "works_per_universe": _counts(person.product_counts),
            "best_works": [work_summary(w) for w in person.best_products],
            "url": absolute_url(person.url),
        }
    )


def contact_search_hit(hit: ContactSearchHit) -> dict[str, Any]:
    return compact(
        {
            "id": hit.id,
            "name": hit.name,
            "professions": list(hit.professions),
            "url": absolute_url(hit.url),
        }
    )


def autocomplete_hit(hit: AutocompleteHit) -> dict[str, Any]:
    if hit.work is not None:
        return {"kind": "work"} | work_summary(hit.work)
    if hit.contact is not None:
        return {
            "kind": "person",
            "id": hit.contact.id,
            "name": hit.contact.name,
            "url": absolute_url(hit.contact.url),
        }
    return {"kind": "unknown"}


def genre(item: Genre) -> dict[str, Any]:
    return compact({"id": item.id, "label": item.label})


def streaming_provider(item: StreamingProvider) -> dict[str, Any]:
    return {"id": item.id, "name": item.name}


def topchart_entry(entry: TopChartEntry) -> dict[str, Any]:
    return {"position": entry.position} | work_summary(entry.work)


def _discovery_pick(pick: DiscoveryPick | None) -> dict[str, Any] | None:
    if pick is None:
        return None
    payload = work_summary(pick.work)
    if pick.similar is not None:
        payload["similar_to"] = work_summary(pick.similar)
    return payload


def discovery(result: Discovery) -> dict[str, Any]:
    """The roulette's slots: two public, two that need credentials.

    ``from_wishlist`` and ``recommended`` stay absent without a session, and
    ``from_wishlist`` additionally needs a non-empty wishlist. What exactly
    SensCritique puts in ``recommended`` was never verified, so it keeps the
    API's own word rather than a friendlier one this server would be guessing
    at.
    """
    return compact(
        {
            "fresh": _discovery_pick(result.fresh),
            "popular": _discovery_pick(result.popular),
            "from_wishlist": _discovery_pick(result.wished),
            "recommended": _discovery_pick(result.recommended),
        }
    )


def versus(result: Versus) -> dict[str, Any]:
    """A head-to-head taste comparison against the server's authenticated account.

    The six slots are deliberately not run through :func:`compact`. Every one
    of them is always present in the answer, and an empty one is a real result:
    "you agree on nothing" has to be distinguishable from "this server did not
    report that slot". Only the identity fields, which can genuinely be absent,
    are compacted.
    """
    # library field -> agent-facing slot name
    slots = {
        "perfect_match": result.perfect_match,
        "disagreements": result.difference,
        "they_like": result.they_like,
        "their_wishlist": result.wishes,
        "only_you": result.alone,
        "only_them": result.solo,
    }
    payload = compact(
        {
            "username": result.username,
            "name": result.name,
            "url": absolute_url(f"membre/{result.username}"),
        }
    )
    payload |= {
        name: [work_summary(work) for work in works] for name, works in slots.items()
    }
    payload["note"] = (
        "Only perfect_match has verified population semantics; the other five "
        "slots (disagreements, they_like, their_wishlist, only_you, only_them) "
        "are unverified."
    )
    return payload


def list_item_minimal(item: ListItemMinimal) -> dict[str, Any]:
    """One entry of the author-only, unhydrated list view."""
    return compact(
        {
            "id": item.id,
            "position": item.position,
            "title": item.title,
            "name": item.name,
        }
    )
