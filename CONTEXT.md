# SensCritique MCP

The MCP server front-end to SensCritique. It exposes a curated, agent-shaped
tool surface over the `senscritique` library so that AI agents can
research works, read tastes, and recommend. It speaks the agent's vocabulary
at the boundary and the library's underneath.

## Language

### Catalogue (shared with the library and CLI)

**Work**:
Anything SensCritique catalogues and rates: a film, TV show, book, game, comic,
album, or track.
_Avoid_: Product (the API's term), title, item, entry

**Universe**:
The category a work belongs to. One of movie, TV show, book, game, comic,
album, track.
_Avoid_: Type, category, medium, kind

**User**:
Someone with a SensCritique account, identified by a username.
_Avoid_: Member, profile (except in the `senscritique_user_profile` tool name)

**Collection**:
The set of works a user has marked, with the rating and status they gave each
one.
_Avoid_: Library, watchlist, diary, log

**Rating**:
A score out of 10 that a user gives a work.
_Avoid_: Score, note, mark

**Person**:
Someone credited on a work: a director, screenwriter, producer or actor, or a
company such as a studio or label. Identified by a numeric id, which is what
makes it possible to walk from a person to everything they worked on.
_Avoid_: Contact (the API's and library's term), creator, credit, talent

**Review**:
A titled long-form piece of writing about a work.
_Avoid_: Critique, article, post

**Shout**:
A short untitled comment on a work, distinct from a review.
_Avoid_: Comment, note, blurb

### Collection statuses

The MCP's friendly names for what the API calls `ProductAction`. One alias per
action, universe-neutral (a book is finished, not seen).

**Finished**:
The status of a work a user has completed. API `DONE`.
_Avoid_: Seen, watched, read, done

**Wishlist**:
The status of a work a user wants to get to. API `WISH`.
_Avoid_: Wish, envies, want-to-see

**In Progress**:
The status of a work a user has started but not finished. API `CURRENT`.
_Avoid_: Current, watching, reading

**Recommended**:
The status of a work a user recommends to others. API `RECOMMEND`.

**Rated**:
The filter for works a user has given a rating. API `RATING`.

**To Buy**:
The status of a work on a user's purchase list. API `SHOPPING_LIST`.
_Avoid_: Shopping list

**Recent**:
The filter for a user's latest collection activity. API `RECENT`.

### Concepts this server introduces

**Collection Summary**:
A server-computed aggregate of one user's collection in one universe: counts,
rating distribution, decades, harshness against the site average, favourites,
the works furthest from the crowd, and recent activity. No genre breakdown: the
collection listing carries no genre per work.
_Avoid_: Taste Profile (that is a different, deeper thing), stats, digest

**Taste Profile**:
What a user's ratings say they are drawn to and put off by: genres and people,
each with a verdict of seek, avoid or mixed. Built from the works they rated
highest and lowest, one detail read per work, and judged against their own
average rather than a fixed score.
_Avoid_: Preferences, model, fingerprint, DNA

**Discovery**:
A work credited to a Person in a user's Taste Profile that is absent from their
Collection, meaning they have neither rated nor wishlisted it.
_Avoid_: Recommendation (that is what the agent writes from these), suggestion

**Roulette**:
The site's own random draw: a fresh release and a popular work, optionally
steered by mood. Distinct from a Discovery, which comes from the person's own
Taste Profile rather than from chance.
_Avoid_: Discovery, shuffle, random

**Taste Comparison**:
The computed relationship between two users' collections in one universe:
shared works, rating disagreements, and one-sided loves.
_Avoid_: Overlap, duel, match

**Versus**:
SensCritique's own head-to-head between the Account and another user, reached
through `senscritique_call`. It needs credentials, unlike a Taste Comparison,
which this server computes itself from two public collections.

**Account**:
The authenticated identity the server writes as: the credentials configured in
the environment, resolved once via login or a session token. Distinct from the
Default User, which only supplies a username for reads and cannot receive a
write.
_Avoid_: Profile, session, logged-in user

**Write Access**:
Whether the server may call a mutation at all. Off unless
`SENSCRITIQUE_ENABLE_WRITES` is set and an Account is configured; when off, the
write tools are not registered, not merely refused.
_Avoid_: Write mode, admin mode, unlocked

**Default User**:
The username a personal install configures so that "my collection" needs no
argument. Any user-scoped tool accepts an explicit username that overrides it.
Distinct from the Account, which is who the server writes as.
_Avoid_: Me, owner, account holder

**Detail Tier**:
The level of depth a detail tool returns: basic essentials by default, heavy
blocks (cast, histogram, providers, seasons) only on request.
_Avoid_: Verbosity, mode

**Escape Hatch**:
The single dispatcher tool that reaches any whitelisted library operation not
promoted to a core tool, and documents them on demand.
_Avoid_: Generic tool, passthrough, raw API
