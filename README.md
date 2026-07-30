# senscritique-mcp

An MCP server that puts [SensCritique](https://www.senscritique.com) in front of
an AI agent. It wraps the [`senscritique`](../senscritique-python-library)
Python library and exposes a curated, agent-shaped surface: eleven tools, eight
prompts, and one escape hatch for everything else.

Read-only. No credentials anywhere, nothing written back to SensCritique.

```
you   > what did bbo8-dev love that I haven't got to yet?
agent > senscritique_taste_comparison(other_username="bbo8-dev", universe="movie")
        You agree on 71% of what you have both rated. Where you part company:
        they gave Melancholia a 9, you gave it a 4.
        From their side, worth your evening: Une separation, which they rated 9
        and you have never touched.
```

The vocabulary it speaks is recorded in [CONTEXT.md](CONTEXT.md), and the one
decision worth an explanation lives in
[docs/adr/](docs/adr/0001-in-memory-cache-only.md).

## Install

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/getting-started/installation/).

From a checkout:

```bash
uv sync
```

The library comes from `../senscritique-python-library` as an editable path
dependency, so library changes are picked up without a release. Neither package
is on PyPI yet, so `uvx senscritique-mcp` does not work; publishing the library
is the blocker.

### Claude Desktop

Add the server to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "senscritique": {
      "command": "uv",
      "args": [
        "--directory", "/absolute/path/to/senscritique-mcp",
        "run", "senscritique-mcp"
      ],
      "env": { "SENSCRITIQUE_USERNAME": "your_senscritique_username" }
    }
  }
}
```

### Claude Code

```bash
claude mcp add senscritique \
  --env SENSCRITIQUE_USERNAME=your_senscritique_username \
  -- uv --directory /absolute/path/to/senscritique-mcp run senscritique-mcp
```

The server speaks MCP over stdio, so a client launches it. Running it yourself
in a terminal does nothing visible.

## Tools

Every tool is prefixed `senscritique_`. Listings return trimmed JSON carrying
the work id, title, year, universe, the site's average rating and a
senscritique.com link, never a full API dump.

| Tool | What it answers |
| --- | --- |
| `senscritique_search` | Find works by title, optionally in one universe. |
| `senscritique_work` | One work's page: rating, synopsis, genres, creators. `detail="full"` adds cast, rating histogram, streaming, seasons. |
| `senscritique_work_opinions` | What users wrote about a work: reviews or shouts, paged. |
| `senscritique_user_profile` | A user's profile and per-universe counts. The cheapest way to size a collection before reading it. |
| `senscritique_collection` | One bounded page of a user's collection, with the server-side filters (genre, year finished, keywords, sort). |
| `senscritique_collection_summary` | A whole collection characterised in one call: rating distribution, harshness against the site average, decades, favourites, most divergent works. |
| `senscritique_taste_comparison` | Two users in one universe: shared works, rating disagreements, one-sided loves. |
| `senscritique_taste_profile` | The genres and people a user is drawn to and put off by, built in resumable batches from the works they rated highest and lowest. |
| `senscritique_discoveries` | What the people in a profile have worked on that the user has neither rated nor wishlisted. |
| `senscritique_browse` | The catalogue without a query: top chart, top 10s, a genre, releases, what is streaming, plus the genre and provider id listings. |
| `senscritique_roulette` | The site's own random draw, by mood and quality bucket. |
| `senscritique_call` | The escape hatch: lists, polls, people, franchises, release calendars. Call it with no arguments to get the catalogue of operations. |

Universes are `movie`, `tv-show` and `book`. Collection statuses are
`finished`, `wishlist`, `in-progress`, `recommended`, `rated`, `to-buy` and
`recent`, mapped onto the API's own names internally.

## Prompts

| Prompt | What it does |
| --- | --- |
| `watch-tonight` | Something to watch or read now, crossing a wishlist with what is actually streaming. |
| `taste-portrait` | What one person's taste actually is, in prose. |
| `compare-tastes` | Where two people agree, where they part company, what each should try. |
| `shared-watchlist` | What two people would both genuinely enjoy tonight. |
| `year-in-review` | The shape of a year: how much, when, what stood out. |
| `release-radar` | What is out now that is worth this person's attention. |
| `build-taste-profile` | Builds the profile in batches and saves it to a file. |
| `discover-from-profile` | Reads that file and finds what the people in it worked on that you have not got to. |

## The taste profile

Most of this server answers questions about works. The taste profile answers a
question about you: which genres and which people your ratings actually favour,
and which they quietly avoid.

It is built from both ends of your scale, roughly your fifty highest-rated works
and fifteen lowest, one detail read each. Genres and people come out of the same
requests, and every verdict is measured against your own average rather than a
fixed score, so a harsh rater whose 7 means love is not read as lukewarm.

```
people.directors.seek:
  Peter Jackson      3 works  avg 10.0
  Joachim Trier      2 works  avg 10.0
