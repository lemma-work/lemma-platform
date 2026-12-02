"""Whether an operation only reads, and so what a caller needs to run it.

``connector.read`` lets a workload run the operations of a pod connector that
change nothing upstream; ``connector.use`` (which implies it) runs all of them.
That split is only as good as the label on each operation, so the label is
conservative: an operation is ``read`` only when it is fixed -- a curated
operation whose path and method the caller cannot change -- and that fixed
shape cannot write: an OpenAPI operation with a safe HTTP method, a SQL
operation whose statement is built in (``list_tables``, ``describe_table``),
or one the catalog curates (``execution["access"]``). Everything else is
``write`` when it plainly can write and ``unknown`` when nothing says, and
both need ``connector.use``: an unlabelled operation fails closed.

Never ``read``, whatever else says so:

* the raw passthrough (``<connector>_http_request``, any ``mode: raw``): the
  caller names the path, query, headers and body, and an RPC-style API such
  as Slack's writes on a ``GET``;
* a free-form SQL ``query``: the read-only transaction and the single-SELECT
  parse stop a statement, not a function it calls (``pg_terminate_backend``,
  ``dblink_exec``);
* an MCP tool by its own ``readOnlyHint`` -- the specification calls the hints
  untrusted unless the server is, and the server is somebody else's. A
  ``destructiveHint`` or ``readOnlyHint: false`` still marks it ``write``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal, cast

#: What an operation is labelled.
OperationAccess = Literal["read", "write", "unknown"]

#: What a caller asks to be allowed: an operation that only reads, or any.
ConnectorAccess = Literal["read", "write"]

READ: OperationAccess = "read"
WRITE: OperationAccess = "write"
UNKNOWN: OperationAccess = "unknown"

OPERATION_ACCESS_VALUES: tuple[OperationAccess, ...] = (READ, WRITE, UNKNOWN)

#: Methods RFC 9110 calls safe: a request with one changes nothing.
SAFE_HTTP_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def is_raw_passthrough(execution: Mapping[str, object] | None) -> bool:
    """A raw operation: the caller names the request's path, query, headers
    and body, so nothing about it is fixed enough to call a read."""
    return bool(execution) and _text((execution or {}).get("mode")) == "raw"


#: SQL operations whose statement is built in and only reads the catalog.
_FIXED_SQL_READS = frozenset({"list_tables", "describe_table"})


def _mcp_access(execution: Mapping[str, object]) -> OperationAccess:
    """An MCP tool's own annotations, as discovery stored them: enough to call
    a tool ``write``, never to call it ``read`` (the hints are the server's
    word, and the specification says not to trust them)."""
    hints = execution.get("annotations")
    if not isinstance(hints, Mapping):
        return UNKNOWN
    if hints.get("destructive_hint") is True or hints.get("read_only_hint") is False:
        return WRITE
    return UNKNOWN


def classify_operation_access(
    kind: str | None, execution: Mapping[str, object] | None
) -> OperationAccess:
    """The label an operation is stored with, from its kind and descriptor."""
    if not execution:
        return UNKNOWN
    if is_raw_passthrough(execution):
        # Before the curated label: no catalog entry can make a request the
        # caller shapes into a fixed one.
        return WRITE
    curated = _text(execution.get("access")).lower()
    if curated in (READ, WRITE):
        return cast(OperationAccess, curated)
    effective_kind = _text(kind) or _text(execution.get("kind"))
    if effective_kind == "http":
        method = _text(execution.get("method")).upper()
        if not method:
            return UNKNOWN
        return READ if method in SAFE_HTTP_METHODS else WRITE
    if effective_kind == "mcp":
        return _mcp_access(execution)
    if effective_kind == "sql":
        return READ if _text(execution.get("op")) in _FIXED_SQL_READS else WRITE
    return UNKNOWN


def with_access_label(data: object) -> object:
    """Entity input with ``access`` filled in from what it describes, when the
    writer gave none. A row read back carries its own and is left alone."""
    if not isinstance(data, Mapping) or "access" in data:
        return data
    kind = data.get("kind")
    execution = data.get("execution")
    return {
        **data,
        "access": classify_operation_access(
            _text(getattr(kind, "value", kind)) or None,
            execution if isinstance(execution, Mapping) else None,
        ),
    }


def _never_read(execution: Mapping[str, object] | None) -> bool:
    """A descriptor no stored label can make a read: what
    ``classify_operation_access`` refuses to call one, asked again per call
    so a label stored under an older rule cannot widen ``connector.read``."""
    if not execution:
        return False
    if is_raw_passthrough(execution):
        return True
    if _text(execution.get("access")).lower() == READ:
        return False
    kind = _text(execution.get("kind"))
    if kind == "mcp":
        return True
    return kind == "sql" and _text(execution.get("op")) not in _FIXED_SQL_READS


def call_access(
    stored: str | None,
    execution: Mapping[str, object] | None,
    payload: Mapping[str, object] | None,
) -> OperationAccess:
    """What one call does: the stored label, unless the descriptor is one that
    is never a read. ``payload`` is not consulted: a call's own method or
    headers never make it a read. A stored value nobody recognises is
    ``unknown``."""
    del payload
    if is_raw_passthrough(execution):
        return WRITE
    if stored not in OPERATION_ACCESS_VALUES:
        return UNKNOWN
    if stored == READ and _never_read(execution):
        return UNKNOWN
    return cast(OperationAccess, stored)


def listable_for_reader(
    stored: str | None, execution: Mapping[str, object] | None
) -> bool:
    """Whether a caller holding only ``connector.read`` is shown the
    operation: exactly the ones it could run."""
    return call_access(stored, execution, None) == READ


__all__ = [
    "OPERATION_ACCESS_VALUES",
    "READ",
    "SAFE_HTTP_METHODS",
    "UNKNOWN",
    "WRITE",
    "ConnectorAccess",
    "OperationAccess",
    "call_access",
    "classify_operation_access",
    "is_raw_passthrough",
    "listable_for_reader",
    "with_access_label",
]
