"""The ``read`` / ``write`` / ``unknown`` label ``connector.read`` keys on.

Conservative on purpose: ``read`` only where a fixed operation cannot change
anything, ``unknown`` where nothing says, and never ``read`` for what a caller
or a third-party server shapes -- the raw passthrough, a free-form SQL query,
an MCP tool's own read-only hint.
"""

from __future__ import annotations

from uuid import uuid4

import mcp.types as mcp_types
import pytest

from app.modules.connectors.domain.connector_operation import (
    ConnectorOperationEntity,
    InstallOperationEntity,
    ResolvedOperation,
)
from app.modules.connectors.domain.operation_access import (
    call_access,
    classify_operation_access,
    listable_for_reader,
)
from app.modules.connectors.infrastructure.openapi.spec_import import (
    build_raw_passthrough,
)
from app.modules.connectors.services.discovery.mcp_discoverer import tool_hints

_RAW = {"kind": "http", "mode": "raw", "server_url": "https://api.example.com"}


@pytest.mark.parametrize(
    ("kind", "execution", "expected"),
    [
        ("http", {"kind": "http", "mode": "openapi", "method": "GET"}, "read"),
        ("http", {"kind": "http", "mode": "openapi", "method": "head"}, "read"),
        ("http", {"kind": "http", "mode": "openapi", "method": "OPTIONS"}, "read"),
        ("http", {"kind": "http", "mode": "openapi", "method": "POST"}, "write"),
        ("http", {"kind": "http", "mode": "openapi", "method": "DELETE"}, "write"),
        ("http", {"kind": "http", "mode": "openapi"}, "unknown"),
        # The caller shapes a raw request: never a read, even curated one.
        ("http", _RAW, "write"),
        ("http", {**_RAW, "method": "GET"}, "write"),
        ("http", {**_RAW, "access": "read"}, "write"),
        ("http", {**_RAW, "method": "POST", "path": "/graphql"}, "write"),
        # A free-form statement can call a function that writes.
        ("sql", {"kind": "sql", "op": "query"}, "write"),
        ("sql", {"kind": "sql", "op": "list_tables"}, "read"),
        ("sql", {"kind": "sql", "op": "describe_table"}, "read"),
        ("mcp", {"kind": "mcp", "tool_name": "t"}, "unknown"),
        # The server's own read-only hint is untrusted.
        (
            "mcp",
            {"kind": "mcp", "annotations": {"read_only_hint": True}},
            "unknown",
        ),
        (
            "mcp",
            {"kind": "mcp", "annotations": {"destructive_hint": True}},
            "write",
        ),
        (
            "mcp",
            {
                "kind": "mcp",
                "annotations": {"read_only_hint": True, "destructive_hint": True},
            },
            "write",
        ),
        ("mcp", {"kind": "mcp", "annotations": {"read_only_hint": False}}, "write"),
        ("mcp", {"kind": "mcp", "annotations": {"idempotent_hint": True}}, "unknown"),
        ("composio", {"kind": "composio", "tool": "X"}, "unknown"),
        ("composio", None, "unknown"),
        # Curated in the catalog: wins over what the method says.
        ("http", {"kind": "http", "method": "POST", "access": "read"}, "read"),
        ("composio", {"kind": "composio", "access": "READ"}, "read"),
        ("http", {"kind": "http", "method": "GET", "access": "bogus"}, "read"),
    ],
)
def test_an_operation_is_labelled_by_what_it_says(kind, execution, expected):
    assert classify_operation_access(kind, execution) == expected


@pytest.mark.parametrize("method", ["GET", "head", "POST", None])
@pytest.mark.parametrize("stored", ["read", "unknown", "write"])
def test_the_raw_passthrough_is_a_write_whatever_the_call_names(method, stored):
    """Slack's Web API posts a message on a GET: the method a caller picks
    says nothing about what the path it also picks does."""
    payload = {"method": method, "path": "/chat.postMessage"} if method else {}
    assert call_access(stored, _RAW, payload) == "write"


@pytest.mark.parametrize(
    "execution",
    [
        {"kind": "mcp", "tool_name": "t", "annotations": {"read_only_hint": True}},
        {"kind": "sql", "op": "query"},
    ],
)
def test_a_read_label_stored_under_an_older_rule_does_not_widen_a_reader(execution):
    assert call_access("read", execution, {}) == "unknown"
    assert not listable_for_reader("read", execution)


def test_an_operator_may_still_curate_an_mcp_tool_or_a_query_as_a_read():
    for execution in (
        {"kind": "mcp", "tool_name": "t", "access": "read"},
        {"kind": "sql", "op": "query", "access": "read"},
    ):
        assert classify_operation_access(None, execution) == "read"
        assert call_access("read", execution, {}) == "read"


def test_a_stored_label_answers_for_everything_else():
    execution = {"kind": "http", "method": "GET"}
    assert call_access("read", execution, {"method": "POST"}) == "read"
    assert call_access("write", execution, {}) == "write"
    assert call_access("nonsense", execution, {}) == "unknown"
    assert call_access(None, execution, {}) == "unknown"


def test_a_reader_is_shown_only_what_it_could_run():
    assert listable_for_reader("read", {"kind": "http", "method": "GET"})
    assert not listable_for_reader("unknown", _RAW)
    assert not listable_for_reader("read", _RAW)
    assert not listable_for_reader("write", {"kind": "http", "method": "POST"})
    assert not listable_for_reader("unknown", {"kind": "mcp"})


def test_the_generated_passthrough_is_a_write_and_can_follow():
    raw = build_raw_passthrough("github", server_url="https://api.github.com")
    assert classify_operation_access("http", raw.execution) == "write"
    follow = raw.input_schema["properties"]["follow_redirects"]
    assert follow["type"] == "boolean" and follow["default"] is False


def test_a_new_operation_is_labelled_and_a_stored_one_keeps_its_label():
    catalog = ConnectorOperationEntity(
        id="crm:list",
        connector_id="crm",
        name="list",
        execution={"kind": "http", "method": "GET"},
    )
    assert catalog.access == "read"
    assert ResolvedOperation.from_catalog(catalog).access == "read"
    stored = ConnectorOperationEntity(
        id="crm:list",
        connector_id="crm",
        name="list",
        execution={"kind": "http", "method": "GET"},
        access="write",
    )
    assert stored.access == "write"
    install = InstallOperationEntity(
        id=uuid4(),
        auth_config_id=uuid4(),
        organization_id=uuid4(),
        name="lookup",
        execution={"kind": "mcp", "annotations": {"read_only_hint": True}},
    )
    assert install.access == "unknown"
    assert ResolvedOperation.from_install(install).access == "unknown"


def test_discovery_keeps_the_hints_a_tool_sends():
    annotations = mcp_types.ToolAnnotations(readOnlyHint=True)
    assert tool_hints(annotations) == {"read_only_hint": True}
    assert tool_hints({"destructiveHint": True, "readOnlyHint": False}) == {
        "read_only_hint": False,
        "destructive_hint": True,
    }
    # An absent hint is not False: the specification's default is "may write".
    assert tool_hints(mcp_types.ToolAnnotations(title="x")) == {}
    assert tool_hints(None) == {}
