"""How failures reach the calling agent.

Every tool body is wrapped in :func:`guard`, which turns a library exception
into an MCP tool error whose text names the failure kind and keeps the
library's own exception name. Agents read that text, so it has to say what went
wrong and what to do about it in one line.
"""

from __future__ import annotations

import functools
from collections.abc import Awaitable, Callable
from typing import Any, Final

from mcp.server.mcpserver.exceptions import ToolError
from senscritique.errors import (
    AuthenticationError,
    EmailNotValidatedError,
    GraphQLError,
    InvalidCredentialsError,
    ParseError,
    PermissionDeniedError,
    RateLimitedError,
    SensCritiqueError,
    SessionExpiredError,
    TransportError,
    UserNotFoundError,
)

from .logger import build_logger

logger = build_logger(__name__)

# The library raises ParseError both for genuinely unexpected payloads and for
# a missing root object, which in practice means the id does not exist. It
# tags the latter with this marker, which is the only signal available.
_UNKNOWN_ID_MARKER: Final = "(unknown id?)"


class ToolFailure(Exception):
    """A failure raised by this server rather than by the library.

    ``kind`` is the short machine-readable label an agent sees; use it for bad
    arguments, unknown operations, and missing configuration.
    """

    def __init__(self, message: str, kind: str = "invalid_request") -> None:
        super().__init__(message)
        self.kind = kind


def classify(exc: BaseException) -> tuple[str, str]:
    """Return the ``(kind, exception name)`` pair describing ``exc``."""
    name = type(exc).__name__
    match exc:
        case ToolFailure():
            return exc.kind, name
        case UserNotFoundError():
            return "user_not_found", name
        case RateLimitedError():
            return "rate_limited", name
        case TransportError():
            return "transport", name
        case ParseError() if _UNKNOWN_ID_MARKER in str(exc):
            return "not_found", name
        case ParseError() | GraphQLError():
            return "bad_shape", name
        # The three concrete auth errors subclass AuthenticationError, so they
        # have to be matched before it.
        case EmailNotValidatedError():
            return "email_not_validated", name
        case SessionExpiredError():
            return "auth_expired", name
        case InvalidCredentialsError():
            return "auth_failed", name
        case AuthenticationError():
            return "auth_required", name
        case PermissionDeniedError():
            return "permission_denied", name
        case ValueError():
            # coerce_universe() and extract_numeric_id() reject bad input.
            return "invalid_request", name
        case _:
            return "internal", name


def message_for(exc: BaseException) -> str:
    """A short sentence describing the failure, aimed at an agent."""
    match exc:
        case RateLimitedError():
            return (
                "SensCritique is rate limiting this server; wait a minute before "
                "retrying, and prefer summary tools over repeated page reads."
            )
        case TransportError() if exc.status_code is not None:
            return f"SensCritique request failed (HTTP {exc.status_code})."
        case TransportError():
            return f"Could not reach SensCritique: {exc}"
        case ParseError() if _UNKNOWN_ID_MARKER in str(exc):
            return "Not found on SensCritique (unknown id?)."
        case GraphQLError():
            return f"SensCritique rejected the query: {exc}"
        case EmailNotValidatedError():
            return (
                "The SensCritique account's email address is not validated, "
                "and every write is refused until it is. Validate it from "
                "the confirmation mail, then retry."
            )
        case SessionExpiredError():
            return (
                "The SensCritique session expired or was rejected. With an "
                "email and password configured the server re-logs in by "
                "itself; with only SENSCRITIQUE_TOKEN it cannot, so refresh "
                "the token."
            )
        case InvalidCredentialsError():
            return "SensCritique rejected the configured credentials."
        case PermissionDeniedError():
            return (
                "This needs to be your own list: SensCritique refuses the "
                "minimal item view of a list you did not author."
            )
        case _:
            return str(exc)


def as_tool_error(exc: BaseException) -> ToolError:
    """Map ``exc`` onto the error an MCP client will see."""
    kind, name = classify(exc)
    return ToolError(f"[{kind}/{name}] {message_for(exc)}")


def guard[**P](
    fn: Callable[P, Awaitable[dict[str, Any]]],
) -> Callable[P, Awaitable[dict[str, Any]]]:
    """Wrap a tool body so library failures surface as MCP tool errors.

    ``functools.wraps`` keeps the signature intact, which is what the SDK
    inspects to build the tool's input schema.
    """

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> dict[str, Any]:
        try:
            return await fn(*args, **kwargs)
        except (SensCritiqueError, ToolFailure, ValueError) as exc:
            logger.warning(
                "tool failed",
                extra={"tool": fn.__name__, "kind": classify(exc)[0]},
            )
            raise as_tool_error(exc) from exc

    return wrapper
