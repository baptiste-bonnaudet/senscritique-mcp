# 0003: Writes are opt-in, and unregistered until armed

Read-only was this server's headline promise: "no credentials anywhere,
nothing written back to SensCritique." The sibling library's
`AuthenticatedSensCritique` (its own ADR: `docs/adr/0001-authenticated-writes.md`
in `senscritique-python-library`) changed that at the library layer, and this
server now needs to expose it: rating a work, changing its status, setting a
finished date, and liking a person. We add credentials as an optional,
environment-configured input (`SENSCRITIQUE_EMAIL`/`SENSCRITIQUE_PASSWORD` or
`SENSCRITIQUE_TOKEN`) that unlocks a set of auth-gated reads
(`senscritique_account`, a richer roulette, `versus`, `my_list_items`) on its
own. Writes need a second, explicit switch on top:
`SENSCRITIQUE_ENABLE_WRITES=true`. When it is unset, the four write tools are
not registered on the MCP server at all, not merely refused at call time: an
agent enumerating the server's tools never sees them.

## Why

We considered and rejected four other shapes:

- **A separate write-only server binary.** It would duplicate the tool
  surface, the cache, the dispatcher, and every doc that currently says "this
  server" without needing to say which one. A five-tool difference does not
  justify two binaries, two MCP client entries, and two things to keep in
  sync.
- **Always registering the write tools and failing at call time.** An agent
  that lists tools once, or a client that caches the list from an earlier
  session, would see `senscritique_rate` offered on an install that never
  intended to write anything, and would only learn otherwise by calling it.
  Not registering the tool gives the same guarantee for free, enforced by the
  MCP protocol itself rather than by every tool body remembering to check.
- **A per-call confirmation argument**, such as `confirm: true`. It protects
  against nothing an unarmed server does not already prevent: an agent driving
  itself types `confirm=True` as easily as it names a rating, so the
  confirmation is theatre rather than a real check, and it has to be repeated
  on every call instead of settled once at configuration.
- **Storing a session on disk.** A token or password written to a file
  outlives the process and the conversation that justified it. The server
  already re-logs in from environment credentials on demand, the same
  behaviour the library's `AuthenticatedSensCritique` gives every caller, so
  persisting a session buys convenience at the cost of a second place a
  credential can leak from.

## Consequences

The tool list this server advertises now depends on its environment, which is
unusual for MCP: most servers offer a fixed surface. A client that lists tools
once and caches the result will not see the write tools appear if credentials
and `SENSCRITIQUE_ENABLE_WRITES` are added after that client already
connected; it has to reconnect.

An armed server trusts the agent driving it completely. MCP's own per-tool
approval prompt is the only interactive check between an agent deciding to
rate something and the rating landing on a real account; there is no second
confirmation inside this server, by the decision above.

Cache invalidation after a write is coarse: `CACHE.invalidate_user` drops
every cached read derived from the authenticated account rather than patching
the one entry the write actually changed. See ROADMAP.md.
