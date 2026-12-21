"""The account this server writes as, and the five things it can change.

This is the only tool module that uses the authenticated client to change
anything on SensCritique. Every write here acts on the account configured in
the environment (``SENSCRITIQUE_TOKEN``, or ``SENSCRITIQUE_EMAIL`` and
``SENSCRITIQUE_PASSWORD``), never on the Default User configured for reads.
Five things can change: a work's rating, whether it is finished, wishlisted,
in progress or recommended, the date it was finished, and whether a person is
liked.

``senscritique_account`` registers whenever credentials are configured, since
it is a read. The four write tools below register only when
``SENSCRITIQUE_ENABLE_WRITES`` is also set: an agent cannot call what the
server never registered.
"""

from __future__ import annotations

import datetime
from typing import Annotated, Any, Final

from mcp.server.mcpserver import MCPServer
from pydantic import Field
from senscritique import AuthenticatedSensCritique

from ..cache import CACHE
from ..client import authenticated_client, authenticated_username
from ..config import (
    ENV_EMAIL,
    ENV_PASSWORD,
    ENV_TOKEN,
    auth_configured,
    writes_enabled,
)
from ..errors import ToolFailure, guard
from ..logger import build_logger
from ..serialize import compact
from ..vocabulary import resolve_status, status_label

logger = build_logger(__name__)

_WEB_BASE_URL: Final = "https://www.senscritique.com"

# The four collection statuses this tool can actually set. rated, to-buy and
# recent are filters resolve_status() also accepts, but none is a write here.
_WRITABLE_STATUSES: Final = ("finished", "wishlist", "in-progress", "recommended")


