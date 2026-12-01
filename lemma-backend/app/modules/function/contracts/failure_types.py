"""What kind of failure a function run's error is, for modules that only see the text.

A run stores one line of error for the person reading it, and nothing else.
Most failures are the function's own and are told apart by reading that line,
but one is not the function's at all: a run that waited for a free worker until
its deadline never started. Something that reacts to failures -- a schedule's
breaker -- must not count that against the target, so it needs the kind, not
the prose.

The line is written in exactly one place (``dispatch_failures``), from the
constant below, so recognising it here is a lookup rather than a guess. A
function's own exception renders as ``<TypeName>: <message>``, and a type name
cannot contain the space this prefix does, so user code cannot produce it.

Standard library only: a workflow or schedule handler imports this on its fast
path.
"""

from __future__ import annotations

#: The failure type of a run that never started because no worker was free.
#: Also the runtime's own name for it (``sandbox_runtime`` ``RuntimeOverloaded``).
CAPACITY_FAILURE = "RuntimeOverloaded"

#: What such a run's error says. ``dispatch_failures`` writes it; nothing else may.
CAPACITY_FAILURE_MESSAGE = (
    "Function never started: no function worker was free before the deadline. "
    "Nothing ran, so it is safe to retry."
)

_CAPACITY_PREFIX = CAPACITY_FAILURE_MESSAGE.split(":", 1)[0] + ":"


def failure_type_of(error: str | None) -> str | None:
    """``CAPACITY_FAILURE`` when ``error`` is a never-started run's, else ``None``.

    Matches on the prefix: a workflow keeps a step's error but collapses its
    whitespace and may truncate its tail.
    """
    if error is None:
        return None
    if " ".join(error.split()).startswith(_CAPACITY_PREFIX):
        return CAPACITY_FAILURE
    return None


__all__ = ["CAPACITY_FAILURE", "CAPACITY_FAILURE_MESSAGE", "failure_type_of"]
