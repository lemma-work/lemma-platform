"""Whether an operation only reads, and so what a caller needs to run it.

``connector.read`` lets a workload run the operations of a pod connector that
change nothing upstream; ``connector.use`` (which implies it) runs all of them.
That split is only as good as the label on each operation, so the label is
conservative: an operation is ``read`` only when its own description says so
-- an HTTP method that cannot change anything, an MCP tool that declares
itself read-only, a SQL connector whose executor refuses anything but a
SELECT -- or when the catalog curates it (``execution["access"]``). Everything
else is ``write`` when it plainly writes and ``unknown`` when nothing says,
and both need ``connector.use``: an unlabelled operation fails closed.

The raw passthrough (``<connector>_http_request``) is stored ``unknown`` and
decided per call, from the method in its payload.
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
    """The generic ``<connector>_http_request`` operation, whose method is the
    caller's and so whose access is decided per call. A raw operation that
    fixes its own method (GitHub's GraphQL endpoint) is labelled by it."""
    if not execution or _text(execution.get("mode")) != "raw":
        return False
    return not _text(execution.get("method"))


def _mcp_access(execution: Mapping[str, object]) -> OperationAccess:
    """An MCP tool's own annotations, as discovery stored them. A tool that
    says nothing is ``unknown``: the hints are optional and, absent, the MCP
    specification says to assume the tool may write."""
    hints = execution.get("annotations")
    if not isinstance(hints, Mapping):
        return UNKNOWN
    if hints.get("destructive_hint") is True:
        return WRITE
    if hints.get("read_only_hint") is True:
        return READ
    return WRITE if "read_only_hint" in hints else UNKNOWN


def classify_operation_access(
    kind: str | None, execution: Mapping[str, object] | None
) -> OperationAccess:
    """The label an operation is stored with, from its kind and descriptor."""
    if not execution:
        return UNKNOWN
    curated = _text(execution.get("access")).lower()
    if curated in (READ, WRITE):
        return cast(OperationAccess, curated)
    effective_kind = _text(kind) or _text(execution.get("kind"))
    if effective_kind == "http":
        if is_raw_passthrough(execution):
            return UNKNOWN
        method = _text(execution.get("method")).upper()
        if not method:
            return UNKNOWN
        return READ if method in SAFE_HTTP_METHODS else WRITE
    if effective_kind == "mcp":
        return _mcp_access(execution)
    if effective_kind == "sql":
        # The SQL executor runs nothing but a parsed, single SELECT.
        return READ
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


def call_access(
    stored: str | None,
    execution: Mapping[str, object] | None,
    payload: Mapping[str, object] | None,
) -> OperationAccess:
    """What one call does: the stored label, or for the raw passthrough the
    method this call names. A stored value nobody recognises is ``unknown``."""
    if is_raw_passthrough(execution):
        method = _text((payload or {}).get("method")).upper()
        return READ if method in SAFE_HTTP_METHODS else WRITE
    if stored in OPERATION_ACCESS_VALUES:
        return cast(OperationAccess, stored)
    return UNKNOWN


def listable_for_reader(
    stored: str | None, execution: Mapping[str, object] | None
) -> bool:
    """Whether a caller holding only ``connector.read`` is shown the
    operation: the ones it could run, and the raw passthrough for its GETs."""
    return stored == READ or is_raw_passthrough(execution)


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
