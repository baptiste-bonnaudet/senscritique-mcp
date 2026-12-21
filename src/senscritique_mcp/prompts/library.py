"""The eight prompts: recipes that turn the tool surface into a conversation.

Each prompt returns a single instruction message for the assistant to follow.
Arguments arrive as strings from the MCP client, so every parameter here is a
``str`` with a sensible default; an empty string means "not given". These
functions do no I/O themselves, they only write the plan the assistant then
carries out with the tools.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.prompts import base

_USERNAME_FALLBACK = (
    "If username is blank, call the tools without a username so they fall "
    "back to the server's configured default user. If that fails because no "
    "default user is configured, ask the person which SensCritique username "
    "to use. Never guess a username."
)

_RATE_LIMIT_NOTE = (
    "This server is rate limited to roughly one request every 2.5 seconds, "
    "so a cold call can take up to a minute; say so if the first tool call "
    "is slow rather than looking stuck. Always call "
    "senscritique_collection_summary before paging a collection, and never "
    "page through a whole collection when the summary already answers the "
    "question."
)

_LINK_NOTE = (
    "Every work, list, and profile the tools return carries a "
    "senscritique.com URL; link to it whenever you mention a title or a "
    "person by name."
)

_PROFILE_PATH_NOTE = (
    "A Taste Profile, when one has been built for this person and universe, "
    "lives on disk at exactly this path: "
    "~/.senscritique/taste/<username>.<universe>.json, with the resolved "
    "username and universe (movie, tv-show, book, game, comic, album or "
    "track) filled in. That exact "
    "path is the contract that lets a later session find the same profile "
    "again, so always read and write it there and nowhere else."
)


def register(server: MCPServer[None]) -> None:
    """Register the prompts."""

    @server.prompt(
        name="watch-tonight",
        title="Watch tonight",
        description=(
            "Pick one thing to watch or read right now, from the wishlist "
            "crossed with what is actually available."
        ),
    )
    def watch_tonight(
        universe: str = "movie",
        mood: str = "",
        username: str = "",
    ) -> list[base.Message]:
        return [
            base.UserMessage(
                "Help me decide what to watch or read tonight, universe "
                f"{universe!r}"
                + (f", in the mood for {mood!r}" if mood else "")
                + ".\n\n"
                f"{_USERNAME_FALLBACK}\n\n"
                f"{_PROFILE_PATH_NOTE}\n\n"
                "1. Check for that Taste Profile file first. If it exists, "
                "read it and let its genres and its seek and avoid people "
                "steer every pick that follows, that reads sharper than a "
                "collection summary. If it does not exist, fall back to "
                "senscritique_collection_summary(username, universe) "
                "exactly as you would otherwise: the decades they favour, "
                "their harshness against the site average, their favourites "
                "and the works they rate furthest from the crowd. That "
                "query carries no genre breakdown of its own, the "
                "collection query returns no genre per work. Either way, do "
                "not build a profile here: a full build takes a few "
                "minutes, and a pick for tonight should never wait on "
                "one.\n"
                "2. Call senscritique_collection(username, universe, "
                "status='wishlist', limit around 30) to see what they "
                "already want to get to. Do not page past what you need.\n"
                "3. For movie or tv-show, call senscritique_browse(universe, "
                "kind='streaming') and cross it against the wishlist: a "
                "wishlist title that is actually streaming right now is the "
                "strongest kind of candidate. For book, there is no "
                "streaming step, work straight from the wishlist.\n"
                "4. If a mood was given, or the wishlist crossed with "
                "streaming comes up thin, call senscritique_roulette"
                "(universe) for a couple of fresh picks outside the "
                "wishlist, or senscritique_search for something specific "
                "the mood calls for. Use senscritique_work on any finalist "
                "you need more detail on (synopsis, runtime) before "
                "deciding.\n\n"
                f"{_RATE_LIMIT_NOTE} {_LINK_NOTE}\n\n"
                "End with a short shortlist (3 to 5 works, one line each: "
                "title, year, link, why it's here), then one clear "
                "recommendation set apart from the list, with two or three "
                "sentences on why it fits tonight specifically (the mood if "
                "given, the taste the summary showed, and what's actually "
                "available)."
            )
        ]

    @server.prompt(
        name="taste-portrait",
        title="Taste portrait",
        description=(
            "Describe what a person's taste actually is, in prose, from "
            "their collection summary."
        ),
    )
    def taste_portrait(
        username: str = "",
        universe: str = "movie",
    ) -> list[base.Message]:
        return [
            base.UserMessage(
                f"Write a taste portrait for universe {universe!r}.\n\n"
                f"{_USERNAME_FALLBACK}\n\n"
                "1. Call senscritique_collection_summary(username, "
                "universe). This one call carries counts, rating "
                "distribution, decades, harshness against the site average, "
                "favourites, the most divergent works, and recent activity, "
                "it should be nearly everything you need. There is no genre "
                "breakdown in it: the collection query returns no genre per "
                "work, so lean on decades, favourites and divergence "
                "instead.\n"
                "2. Read the harshness figure closely: does this person "
                "rate above or below the site average, and by how much. "
                "That single number says more about their taste than the "
                "genre list does.\n"
                "3. Find the most divergent works in the summary, the ones "
                "furthest from the site average in either direction, and "
                "use them as your concrete evidence. Only reach for "
                "senscritique_collection if the summary does not already "
                "surface specific standout works, and even then keep it to "
                "one small bounded page, never a full crawl.\n\n"
                f"{_RATE_LIMIT_NOTE} {_LINK_NOTE}\n\n"
                "Write the portrait as prose, two to four short paragraphs, "
                "not a table or a bare list of numbers. Lead with what kind "
                "of viewer or reader this is (generous or harsh, adventurous "
                "or loyal to a few genres, drawn to a certain decade), back "
                "it up with two or three named, linked works that make the "
                "point, and let the numbers appear inside sentences rather "
                "than as a stats dump."
            )
        ]

    @server.prompt(
        name="build-taste-profile",
        title="Build taste profile",
        description=(
            "Build or refresh a person's Taste Profile: the genres and "
            "people their highest- and lowest-rated works share. Takes a "
            "few minutes on a cold build."
        ),
    )
    def build_taste_profile(
        username: str = "",
        universe: str = "movie",
    ) -> list[base.Message]:
        return [
            base.UserMessage(
                f"Build or refresh a Taste Profile for universe {universe!r}"
                ".\n\n"
                f"{_USERNAME_FALLBACK}\n\n"
                f"{_PROFILE_PATH_NOTE}\n\n"
                "1. Check whether that file already exists. If it does, "
                "read its built_from_rating_count and built_at, then call "
                "senscritique_user_profile(username) and read "
                "rated_per_universe for this universe. If the file was "
                "built recently, within roughly the last month, and the "
                "rating count has barely moved since (a handful of new "
                "ratings, or a few percent for a large collection), the "
                "profile is still good: tell the person that plainly, "
                "summarize what the file already says, and stop there. Do "
                "not rebuild for a handful of new ratings.\n"
                "2. Otherwise, a build is needed. Tell the person up front "
                "that a full build takes a few minutes of rate-limited "
                "fetching before you start.\n"
                "3. Call senscritique_taste_profile(username, universe, "
                "cursor=0). Its response carries the sample size and the "
                "new cursor; use the sample size together with the default "
                "batch of twenty, at roughly fifty seconds a batch, to tell "
                "the person about how many batches remain. Save this "
                "payload to the file at the path above right away.\n"
                "4. Keep calling senscritique_taste_profile(username, "
                "universe, cursor=<the cursor the previous call returned>), "
                "saving the latest full payload to the same file after "
                "every single batch, so a lost step costs one batch, never "
                "the whole build. Stop once a response comes back with "
                "done true.\n\n"
                f"{_RATE_LIMIT_NOTE} {_LINK_NOTE}\n\n"
                "Finish with a short, human summary of what the profile "
                "actually says about this person: the genres and people "
                "they gravitate to or steer clear of, the decades they "
                "favour, named and linked where the profile gives you a "
                "url. Not a dump of the JSON."
            )
        ]

    @server.prompt(
        name="discover-from-profile",
        title="Discover from profile",
        description=(
            "Find new works from the directors, writers and actors a "
            "person's Taste Profile says they love, that they have not "
            "rated or wishlisted yet."
        ),
    )
    def discover_from_profile(
        username: str = "",
        universe: str = "movie",
        who: str = "",
    ) -> list[base.Message]:
        return [
            base.UserMessage(
                "Find new works from the people this person's Taste "
                f"Profile says they love, universe {universe!r}"
                + (f", focused on {who!r}" if who else "")
                + ".\n\n"
                f"{_USERNAME_FALLBACK}\n\n"
                f"{_PROFILE_PATH_NOTE}\n\n"
                "1. Read that file. If it does not exist, say so plainly "
                "and point the person at the build-taste-profile prompt "
                "rather than building one yourself here: a full build "
                "costs a few minutes the person did not ask for right "
                "now.\n"
                "2. If who was given, find that named person inside the "
                "profile's people (directors, screenwriters or actors) and "
                "use them. Otherwise pick up to eight people across those "
                "three groups, favouring the seek verdict and the highest "
                "average_rating first, that is where this person's "
                "enthusiasm is strongest.\n"
                "3. Call senscritique_discoveries(people=<their ids>, "
                "username, universe, role=<the section they came from>), "
                "passing at most eight ids in one call and one call per "
                "section, since role takes a single value: 'director' for "
                "ids from directors, 'screenwriter' for screenwriters, "
                "'actor' for actors. Without role you get every credit, "
                "which means documentaries a director was merely "
                "interviewed for rather than the films they made. It "
                "returns what each of them has worked on that this person "
                "has neither rated nor wishlisted yet, indexed by "
                "person_id only, it carries no name: match each person_id "
                "back to that person's entry in the profile for their name "
                "and link.\n"
                "4. Call senscritique_work on a couple of the strongest "
                "finalists at most, for a synopsis or extra detail, never "
                "on every result it hands back.\n\n"
                f"{_RATE_LIMIT_NOTE} {_LINK_NOTE}\n\n"
                "Present the results grouped by person: their name linked, "
                "one line on why they're in this profile (their verdict "
                "and average rating there), then their works each as title, "
                "year, site rating and link. Keep it to the strongest "
                "handful per person, not everything senscritique_"
                "discoveries returns."
            )
        ]

    @server.prompt(
        name="compare-tastes",
        title="Compare tastes",
        description=(
            "Where two people's tastes agree, where they part, and what "
            "each should try from the other."
        ),
    )
    def compare_tastes(
        username: str = "",
        other_username: str = "",
        universe: str = "movie",
    ) -> list[base.Message]:
        return [
            base.UserMessage(
                f"Compare two people's tastes in universe {universe!r}.\n\n"
                f"{_USERNAME_FALLBACK} There is no default for the second "
                "person: if other_username is blank, ask who to compare "
                "against rather than guessing.\n\n"
                "1. Call senscritique_taste_comparison(username, "
                "other_username, universe). It already computes the shared "
                "works, the rating disagreements, and the one-sided loves, "
                "that is the core of the answer.\n"
                "2. Only reach for senscritique_collection_summary on "
                "either username if you need more context on their general "
                "taste (harshness, decades, favourites) than the comparison "
                "itself gives you.\n\n"
                f"{_RATE_LIMIT_NOTE} {_LINK_NOTE}\n\n"
                "This is not a competition and not a score: do not declare "
                "a winner or rank the two people against each other. Write "
                "it as three short parts: where they genuinely agree (the "
                "shared works and why they land the same for both), where "
                "they part company (the biggest rating disagreements, named "
                "and linked, with a guess at why), and one concrete work "
                "each person should try from the other's side, drawn from "
                "the one-sided loves."
            )
        ]

    @server.prompt(
        name="shared-watchlist",
        title="Shared watchlist",
        description=(
            "Build a short list two people would genuinely enjoy together, "
            "weighted by where their tastes already agree."
        ),
    )
    def shared_watchlist(
        username: str = "",
        other_username: str = "",
        universe: str = "movie",
    ) -> list[base.Message]:
        return [
            base.UserMessage(
                "Build a short shared watchlist for two people, universe "
                f"{universe!r}.\n\n"
                f"{_USERNAME_FALLBACK} There is no default for the second "
                "person: if other_username is blank, ask who the other "
                "person is rather than guessing.\n\n"
                "1. Call senscritique_taste_comparison(username, "
                "other_username, universe). Use the shared works to see "
                "where their ratings already agree, that agreement is your "
                "weighting signal. Use the one-sided loves as your "
                "candidate pool: a work one person finished and rated well "
                "that the other has not touched at all is exactly what "
                "belongs on a shared watchlist.\n"
                "2. Favour candidates that sit close to the shared works in "
                "period and register, over one-sided loves that look like an "
                "outlier for the person who has not got to them. Listings "
                "carry no genres, so call senscritique_work on a finalist or "
                "two when you need the genres and creators to judge the fit, "
                "not on every candidate.\n"
                "3. For movie or tv-show, call senscritique_browse"
                "(universe, kind='streaming') to check the strongest "
                "candidates are actually available to watch now.\n\n"
                f"{_RATE_LIMIT_NOTE} {_LINK_NOTE}\n\n"
                "End with 3 to 5 candidates, each one line (title, year, "
                "link, who has already finished it and why the other should "
                "join them), then one clear top pick for tonight with two "
                "or three sentences on why it should land for both of "
                "them."
            )
        ]

    @server.prompt(
        name="year-in-review",
        title="Year in review",
        description=(
            "What a person finished in a given year: how much, what stood "
            "out, what disappointed."
        ),
    )
    def year_in_review(
        username: str = "",
        year: str = "",
        universe: str = "movie",
    ) -> list[base.Message]:
        return [
            base.UserMessage(
                f"Write a year in review for universe {universe!r}"
                + (f", year {year}" if year else "")
                + ".\n\n"
                f"{_USERNAME_FALLBACK} If year is blank, ask which year "
                "rather than guessing.\n\n"
                "1. Call senscritique_collection(username, universe, "
                "status='finished', year_done=year, limit up to 50). "
                "This is already scoped to one year, so paging through it "
                "with the returned next_offset until has_more is false is "
                "fine, it is not a whole-collection crawl. If the year was "
                "unusually full, a bounded sample is still fine, say so.\n"
                "2. Use each item's user_rating and date_done to work out "
                "the shape of the year: how many works finished, whether "
                "activity was steady or clustered, which few carry the "
                "highest ratings (what stood out), and which carry the "
                "lowest (what disappointed).\n\n"
                f"{_RATE_LIMIT_NOTE} {_LINK_NOTE}\n\n"
                "Write it as a short narrative: how much they got through "
                "this year, when they were most active if that's visible, "
                "two or three standout works named and linked, one or two "
                "disappointments, and a single short closing line that "
                "sums up the year in one image or observation, not a "
                "generic wrap-up sentence."
            )
        ]

    @server.prompt(
        name="release-radar",
        title="Release radar",
        description=(
            "What is out now or landing soon that is worth this person's "
            "attention, matched against their taste."
        ),
    )
    def release_radar(
        universe: str = "movie",
        username: str = "",
    ) -> list[base.Message]:
        return [
            base.UserMessage(
                f"Find what's worth this person's attention right now in "
                f"universe {universe!r}.\n\n"
                f"{_USERNAME_FALLBACK}\n\n"
                f"{_PROFILE_PATH_NOTE}\n\n"
                "1. Check for that Taste Profile file first. If it exists, "
                "read it and use its genres and its seek and avoid people to "
                "judge every candidate that follows, that is sharper than a "
                "collection summary. If it does not exist, fall back to "
                "senscritique_collection_summary(username, universe) "
                "exactly as you would otherwise, to learn the decades they "
                "favour, their harshness, and their favourites. Either way "
                "this is how you avoid recommending something they'd hate, "
                "and either way, do not build a profile here: a full build "
                "takes a few minutes and a release check should not wait on "
                "one.\n"
                "2. Call senscritique_browse(universe, kind='releases') "
                "for what's out now or landing soon. For movie or "
                "tv-show, also check senscritique_browse(universe, "
                "kind='streaming') for anything newly available that fits "
                "their taste.\n"
                "3. Call senscritique_collection(username, universe, "
                "status='wishlist', limit around 30) and skip anything "
                "that's already there, they know about it already. Only "
                "check status='finished' too if the summary shows a small "
                "enough collection that one bounded page covers it, "
                "otherwise don't crawl it just to filter duplicates.\n\n"
                f"{_RATE_LIMIT_NOTE} {_LINK_NOTE}\n\n"
                "End with 4 to 6 releases or arrivals, best fit first, each "
                "one line (title, year, link, and the one thing about "
                "their taste, a genre, a decade, a creator, that makes this "
                "a fit), skipping anything they already have marked."
            )
        ]
