"""The tool surface: a curated core plus one escape hatch, plus writes.

The tools in ``works``, ``users``, ``browse``, ``taste``, ``profile`` and
``discoveries`` cover what an agent actually asks for with no configuration at
all (see the README's tool table), and ``senscritique_call`` reaches everything
else without turning the surface into a mirror of the API. Configuring
credentials adds ``senscritique_account``. Also setting
``SENSCRITIQUE_ENABLE_WRITES`` additionally registers the four write tools in
``account.py``; unarmed or uncredentialed, they are not registered at all, so
an agent cannot call what it cannot see.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import account, browse, discoveries, dispatch, profile, taste, users, works


def register_tools(server: MCPServer[None]) -> None:
    """Register every tool on ``server``."""
    works.register(server)
    users.register(server)
    taste.register(server)
    browse.register(server)
    profile.register(server)
    discoveries.register(server)
    dispatch.register(server)
    account.register(server)


__all__ = ["register_tools"]
