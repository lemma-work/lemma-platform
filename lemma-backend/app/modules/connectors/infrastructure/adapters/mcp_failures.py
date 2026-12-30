"""Telling an MCP call's failures apart: the server's, the install's or ours."""

from __future__ import annotations

import httpx
import httpx2
from fastmcp.exceptions import FastMCPError, McpError

from app.core.net.url_guard import UnsafeUrlError

# What a call to a remote MCP server can realistically fail with: the server
# rejecting it (fastmcp/mcp), the connection failing (httpx/httpx2/OSError), or
# our own deadline firing. Anything outside this set is a bug in this process
# and should surface as one rather than being reported as an upstream fault.
#
# Both http trees, because fastmcp 4's client speaks httpx2 and the two share
# no base class: `httpx2.ConnectError` is neither an `httpx.ConnectError` nor
# an `OSError`, and `httpx2.ReadTimeout` is not a `TimeoutError`. Listing only
# one of them turned a refused connection and an expired deadline into
# unhandled 500s. `usage/infrastructure/provider_retries.py` pairs them the
# same way, for the same reason.
MCP_TRANSPORT_ERRORS: tuple[type[BaseException], ...] = (
    FastMCPError,
    McpError,
    httpx.HTTPError,
    httpx2.HTTPError,
    OSError,
    TimeoutError,
    ValueError,
)


def is_transport_failure(exc: BaseException, *, depth: int = 0) -> bool:
    """Whether ``exc`` is the upstream failing rather than a bug in this process.

    fastmcp buries the real cause twice over. It runs its transport under an
    anyio task group, so a refusal arrives inside an ``ExceptionGroup``; and it
    re-raises connect failures as a bare ``RuntimeError`` with the original only
    attached as ``__cause__``. Matching on the raised type alone therefore misses
    both, which is how connection errors escaped as unhandled 500s instead of
    clean domain failures. Rather than catching ``RuntimeError`` wholesale --
    which would swallow our own bugs -- this follows the chain and only accepts
    it when a genuine transport error is underneath.
    """
    if depth > 5:
        return False
    if isinstance(exc, BaseExceptionGroup):
        return bool(exc.exceptions) and all(
            is_transport_failure(inner, depth=depth + 1) for inner in exc.exceptions
        )
    if isinstance(exc, MCP_TRANSPORT_ERRORS):
        return True
    for nested in (exc.__cause__, exc.__context__):
        if nested is not None and is_transport_failure(nested, depth=depth + 1):
            return True
    return False


def refused_address(exc: BaseException, *, depth: int = 0) -> UnsafeUrlError | None:
    """The address refusal under ``exc``, buried the same ways a failure is.

    The connection checks the address again, so a name that passed the check
    before the call can still be refused here. That says something about the
    install's URL, not about whether its server is up.
    """
    if depth > 5:
        return None
    if isinstance(exc, UnsafeUrlError):
        return exc
    inside = exc.exceptions if isinstance(exc, BaseExceptionGroup) else ()
    for nested in (*inside, exc.__cause__, exc.__context__):
        if nested is not None:
            refused = refused_address(nested, depth=depth + 1)
            if refused is not None:
                return refused
    return None


def flatten_message(exc: BaseException) -> str:
    """Readable text for an error that may be a nested group."""
    if isinstance(exc, BaseExceptionGroup):
        return "; ".join(flatten_message(inner) for inner in exc.exceptions)
    return str(exc)
