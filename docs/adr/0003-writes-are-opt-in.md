# Writes are opt-in, and unregistered until armed

Read-only was this server's headline promise: no credentials, nothing written
back to SensCritique. The library's `AuthenticatedSensCritique` changed that,
and this server now exposes rating a work, changing its status, setting a
finished date and liking a person. Credentials are an optional input
(`SENSCRITIQUE_EMAIL` and `SENSCRITIQUE_PASSWORD`, or `SENSCRITIQUE_TOKEN`)
that unlocks the auth-gated reads on their own. Writes need a second, explicit
switch, `SENSCRITIQUE_ENABLE_WRITES=true`. While it is unset the four write
tools are not registered on the MCP server at all, so an agent listing the
server's tools never sees them.

## Considered options

A separate write-only binary would duplicate the tool surface, the cache and
the dispatcher for a four-tool difference. Registering the tools always and
failing at call time would offer `senscritique_rate` on installs that never
meant to write, to any client that cached its tool list; not registering them
gives the same guarantee through the protocol itself. A per-call `confirm`
argument protects nothing, since an agent types `confirm=True` as easily as it
names a rating. Sessions are never stored on disk, for the reasons in
[ADR 0001](0001-in-memory-cache-only.md).

## Consequences

The tool list this server advertises depends on its environment, which is
unusual for MCP. A client that cached the list before credentials and
`SENSCRITIQUE_ENABLE_WRITES` were added has to reconnect to see the write
tools.

An armed server trusts the agent driving it. MCP's per-tool approval prompt is
the only interactive check between an agent deciding to rate something and the
rating landing on a real account.
