# CLAUDE.md

Project context for coding agents working in this repository.

An MCP server that exposes the read-only
[`senscritique`](../senscritique-python-library) library to AI agents over
stdio. Eleven `senscritique_`-prefixed tools, eight prompts, one dispatcher
escape hatch.

## Context documents (read before significant work)

- `CONTEXT.md`: the glossary. Its vocabulary is binding in code, docstrings and
  every string an agent reads. Never "product", never "seen" or "watched" (a
  book is finished, not seen).
- `docs/adr/`: decisions that are hard to reverse and surprising without the
  reasoning. Currently one, on caching.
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

## Stack

- Python 3.13, managed with [uv](https://docs.astral.sh/uv/).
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
```

```bash
make docker      # build the Docker image
```
```bash
make release version=0.2.0   # bump version, tag, push
```

Run `make check` before committing.

## Releasing

`make release version=X.Y.Z` bumps `pyproject.toml`, refreshes `uv.lock`,
commits, tags, and pushes. The tag push runs
`.github/workflows/release.yml`, which builds the package and publishes it to
PyPI via trusted publishing.
