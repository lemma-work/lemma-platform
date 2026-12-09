"""What a call session is given and what it reports: its socket, the lease it
holds the call by, its limits, and what it carried."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class CallSocket(Protocol):
    async def send_bytes(self, data: bytes) -> None: ...

    async def send_text(self, data: str) -> None: ...

    async def receive_message(self) -> bytes | str | None:
        """The next frame, or None once the caller has gone."""
        ...


class Holding(Protocol):
    """Whether this connection still holds the call (``lease.CallLease``)."""

    async def still_held(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class CallLimits:
    #: What is left of the call's time, over all its connections.
    max_seconds: float
    quiet_window_ms: int


@dataclass(slots=True)
class CallStats:
    """What a call carried, for the log line that says how it ended: a call
    that "stopped answering" reads differently with no audio arriving than
    with audio and no turns heard."""

    audio_in_bytes: int = 0
    caller_turns: int = 0
    voice_lines: int = 0


__all__ = ["CallLimits", "CallSocket", "CallStats", "Holding"]
