"""The MCP server itself: instructions, lifespan, and tool registration."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import __version__
from .client import close_client
from .config import auth_configured, default_username, writes_enabled
from .logger import build_logger, redirect_stdout_handlers_to_stderr
from .prompts import register_prompts
from .tools import register_tools

logger = build_logger(__name__)

INSTRUCTIONS = """\
SensCritique (senscritique.com) is a French catalogue of films, TV shows,
books, games, comics and music where users rate and review what they finish. This server is read-only
by default. Configuring credentials (SENSCRITIQUE_EMAIL/PASSWORD or
SENSCRITIQUE_TOKEN) unlocks personalized reads, such as versus and
my_list_items. Also setting SENSCRITIQUE_ENABLE_WRITES registers write tools,
which act on that authenticated account, not on the server's Default User.

Vocabulary this server speaks:
- universe: movie, tv-show, book, game, comic, album, track (one universe per call).
- collection status: finished, wishlist, in-progress, recommended, rated,
  to-buy, recent.
- site_rating is SensCritique's own average out of 10; user_rating is what one
  user gave.

Working with it:
- Every user-scoped tool falls back to the server's configured default user
  when no username is given.
- Requests are rate limited to roughly one every 2.5 seconds and results are
  cached for a few minutes. Prefer senscritique_collection_summary over paging
  a whole collection, and reuse what you already fetched.
- senscritique_call reaches the operations that have no dedicated tool (lists,
  polls, people, franchises, release calendars). Call it with no operation to
  get the catalogue.
"""


@asynccontextmanager
async def _lifespan(server: MCPServer[None]) -> AsyncIterator[None]:
    """Hold the SensCritique client open for the life of the session."""
    logger.info(
        "senscritique-mcp started",
        extra={
            "default_user_configured": default_username() is not None,
            "authenticated": auth_configured(),
            "writes_enabled": writes_enabled(),
        },
    )
    try:
        yield None
    finally:
        await close_client()
        logger.info("senscritique-mcp stopped")


def build_server() -> MCPServer[None]:
    """Assemble the server with every tool and prompt registered."""
    # The library configures its loggers on stdout at import time, and stdout
    # is the MCP wire under the stdio transport.
    redirect_stdout_handlers_to_stderr()

    server: MCPServer[None] = MCPServer(
        name="senscritique",
        title="SensCritique",
        version=__version__,
        instructions=INSTRUCTIONS,
        lifespan=_lifespan,
    )
    register_tools(server)
    register_prompts(server)
    return server


def run(transport: str = "stdio") -> None:
    """Run the server on the given transport (stdio in practice)."""
    server: Any = build_server()
    server.run(transport)