def register(server: MCPServer[None]) -> None:
    """Register the account tool, and the write tools when the server is armed."""

    if auth_configured():

        @server.tool(
            name="senscritique_account",
            description=(
                "Which SensCritique account this server is authenticated as: "
                "answers 'which account am I logged in as'. Every write tool "
                "acts on this account, never on the Default User configured "
                "for reads. Returns email_validated because SensCritique "
                "refuses every write until the account's own email address is "
                "validated; never returns the email address itself, since the "
                "account holder already knows it and an agent has no use for "
                "it."
            ),
            structured_output=False,
        )
        @guard
        async def senscritique_account() -> dict[str, Any]:
            client = await authenticated_client()
            me = await client.me()
            member_since = (
                me.date_created.date().isoformat() if me.date_created else None
            )
            url = (
                f"{_WEB_BASE_URL}/membre/{me.username}" if me.username.strip() else None
            )
            return compact(
                {
                    "username": me.username,
                    "id": me.id,
                    "display_name": me.display_name,
                    "email_validated": me.email_validated,
                    "member_since": member_since,
                    "url": url,
                    "writes_enabled": writes_enabled(),
                }
            )

    if not writes_enabled():
        return

    if not auth_configured():
        logger.warning(
            "writes are armed but no credentials are configured; write tools "
            "were not registered",
            extra={"missing": f"{ENV_TOKEN} or {ENV_EMAIL}/{ENV_PASSWORD}"},
        )
        return

    @server.tool(
        name="senscritique_rate",
        description=(
            "Rate a work 1 through 10 for the authenticated account, or pass "
            "null for rating to remove it. Rating a work also marks it "
            "finished on SensCritique; removing the rating does not unmark "
            "it, use senscritique_set_status(work, 'finished', value=False) "
            "for that. Returns confirmation that SensCritique accepted the "
            "change, not a re-read of the work: reading it back would cost "
            "another rate-limited request."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_rate(
        work: Annotated[
            int | str,
            Field(description="The work's numeric id, or its senscritique.com URL."),
        ],
        rating: Annotated[
            int | None,
            Field(
                description="1 through 10 to rate the work; null removes the rating."
            ),
        ],
    ) -> dict[str, Any]:
        if rating is not None and not 1 <= rating <= 10:
            raise ToolFailure(
                f"rating must be 1..10, got {rating}; pass null to remove the rating"
            )
        client, username = await _writer()
        if rating is None:
            await client.unrate(work)
            return await _confirm(
                username=username,
                work=work,
                change="rating removed",
                note="removing a rating does not unmark the work as finished.",
            )
        await client.rate(work, rating)
        return await _confirm(
            username=username,
            work=work,
            change=f"rated {rating}",
            note=(
                "rating also marks the work finished; the finished date stays "
                "unset until senscritique_set_finished_date."
            ),
        )

    @server.tool(
        name="senscritique_set_status",
        description=(
            "Add or remove one of finished, wishlist, in-progress or "
            "recommended on a work for the authenticated account. value=True "
            "adds the status, value=False removes it. rated, to-buy and "
            "recent are read-only filters here, not statuses this tool can "
            "set: use senscritique_rate to set or clear a rating. Returns "
            "confirmation that SensCritique accepted the change, not a "
            "re-read of the work: reading it back would cost another "
            "rate-limited request."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_set_status(
        work: Annotated[
            int | str,
            Field(description="The work's numeric id, or its senscritique.com URL."),
        ],
        status: Annotated[
            str,
            Field(description=f"One of {', '.join(_WRITABLE_STATUSES)}."),
        ],
        value: Annotated[
            bool, Field(description="True adds the status, False removes it.")
        ] = True,
    ) -> dict[str, Any]:
        # resolve_status() falls back to its default on a blank value, which is
        # right for a read filter and wrong for a write: an agent that sends an
        # empty status must not silently mark a work finished.
        if not status.strip():
            raise ToolFailure(
                f"status is required; expected one of: {', '.join(_WRITABLE_STATUSES)}."
            )
        resolved = resolve_status(status)
        label = status_label(resolved)
        if label not in _WRITABLE_STATUSES:
            if label == "rated":
                raise ToolFailure(
                    "status 'rated' is read-only here; use senscritique_rate "
                    "to set or clear a rating. Writable statuses: "
                    f"{', '.join(_WRITABLE_STATUSES)}."
                )
            raise ToolFailure(
                f"status {label!r} is read-only; expected one of: "
                f"{', '.join(_WRITABLE_STATUSES)}."
            )

        client, username = await _writer()
        if label == "finished":
            done = await (client.mark_done(work) if value else client.unmark_done(work))
            if not done:
                raise ToolFailure(
                    "SensCritique accepted the request but reported no change.",
                    kind="write_rejected",
                )
            change = "marked finished" if value else "unmarked finished"
        elif label == "wishlist":
            await (client.wish(work) if value else client.unwish(work))
            change = "added to wishlist" if value else "removed from wishlist"
        elif label == "in-progress":
            await (client.set_current(work) if value else client.remove_current(work))
            change = "marked in progress" if value else "unmarked in progress"
        else:  # recommended
            await (client.recommend(work) if value else client.unrecommend(work))
            change = "recommended" if value else "un-recommended"

        return await _confirm(username=username, work=work, change=change)

    @server.tool(
        name="senscritique_set_finished_date",
        description=(
            "Set the date a work was marked finished, YYYY-MM-DD, for the "
            "authenticated account. The work has to already be marked "
            "finished for this to mean anything: rating a work or "
            "senscritique_set_status only sets the mark, never a date. "
            "SensCritique reads the date in Europe/Paris, not UTC, so it can "
            "read back one calendar day earlier when read in UTC. Returns "
            "confirmation that SensCritique accepted the change, not a "
            "re-read of the work: reading it back would cost another "
            "rate-limited request."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_set_finished_date(
        work: Annotated[
            int | str,
            Field(description="The work's numeric id, or its senscritique.com URL."),
        ],
        date: Annotated[str, Field(description="The finished date, YYYY-MM-DD.")],
    ) -> dict[str, Any]:
        try:
            parsed = datetime.date.fromisoformat(date)
        except ValueError as exc:
            raise ToolFailure(f"date must be YYYY-MM-DD, got {date!r}") from exc
        client, username = await _writer()
        await client.set_date_done(work, parsed)
        return await _confirm(
            username=username,
            work=work,
            change=f"finished date set to {parsed.isoformat()}",
            note=(
                "SensCritique reads this date in Europe/Paris, not UTC, so it "
                "can read back one calendar day earlier in UTC."
            ),
        )

    @server.tool(
        name="senscritique_like_person",
        description=(
            "Like or unlike a person for the authenticated account: a "
            "director, screenwriter, producer, actor, or a company such as a "
            "studio or label. value=True likes, value=False removes the "
            "like. Returns confirmation that SensCritique accepted the "
            "change, not a re-read of the person: reading it back would cost "
            "another rate-limited request."
        ),
        structured_output=False,
    )
    @guard
    async def senscritique_like_person(
        person: Annotated[
            int | str,
            Field(
                description=(
                    "The person's numeric id, or their senscritique.com URL. "
                    "Covers companies, studios and labels too."
                )
            ),
        ],
        value: Annotated[
            bool, Field(description="True likes the person, False removes the like.")
        ] = True,
    ) -> dict[str, Any]:
        client, username = await _writer()
        if value:
            await client.like_person(person)
            change = "liked"
        else:
            await client.unlike_person(person)
            change = "unliked"
        return await _confirm(username=username, person=person, change=change)


async def _writer() -> tuple[AuthenticatedSensCritique, str]:
    """The live client and the account's username, resolved before any write.

    Resolving the username may cost a ``me()`` call on the token path, and it
    must not fail after the write landed: a retry would repeat the change.
    """
    client = await authenticated_client()
    return client, await authenticated_username()


async def _confirm(
    *,
    username: str,
    change: str,
    work: int | str | None = None,
    person: int | str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """Invalidate the account's cached reads and build the uniform confirmation.

    Only a collection write invalidates. Liking a person changes nothing this
    server caches: the Taste Profile is built from ratings, not from likes, and
    dropping it would cost the next caller a minute of re-crawling for nothing.
    """
    if work is not None:
        CACHE.invalidate_user(username)
    payload: dict[str, Any] = {"ok": True, "account": username}
    if work is not None:
        payload["work"] = work
    if person is not None:
        payload["person"] = person
    payload["change"] = change
    if note is not None:
        payload["note"] = note
    return payload
