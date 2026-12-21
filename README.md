# senscritique-mcp

An MCP server that puts [SensCritique](https://www.senscritique.com) in front of
an AI agent. It wraps the [`senscritique`](https://github.com/baptiste-bonnaudet/senscritique-python-library)
Python library and exposes a curated, agent-shaped surface: eleven tools, eight
prompts, and one escape hatch for everything else. Credentials add a twelfth
tool; arming writes adds four more on top of that, for sixteen tools plus the
escape hatch when everything is configured.

Read-only by default: no credentials needed for any of it. Credentials unlock
personalized reads; writes stay off until the server is armed to make them.

```
you   > what did bbo8-dev love that I haven't got to yet?
agent > senscritique_taste_comparison(other_username="bbo8-dev", universe="movie")
        You agree on 71% of what you have both rated. Where you part company:
        they gave Melancholia a 9, you gave it a 4.
        From their side, worth your evening: Une separation, which they rated 9
        and you have never touched.
```

The vocabulary it speaks is recorded in [CONTEXT.md](CONTEXT.md), and the
decisions worth an explanation live in [docs/adr/](docs/adr/).

## Install

Requires Python 3.13 or later, git (uv fetches the library from GitHub) and [uv](https://docs.astral.sh/uv/getting-started/installation/).

From a checkout:

```bash
uv sync
```

The library is pinned to a git revision of
[senscritique-python-library](https://github.com/baptiste-bonnaudet/senscritique-python-library)
in `pyproject.toml`, so a checkout installs it with no sibling clone. Neither
package is on PyPI yet, so `uvx senscritique-mcp` does not work. The name
`senscritique` on PyPI belongs to an unrelated project, so publishing the
library needs a new name first. To work against a local library checkout, run
`uv sync` after pointing the `senscritique` source in `pyproject.toml` at its
path.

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

| Tool | What it does |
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
| `senscritique_roulette` | The site's own random draw, by mood and quality bucket. With credentials it also draws from your wishlist and what the site recommends you, and `hide_finished` drops what you already finished. |
| `senscritique_call` | The escape hatch: lists, polls, people, franchises, release calendars. With credentials it also reaches `versus` (a head-to-head against another user) and `my_list_items` (the cheap unhydrated view of a list you authored). Call it with no arguments to get the catalogue of operations. |
| `senscritique_account` | Which account the server is authenticated as, and whether writes are armed. Appears once credentials are configured. |
| `senscritique_rate` | Sets a work's rating, 1 to 10, or clears it. Rating a work also marks it finished; clearing the rating does not unmark it. Appears only once writes are armed. |
| `senscritique_set_status` | Adds or removes finished, wishlist, in-progress or recommended on a work. Appears only once writes are armed. |
| `senscritique_set_finished_date` | Sets the date a finished work was completed. SensCritique reads the date in Europe/Paris time. Appears only once writes are armed. |
| `senscritique_like_person` | Likes or unlikes a person: a director, actor, studio or label. Appears only once writes are armed. |

Universes are `movie`, `tv-show`, `book`, `game`, `comic`, `album` and `track`. Collection statuses are
`finished`, `wishlist`, `in-progress`, `recommended`, `rated`, `to-buy` and
`recent`, mapped onto the API's own names internally. `senscritique_set_status`
only sets the four writable ones; `rated` has its own tool, `senscritique_rate`,
and `to-buy` and `recent` are read-only filters with no write to make.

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

Each call enriches a batch of about twenty works, near fifty seconds, and
returns the whole profile as it stands plus a cursor, so you loop until `done`
and a client that gives up mid-build costs you one batch. The server hands the
profile back and stores nothing (see
[ADR 0002](docs/adr/0002-the-agent-owns-the-taste-profile.md)): the
`build-taste-profile` prompt saves it to
`~/.senscritique/taste/<username>.<universe>.json`, a plain JSON file you can
read, edit and keep in version control. The file records the rating count it
was built from, so a later session spends one request comparing and rebuilds
only when you have actually been rating things.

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
| `SENSCRITIQUE_EMAIL` | none | Together with `SENSCRITIQUE_PASSWORD`, logs the server in as this account. Needed for the auth-gated reads and, once armed, the writes. |
| `SENSCRITIQUE_PASSWORD` | none | The password for `SENSCRITIQUE_EMAIL`. Kept in memory only: never logged, never written to disk. |
| `SENSCRITIQUE_TOKEN` | none | A pre-obtained session token, for installs that would rather not put a password in a client config file. Ignored when `SENSCRITIQUE_EMAIL` and `SENSCRITIQUE_PASSWORD` are also set, since only a password lets the server log in again once a session expires. |
| `SENSCRITIQUE_ENABLE_WRITES` | `false` | Registers the write tools on top of the auth-gated reads. Needs credentials too: set without them, the server logs a warning and registers nothing. |

## Writes

Credentials alone add `senscritique_account`, which reports which account the
server is authenticated as. Credentials plus `SENSCRITIQUE_ENABLE_WRITES=true`
additionally arm four write tools: `senscritique_rate`, `senscritique_set_status`,
`senscritique_set_finished_date` and `senscritique_like_person`. Unarmed, none
of those four exist on the server at all, an agent cannot call what it cannot
see (see [ADR 0003](docs/adr/0003-writes-are-opt-in.md)).

They act on the account the server is authenticated as, never on the Default
User: the Default User only supplies a username to read with, and cannot
receive a write. `senscritique_account` says which account that is.

What a write can change: a work's rating, its finished, wishlist, in-progress
or recommended status, the date it was finished, and whether a person is
liked. Nothing else, no reviews, no shouts, no lists, no follows. See
[ROADMAP.md](ROADMAP.md) for the full list of what stays out and why.

Two quirks:

- Rating a work also marks it finished. Clearing the rating does not unmark
  it; that needs `senscritique_set_status(work, "finished", value=False)`.
- `senscritique_set_finished_date` reads its date in Europe/Paris time, not
  UTC, so the date can read back one calendar day earlier when you check it in
  UTC.

Every successful collection write drops the cached reads for that account: a
collection page, a summary or a taste profile fetched a moment earlier is now
stale, and the next read for that account costs a real request again. Liking a
person drops nothing, since nothing this server caches is built from likes.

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
