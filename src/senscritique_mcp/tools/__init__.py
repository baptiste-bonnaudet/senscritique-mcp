"""The tool surface: a curated core plus one escape hatch.

Ten tools cover what an agent actually asks for (search, a work, opinions, a
user, a collection, its summary, two tastes compared, browsing, discovery), and
``senscritique_call`` reaches everything else without turning the surface into
a mirror of the API.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import browse, discoveries, dispatch, profile, taste, users, works


def register_tools(server: MCPServer[None]) -> None:
    """Register every tool on ``server``."""
    works.register(server)
    users.register(server)
    taste.register(server)
    browse.register(server)
    profile.register(server)
    discoveries.register(server)
    dispatch.register(server)


__all__ = ["register_tools"]