people.directors.avoid:
  Adam McKay         1 work   avg 1.0
genres.seek:
  Fantasy            5 works  avg 9.8
```

Seek and avoid are separate lists rather than one ranking, because dislikes
reach 1 while loves stop at 10: sorted together, the people you want to follow
end up underneath the people you do not.

Three things follow from how it is built:

- **It is resumable.** Each call enriches a batch of about twenty works, near
  fifty seconds, and returns the whole profile as it stands plus a cursor. Loop
  until `done`. A client that gives up mid-build costs you one batch.
- **You own the file.** The server hands the profile back and stores nothing
  (see [ADR 0002](docs/adr/0002-the-agent-owns-the-taste-profile.md)). The
  `build-taste-profile` prompt saves it to
  `~/.senscritique/taste/<username>.<universe>.json`, which is a plain JSON file
  you can read, edit and keep in version control.
- **It knows when it is stale.** The file records the rating count it was built
  from, so a later session spends one request comparing and rebuilds only when
  you have actually been rating things.

Then `senscritique_discoveries` walks from the people in the profile to
everything they worked on that you have neither rated nor wishlisted, which is
the point of the whole exercise.

## Configuration

Every setting has a working default; the server starts with no environment at
all. See [.env.example](.env.example).

| Variable | Default | What it does |
| --- | --- | --- |
| `SENSCRITIQUE_USERNAME` | none | The Default User, so "my collection" needs no argument. `SENSCRITIQUE_USER` is accepted as a fallback, which is what the sibling CLI reads. |
| `SENSCRITIQUE_CACHE_TTL` | `900` | How long a fetched page or computed aggregate stays fresh, in seconds. `0` disables caching. |
| `SENSCRITIQUE_MAX_COLLECTION_ITEMS` | `1500` | The ceiling on how much of a collection one crawl reads. |
| `SENSCRITIQUE_RATE_LIMIT` | library default (2.5) | Seconds between requests. Lower it only if you know what you are doing. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. |

## Speed and politeness

The library allows one request every 2.5 seconds, on purpose. That shapes the
whole server:

- Collections are read in bounded pages, never through the library's `_all`
  helpers, so an agent asking for 25 works cannot trigger an unbounded crawl.
- Whole-collection questions are answered by `senscritique_collection_summary`,
  which aggregates server-side and returns numbers rather than a thousand rows.
- Everything fetched is cached in memory for the TTL, keyed by user, universe
  and filters, so a follow-up question in the same conversation is free. Nothing
  is ever written to disk (see
  [ADR 0001](docs/adr/0001-in-memory-cache-only.md)).

A cold summary of a large collection takes about a minute. The same question
asked again a moment later costs no requests at all.

## Logging

Structured JSON on stderr, always. Under the stdio transport stdout carries the
MCP wire protocol, so one stray line there corrupts the session; the server
rebinds the library's own stdout logger at startup for exactly that reason.

## Development

```bash
make install     # uv sync
make check       # ruff + mypy strict + unit tests
make test        # unit tests only
make run         # run the server on stdio
```

Unit tests are offline and use fixtures. Anything that talks to the live API
belongs in `tests/integration`, marked `integration`, and stays out of CI.

## Licence

MIT.
