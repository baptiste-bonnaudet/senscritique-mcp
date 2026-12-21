# Roadmap

What this server knowingly does not do yet, and why. Design decisions that are
settled live in [CONTEXT.md](CONTEXT.md) and [docs/adr/](docs/adr/).

## Publishing

Neither `senscritique` nor this server is on PyPI. Until the library is
published, `uvx senscritique-mcp` cannot work and an install means a checkout
plus `uv sync`. The PyPI name `senscritique` belongs to an unrelated project
(SensCritique Takeout), so the library has to be renamed before anything
here is published; otherwise a published wheel would resolve its dependency to
that package and send credentials to it. The release workflow therefore builds
and creates a GitHub release but does not publish to PyPI.

## Docker

`make docker` builds the image, and the builder stage installs git to fetch the
library at its pinned revision. A stdio MCP server in a container is of limited
use anyway: the client has to launch the process and own its stdin and stdout.

## Genre census over a whole collection

`senscritique_taste_profile` reports genres, but only across its sample of
best and worst rated works, which is what a taste question wants. An exact
distribution over everything someone finished is a different question and stays
unanswered. The cheap path exists: `collection` filters by `genre_id`
server-side, so a census is one filtered crawl per genre rather than one detail
read per work. What makes it expensive today is that the API returns a `total`
on every collection page and the library discards it, so counting a genre means
walking all of its pages instead of reading one number. Carrying that `total`
through the library would turn a census into roughly one request per genre,
about two minutes for the 48 genres of the movie universe.

## Genre breakdown in a collection summary

`senscritique_collection_summary` reports decades, ratings, harshness and
favourites, but no genre distribution. The collection query returns only the
work summary fields, with no genre per work, so a breakdown would cost one
detail request per work: minutes for a mid-sized collection. The cheap path is
the `genre_id` filter, which counts one genre at a time server-side. A genre
distribution becomes possible if the library ever selects genres in its
collection query.

## Universes

The library maps movie, TV show and book. Games, comics, albums and tracks are
unmapped upstream, so they are unreachable here. They appear automatically when
the library grows.

## Alternate cuts crowding out discoveries

SensCritique catalogues an extended edition, a version longue and a set of
appendices as works in their own right, each with its own id. So a discovery
walk over a director someone adores returns those variants of the very films
they already rated, which is technically correct and practically noise.
Filtering them by title similarity is tempting and wrong: it would also drop
`Dune - Deuxieme partie` for someone who rated `Dune`, which is exactly the
kind of lead this is for. Left alone until there is a signal in the API that
marks a work as a version of another.

## Cold calls against a client timeout

A cold `senscritique_taste_comparison` walks two collections, up to
`SENSCRITIQUE_MAX_COLLECTION_ITEMS` each, which at one request per 2.5 seconds
can exceed a minute and run past the tool-call timeout some MCP clients impose.
The mitigations today are the crawl ceiling and the cache, both blunt: lower
`SENSCRITIQUE_MAX_COLLECTION_ITEMS` if a client gives up on you. Reporting
progress mid-call, which MCP supports, would be the real fix.

## Deep paging

`senscritique_collection` re-walks the prefix of a collection when asked for a
distant offset, because the library's iterators always start at the beginning.
The offset is capped, and the cached prefix absorbs the repeat cost within a
TTL, but a genuine cursor would need offset support in the library.

## Auth-gated operations

Credentials make some formerly meaningless operations real. The discovery roulette's wish and
recommendation slots populate once the server is authenticated (the wishlist
slot additionally needs a non-empty wishlist), and `senscritique_roulette`
gained a `hide_finished` argument that also needs a session.
`senscritique_call` gained two credentialed operations for the same reason:
`versus`, a head-to-head comparison against the server's own account, and
`my_list_items`, the cheap unhydrated dump of a list, which only works on
lists the authenticated account created itself.

What is still meaningless regardless of credentials: the poll completion
filters. Nothing in the write surface below touches polls.

## Writes

Implemented, behind two gates: credentials, then `SENSCRITIQUE_ENABLE_WRITES`
(see [ADR 0003](docs/adr/0003-writes-are-opt-in.md)). Armed, the server can set
or clear a rating, add or remove finished, wishlist, in-progress or
recommended on a work, set the date a work was finished, and like or unlike a
person. That is the whole surface.

Deliberately still out: reviews, shouts, lists, follows, poll answers,
`setDoneUntil`, and roughly thirty further mutations the API exposes that the
library does not wrap. None of those has a consumer that needs them yet; they
stay unimplemented until one does, the same reasoning as the library's own ADR
on the subject.

Two loose ends:

- The collection `keywords` filter is search-index backed and returns nothing
  on a freshly created account, so it is a bad way to check that a write
  landed. Scanning the collection works; filtering it by keyword right after
  may not.
- Cache invalidation after a write is per account and coarse: it drops every
  cached read derived from that account rather than patching the one entry
  the write actually changed. The next read for that account is a real
  request again, even for pages the write did not touch.
