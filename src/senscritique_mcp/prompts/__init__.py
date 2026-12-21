"""Prompts: the recipes that turn these tools into a conversation."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import library


def register_prompts(server: MCPServer[None]) -> None:
    """Register every prompt on ``server``."""
    library.register(server)


__all__ = ["register_prompts"]
