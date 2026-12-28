"""A ceiling on what one tool result may put into the conversation.

Most tools already bound what they return. Six did not: `run_connector_operation`
and `describe_connector_operation` (which echoes whole input and output schemas,
including on a validation error), a sandboxed `function_<name>`'s output,
`query_subagents(mode="messages")` and `interact_subagent(action="await")` (which
carry a *child* run's transcript, its own large tool results included), and
`load_skill`, which returns an entire file.

An unbounded result is not a one-turn cost. It is persisted, replayed on every
later turn of the conversation, and counted against the model's window each time.
One oversized connector response can crowd a conversation out of its own context.

`pod_read_file` is the pattern being copied: a cap *and* a flag saying the cap
bit, so the model can tell a complete answer from a clipped one and go back for
the rest.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

#: Roughly 25k tokens: what one tool call may read, as Claude Code allows a
#: single file read or MCP result. The same figure caps `exec_command`'s stdout,
#: `pod_read_file` and `web_fetch`'s inline text. Declared here rather than in
#: workspace_cli because the connector and function toolsets use this module,
#: and reaching into workspace_cli would make an import cycle.
DEFAULT_TOOL_PAYLOAD_LIMIT = 100_000


def _describe(value: Any) -> str:
    """A stand-in for a value JSON cannot render, that is never its raw bytes."""
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<{len(value)} bytes>"
    for name in ("data", "content", "bytes", "payload", "blob", "raw"):
        attribute = getattr(value, name, None)
        if isinstance(attribute, (bytes, bytearray, memoryview)):
            return f"<{type(value).__name__}: {len(attribute)} bytes>"
    return str(value)


def _rendered_length(value: Any) -> int:
    if isinstance(value, str):
        return len(value)
    try:
        # Never `default=str` here: that is what renders a bytes payload as its
        # repr, so a value being measured *for being too large* gets measured at
        # several times its real size -- and this decides whether it is clipped.
        return len(json.dumps(value, default=_describe))
    except TypeError, ValueError:  # pragma: no cover - defensive
        return len(_describe(value))


def bounded_tool_payload(
    value: Any, *, limit: int = DEFAULT_TOOL_PAYLOAD_LIMIT, what: str = "result"
) -> Any:
    """`value`, or a marked stand-in when it is too large to carry.

    A structure is replaced rather than clipped: half a JSON document is not a
    smaller document, it is an unparseable one. Text keeps its head, which is
    where a schema, a document or a message thread introduces itself.
    """
    if _rendered_length(value) <= limit:
        return value

    if isinstance(value, str):
        return {
            "truncated": True,
            "note": (
                f"This {what} was {len(value)} characters and has been clipped to "
                f"{limit}. Narrow the request if you need the rest."
            ),
            "preview": value[:limit],
        }
    return {
        "truncated": True,
        "note": (
            f"This {what} was too large to include ("
            f"{_rendered_length(value)} characters, limit {limit}). Ask for a "
            "narrower slice of it -- fewer items, or one field at a time."
        ),
    }


def bounded_rows[RowT](
    rows: Sequence[RowT], *, limit: int = DEFAULT_TOOL_PAYLOAD_LIMIT
) -> tuple[list[RowT], int]:
    """The leading rows that fit in `limit` characters, and how many did not.

    A row cap alone does not bound a result: a thousand rows of a wide text or
    JSON column is megabytes, carried in the conversation from then on. Rows
    are kept whole and in order -- half a row is not a smaller row -- so the
    reader gets a true prefix of the result and a count of what is missing.
    A single row too large on its own is replaced by a marked stand-in rather
    than dropped silently.
    """
    kept: list[RowT] = []
    used = 2  # the enclosing brackets
    for row in rows:
        size = _rendered_length(row) + 1
        if used + size > limit:
            break
        kept.append(row)
        used += size
    if not kept and rows:
        kept.append(bounded_tool_payload(rows[0], limit=limit, what="row"))
    return kept, len(rows) - len(kept)


def bounded_tool_text(
    value: str, *, limit: int = DEFAULT_TOOL_PAYLOAD_LIMIT, what: str = "content"
) -> str:
    """A string bounded in place, for a field typed `str`.

    `bounded_tool_payload` swaps an oversized value for a marked dict, which a
    typed response field cannot hold. This keeps the head — where a document or
    a skill introduces itself — and says what it cut, in the text itself, since
    there is no sibling field to carry a flag.
    """
    if len(value) <= limit:
        return value
    return (
        f"{value[:limit]}\n\n[{len(value) - limit} more characters of this "
        f"{what} are not shown. Read it directly if you need the rest.]"
    )
