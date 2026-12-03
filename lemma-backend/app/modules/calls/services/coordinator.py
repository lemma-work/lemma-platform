"""What stands between the call's voice and the work: the coordinator.

The voice only talks. Something has to decide what a finished caller turn
becomes -- nothing, or work for the team, and which work -- and what the team's
results become on the way back. That something is the coordinator, and a call
can be held with either of two:

- ``AgentCoordinator`` -- a cheap yes/no decision keeps chit-chat with the
  voice; every other turn goes to one coordinator agent, which reads the call,
  delegates to sub-agents and writes what the voice says
  (``services/agent_coordinator``).
- ``DecisionCoordinator`` -- no agent in the middle: a decision model routes
  each turn to an existing task or opens a new one, and decides whether each
  task's report is said, known or dropped (``services/decision_coordinator``).

Everything else is the session's and the same for both: the voice, the floor,
the canvas, the transcript, and the board of tasks the voice answers status
questions from.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, Protocol
from uuid import UUID

from app.modules.calls.domain.board import TaskView
from app.modules.calls.services.signals import TaskUpdate

type Urgency = Literal["context", "when_idle", "now"]


class Handled(StrEnum):
    """What a caller's turn became."""

    #: Nothing reached the team: the voice answers it.
    VOICE = "voice"
    #: The team has it; the voice may say it is being looked into.
    PASSED_ON = "passed_on"
    #: It is work, but which work it is about is unclear: the voice asks.
    CLARIFY = "clarify"


@dataclass(frozen=True, slots=True)
class Turn:
    #: What the caller just said, or typed.
    text: str
    #: The lines said before it, most recent last: what it is judged against.
    recent: Sequence[str]
    #: What was said since the team last heard from the call, sent with it.
    unsent: Sequence[str]
    #: The board's note: what the team is doing and has reported.
    status: str
    #: The board's tasks, oldest first, for a coordinator that routes to them.
    tasks: Sequence[TaskView] = ()


@dataclass(frozen=True, slots=True)
class Say:
    """Something for the voice, as a relay: known now, or said."""

    text: str
    urgency: Urgency


class Coordinator(Protocol):
    async def take(self, turn: Turn) -> Handled:
        """Decide what a finished turn becomes, and hand it on.

        Raises ``DomainError`` when the team refuses it for a reason saying it
        again will not change, and ``SQLAlchemyError``, ``OSError`` or
        ``TimeoutError`` when it did not reach the team this once.
        """
        ...

    async def repair(self, text: str, *, owner: UUID | None) -> None:
        """A canvas item could not be drawn: whoever showed it -- ``owner``,
        the conversation it was shown in, when known -- is told."""
        ...

    async def reported(
        self, update: TaskUpdate, *, label: str, status: str, recent: Sequence[str]
    ) -> Sequence[Say]:
        """A task finished or failed: what, if anything, the voice gets of it
        from the coordinator rather than from the team's own relays."""
        ...


def with_unsent(content: str, unsent: Sequence[str]) -> str:
    """A turn as the team reads it: with what was said that it never heard,
    labelled for what it is -- not "already handled", which marked a misrouted
    request done."""
    if not unsent:
        return content
    return (
        content
        + "\n\nSaid on the call since your last turn (not sent to you):\n"
        + "\n".join(unsent)
    )
