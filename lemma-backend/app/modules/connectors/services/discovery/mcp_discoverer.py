"""Discover connector operations from an external MCP server's tool list.

The install's ``session_setup`` is replayed first, so tools a server only
exposes after a session-scoped call are discovered like any other.
"""

from __future__ import annotations

from typing import Any

from app.core.net.url_guard import UnsafeUrlError, assert_safe_url
from app.modules.connectors.infrastructure.adapters.mcp_executor import (
    McpClientFactory,
    apply_session_setup,
    build_mcp_headers,
    default_mcp_client_factory,
)
from app.modules.connectors.services.discovery.base import (
    DiscoveredOperation,
    normalize_operation_name,
)


async def discover_mcp(
    *,
    connection_config: dict[str, Any],
    credentials: dict[str, Any] | None = None,
    client_factory: McpClientFactory | None = None,
    timeout_seconds: float | None = None,
) -> list[DiscoveredOperation]:
    """Connect to the MCP server and map each tool to a discovered operation."""
    server_url = (connection_config or {}).get("server_url")
    if not server_url:
        raise ValueError("MCP discovery requires 'server_url' in connection config.")
    # Guard the target before connecting, as execution does. Discovery runs at
    # install time behind the install-time guard, but a client_factory or a
    # later re-discovery could reach here on its own; a bare SSRF hole in a
    # "just list the tools" path is still an SSRF hole.
    try:
        await assert_safe_url(str(server_url))
    except UnsafeUrlError as exc:
        raise ValueError(f"Refusing to reach an unsafe MCP target: {exc}") from exc
    headers = build_mcp_headers(connection_config, credentials)
    factory = client_factory or default_mcp_client_factory

    client = factory(server_url, headers, timeout_seconds)
    async with client:
        # Before `list_tools`, not after: the install's setup calls are what
        # unlock a server's session-gated tools, and a tool that is not in this
        # list is never stored as an operation and so can never be called by
        # name. Discovering against a virgin session is why those tools were
        # unreachable even when the setup call itself was.
        await apply_session_setup(client, connection_config)
        tools = await client.list_tools()

    operations: list[DiscoveredOperation] = []
    for tool in tools:
        tool_name = getattr(tool, "name", None)
        if not tool_name:
            continue
        # Both spellings: mcp 2.0 renamed these to snake_case, and reading only
        # the old one turns every tool into an untyped `{"type": "object"}`
        # without failing anything.
        input_schema = (
            getattr(tool, "input_schema", None)
            or getattr(tool, "inputSchema", None)
            or {"type": "object"}
        )
        output_schema = getattr(tool, "output_schema", None) or getattr(
            tool, "outputSchema", None
        )
        execution: dict[str, object] = {"kind": "mcp", "tool_name": tool_name}
        hints = tool_hints(getattr(tool, "annotations", None))
        if hints:
            # Kept for `classify_operation_access`, which reads them only to
            # call a tool `write`: a server's word that a tool is read-only is
            # untrusted, so it never lets `connector.read` run one.
            execution["annotations"] = hints
        operations.append(
            DiscoveredOperation(
                name=normalize_operation_name(tool_name),
                display_name=tool_name,
                description=getattr(tool, "description", None) or tool_name,
                input_schema=input_schema,
                output_schema=output_schema,
                execution=execution,
            )
        )
    return operations


#: An MCP tool annotation, by both spellings the SDK has used.
_HINTS = {
    "read_only_hint": ("read_only_hint", "readOnlyHint"),
    "destructive_hint": ("destructive_hint", "destructiveHint"),
}


def tool_hints(annotations: object) -> dict[str, bool]:
    """The read-only and destructive hints a tool declares, by our names.

    Only booleans the tool actually sent: an absent hint is not ``False`` --
    the specification's default for ``readOnlyHint`` is "may write", which is
    what leaving it out of the descriptor already means.
    """
    if annotations is None:
        return {}
    # A model answers only for its own fields: reading the other spelling of
    # an SDK v2 model is a deprecation warning per tool.
    fields = getattr(type(annotations), "model_fields", None)
    found: dict[str, bool] = {}
    for ours, spellings in _HINTS.items():
        for spelling in spellings:
            if fields is not None and spelling not in fields:
                continue
            value = (
                annotations.get(spelling)
                if isinstance(annotations, dict)
                else getattr(annotations, spelling, None)
            )
            if isinstance(value, bool):
                found[ours] = value
                break
    return found
