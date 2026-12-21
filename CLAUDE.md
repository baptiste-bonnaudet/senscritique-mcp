# CLAUDE.md

Project context for coding agents working in this repository.

An MCP server that exposes the
[`senscritique`](https://github.com/baptiste-bonnaudet/senscritique-python-library) library to AI agents over
stdio: read-only by default, with optional credentialed reads and opt-in
writes. Eleven `senscritique_`-prefixed tools, eight prompts, one dispatcher
escape hatch, with no configuration at all. Credentials add a twelfth tool;
arming writes adds four more, for sixteen tools plus the escape hatch
(seventeen total) when everything is configured.

## Context documents (read before significant work)

- `CONTEXT.md`: the glossary. Its vocabulary is binding in code, docstrings and
  every string an agent reads. Never "product", never "seen" or "watched" (a
  book is finished, not seen).
- `docs/adr/`: decisions that are hard to reverse and surprising without the
  reasoning. Currently three: caching, the taste profile, and why writes are
  opt-in.
- `ROADMAP.md`: what this server knowingly does not do, and why.

## Non-negotiable rules

- stdout is the MCP wire. Logs go to stderr, nothing ever calls `print()`, and
  `redirect_stdout_handlers_to_stderr()` runs at startup because the library
  configures its own logger on stdout.
- Never call a library `*_all` method: an agent asking for one page must not
  trigger an unbounded crawl. Page with `crawl.take`, aggregate with
  `crawl.fetch_collection`.
- Every tool body sits under `@guard` (see `errors.py`), returns trimmed JSON
  built by `serialize.py`, and carries the senscritique.com URL of anything an
  agent might link to. No Pydantic dumps.
- The library rate limits to one request per 2.5 s. Expensive tools say so in
  their description and cache their result in memory only (ADR 0001). The
  server never writes to disk, not even the Taste Profile it computes: the
  agent owns that file (ADR 0002).
- A tool that can run past a client's timeout is built resumable, returning a
  cursor and the whole aggregate so far, rather than asking the caller to merge
  partial answers.
- Bad arguments raise `ToolFailure` listing the valid values, never a silent
  fallback.
- Writes stay off unless `SENSCRITIQUE_ENABLE_WRITES` is truthy and
  credentials (`SENSCRITIQUE_EMAIL`/`SENSCRITIQUE_PASSWORD` or
  `SENSCRITIQUE_TOKEN`) are configured; the write tools are not registered at
  all otherwise, an agent cannot call what it cannot see (see
  [ADR 0003](docs/adr/0003-writes-are-opt-in.md)).
- No credential or token is ever logged, and none is ever written to disk.
- `tools/account.py` is the only module that changes anything on
  SensCritique; every other tool module stays read-only.
- A successful write invalidates the cache for the account it touched.

## Stack

- Python 3.13 and 3.14 (CI runs both; the image and `.python-version` use
  3.14), managed with [uv](https://docs.astral.sh/uv/).
- `src/` layout: package code lives in `src/senscritique_mcp`, unit tests in
  `tests/unit`.
- Linting and formatting with [ruff](https://docs.astral.sh/ruff/), strict
  type checking with `mypy`.

## Make targets

```bash
make install     # uv sync
make lint        # ruff check
make format      # ruff format
make typecheck   # mypy
make test        # pytest (unit)
make check       # lint + typecheck + test
make run         # run the app
make docker      # build the Docker image
make release version=0.2.0   # bump version, tag, push
```


Run `make check` before committing.

## Dependencies

The `senscritique` library is a git source pinned to a revision in
`pyproject.toml` (`[tool.uv.sources]`). To take library changes, bump `rev`,
then `uv lock`.

## Releasing

`make release version=X.Y.Z` bumps `pyproject.toml`, refreshes `uv.lock`,
commits, tags, and pushes. The tag push runs
`.github/workflows/release.yml`, which builds the package and attaches it to a
GitHub release. It does not publish to PyPI: the library's PyPI name belongs to
an unrelated project, so a wheel published now would resolve `senscritique` to
it (see ROADMAP.md, Publishing).
