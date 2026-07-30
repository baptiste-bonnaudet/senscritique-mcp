# Roadmap

What this server knowingly does not do yet, and why. Design decisions that are
settled live in [CONTEXT.md](CONTEXT.md) and [docs/adr/](docs/adr/).

## Publishing

Neither `senscritique` nor this server is on PyPI. Until the library is
published, `uvx senscritique-mcp` cannot work and an install means a checkout
plus `uv sync`.

## Docker

`make docker` runs `uv sync --locked`, and the lockfile resolves `senscritique`
to `../senscritique-python-library`, outside the build context, so the image
cannot build until the library is on PyPI. Same constraint as the sibling CLI,
and the Dockerfile is left honest rather than diverged from the lockfile. A
stdio MCP server in a container is of limited use anyway: the client has to
launch the process and own its stdin and stdout.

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

Several operations return empty or meaningless data without a session: the
discovery roulette's wish and recommendation slots, and the poll completion
filters. The server exposes what exists and says so in the tool descriptions. If
the library ever handles credentials, these become real.

## Writes

There are none, by design. Rating a work, adding to a wishlist, and posting a
review all need a session, and the library is read-only. A write surface would
be a different server with a different threat model.
