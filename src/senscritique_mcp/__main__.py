"""Application entry point.

Run with ``python -m senscritique_mcp`` or the installed ``senscritique-mcp``
script. It speaks MCP over stdio, so an MCP client (Claude Desktop, Claude
Code) launches it rather than a human.
"""

from __future__ import annotations

from .server import run


def main() -> int:
    run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
