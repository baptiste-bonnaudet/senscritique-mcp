# The server caches in memory, never on disk

The sibling CLI recorded "the CLI owns no state", but that reasoning belongs
to a process that exits after each command. This server is long-lived, and the
library's politeness (one request per 2.5 s) makes a full collection crawl
cost tens of seconds, so a taste conversation that re-reads the same
collection would otherwise re-crawl it on every question. We therefore cache
fetched pages and computed aggregates in memory with a modest TTL, keyed by
user, universe, and filters. Nothing is ever persisted: a restart starts
clean, and the freshness bound is the TTL, not the process age.
