"""Taste Profile: the tool wrapper around ``profile.py``'s resumable build."""

from __future__ import annotations

import datetime
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from .. import profile
from ..client import resolve_username
from ..errors import guard
from ..vocabulary import resolve_universe


def register(server: MCPServer[None]) -> None:
    """Register the profile tools."""

    @server.tool(
        name="senscritique_taste_profile",
        description=(
            "Build a Taste Profile: what a user is drawn to and what they are "
            "not, computed from the works they rated highest and lowest, with "
            "the genres, directors, screenwriters and actors behind them. "
            "Building one takes several rate-limited requests, so it happens "
            "one batch at a time: call this tool again with the 'cursor' it "
            "just returned, and keep calling until 'done' is true. Every call "
            "returns the complete profile over everything enriched so far, "
            "not only the new batch, so save the latest answer and never try "
            "to merge answers yourself. A batch costs roughly one "
            "rate-limited request per work, about fifty seconds for the "
            "default batch of twenty. Nothing is stored on this server: the "
            "caller is expected to save the finished profile to a file."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_taste_profile(
        username: Annotated[
            str | None,
            Field(
                description=(
                    "The user whose profile to build; defaults to the Default User."
                )
            ),
        ] = None,
        universe: Annotated[
            str,
            Field(
                description="One of movie, tv-show, book, game, comic, album or track."
            ),
        ] = "movie",
        cursor: Annotated[
            int,
            Field(
                description=(
                    "Where to resume: the cursor a previous call returned. 0 to "
                    "start a fresh build."
                ),
                ge=0,
            ),
        ] = 0,
        batch: Annotated[
            int,
            Field(
                description="How many sampled works to enrich this call.",
                ge=1,
                le=profile.MAX_BATCH,
            ),
        ] = profile.DEFAULT_BATCH,
        loved: Annotated[
            int,
            Field(
                description="How many of the user's highest-rated works to sample.",
                ge=1,
                le=profile.MAX_SAMPLE_SIDE,
            ),
        ] = profile.DEFAULT_LOVED,
        disliked: Annotated[
            int,
            Field(
                description="How many of the user's lowest-rated works to sample.",
                ge=0,
                le=profile.MAX_SAMPLE_SIDE,
            ),
        ] = profile.DEFAULT_DISLIKED,
    ) -> dict[str, Any]:
        resolved_username = resolve_username(username)
        resolved_universe = resolve_universe(universe)
        query = profile.ProfileQuery(
            username=resolved_username,
            universe=resolved_universe,
            loved=loved,
            disliked=disliked,
        )
        sample = await profile.select_sample(query)

        # No rated works at all: an honest empty profile beats an error.
        if len(sample) == 0:
            return profile.build_payload(
                query,
                profile.Accumulator(),
                sample,
                0,
                built_at=datetime.date.today(),
            )

        if cursor >= len(sample):
            accumulator = profile.load_accumulator(query)
            return profile.build_payload(
                query, accumulator, sample, cursor, built_at=datetime.date.today()
            )

        accumulator, new_cursor = await profile.enrich_batch(
            query, sample, cursor, batch
        )
        return profile.build_payload(
            query, accumulator, sample, new_cursor, built_at=datetime.date.today()
        )
