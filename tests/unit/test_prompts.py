"""Unit tests for the eight prompts: registration, rendering, and tool drift."""

from __future__ import annotations

import re

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.types import GetPromptResult, TextContent

from senscritique_mcp.server import build_server

EXPECTED_ARGUMENTS: dict[str, set[str]] = {
    "watch-tonight": {"universe", "mood", "username"},
    "taste-portrait": {"username", "universe"},
    "build-taste-profile": {"username", "universe"},
    "discover-from-profile": {"username", "universe", "who"},
    "compare-tastes": {"username", "other_username", "universe"},
    "shared-watchlist": {"username", "other_username", "universe"},
    "year-in-review": {"username", "year", "universe"},
    "release-radar": {"universe", "username"},
}

# A value for every argument any prompt declares, so each prompt can be
# rendered with its own declared arguments filled in.
_ARGUMENT_VALUES: dict[str, str] = {
    "username": "bbo8",
    "other_username": "friend",
    "universe": "movie",
    "mood": "cozy",
    "year": "2025",
    "who": "a director",
}

_TOOL_NAME_PATTERN = re.compile(r"senscritique_[a-z_]+")

# Banned by house style: em dash and en dash. Neither should ever reach an
# agent through a rendered prompt. Written as escapes, not literal glyphs, so
# the ban itself does not trip a lint rule against ambiguous characters.
_EM_DASH = "\u2014"
_EN_DASH = "\u2013"


def _arguments_for(name: str) -> dict[str, str]:
    return {arg: _ARGUMENT_VALUES[arg] for arg in EXPECTED_ARGUMENTS[name]}


async def _render(server: MCPServer[None], name: str) -> str:
    """Render a prompt with representative arguments and join its text."""
    result = await server.get_prompt(name, _arguments_for(name))
    assert isinstance(result, GetPromptResult), f"{name} needs more input: {result!r}"
    chunks: list[str] = []
    for message in result.messages:
        content = message.content
        assert isinstance(content, TextContent), f"{name} sent non-text content"
        chunks.append(content.text)
    return "\n".join(chunks)


@pytest.fixture
def server() -> MCPServer[None]:
    return build_server()


@pytest.mark.anyio
async def test_all_eight_prompts_register_with_their_expected_arguments(
    server: MCPServer[None],
) -> None:
    prompts = {prompt.name: prompt for prompt in await server.list_prompts()}

    assert set(prompts) == set(EXPECTED_ARGUMENTS)
    for name, expected in EXPECTED_ARGUMENTS.items():
        actual = {arg.name for arg in (prompts[name].arguments or [])}
        assert actual == expected, name


@pytest.mark.anyio
async def test_each_prompt_renders_a_message_with_non_empty_text(
    server: MCPServer[None],
) -> None:
    for name in EXPECTED_ARGUMENTS:
        text = await _render(server, name)
        assert text.strip(), name


@pytest.mark.anyio
async def test_every_tool_named_in_a_prompt_actually_exists(
    server: MCPServer[None],
) -> None:
    """Regression test for prompt-to-tool drift: a prompt must never point an
    agent at a tool name that was renamed or removed."""
    tool_names = {tool.name for tool in await server.list_tools()}

    for name in EXPECTED_ARGUMENTS:
        text = await _render(server, name)
        mentioned = set(_TOOL_NAME_PATTERN.findall(text))
        unknown = mentioned - tool_names
        assert not unknown, f"{name} mentions tools that do not exist: {unknown}"
        assert mentioned, f"{name} mentions no tool at all"


@pytest.mark.anyio
async def test_no_prompt_text_contains_an_em_or_en_dash(
    server: MCPServer[None],
) -> None:
    for name in EXPECTED_ARGUMENTS:
        text = await _render(server, name)
        assert _EM_DASH not in text, name
        assert _EN_DASH not in text, name
