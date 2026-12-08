"""The call coordinated by an agent: a yes/no gate, then one coordinator agent.

The gate (``services/gate``) keeps the turns that are only conversation with
the voice, and its question stays a yes/no one on purpose: choosing which work
a turn belongs to is where a one-shot classifier went wrong, and the agent
behind it reads the whole call to make that choice.

Every other turn is a message in the call's conversation, so it steers the
coordinator's run when one is going and starts one when not. The coordinator
routes and does not do the work (``agent.domain.calls.coordinator_brief``),
and speaks through ``relay_to_voice``, which the call reads off its stream. A
lone short report reaches the person without it: the agent module delivers it
marked as said, and the call says it (``services/tasks.voiced``). So nothing a
task reports needs saying from here.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import Protocol
from uuid import UUID

from app.modules.calls.services.coordinator import Handled, Say, Turn, with_unsent
from app.modules.calls.services.gate import Route
from app.modules.calls.services.signals import TaskUpdate

#: ``(turn, recent lines, team status) -> route``: ``gate.route_turn`` bound to
#: the caller.
type Gate = Callable[[str, Sequence[str], str], Awaitable[Route]]


class CoordinatorTurns(Protocol):
    """Where the coordinator hears the call: ``CallAgents.send_turn``."""

    async def send_turn(self, content: str) -> None: ...


class AgentCoordinator:
    def __init__(self, *, team: CoordinatorTurns, gate: Gate) -> None:
        self._team = team
        self._gate = gate

    async def take(self, turn: Turn) -> Handled:
        if await self._gate(turn.text, turn.recent, turn.status) is Route.VOICE:
            return Handled.VOICE
        await self._team.send_turn(with_unsent(f"[caller] {turn.text}", turn.unsent))
        return Handled.PASSED_ON

    async def repair(self, text: str, *, owner: UUID | None) -> None:
        # The coordinator hears it whoever showed the item: it can pass the
        # fix to the sub-agent that drew it.
        del owner
        await self._team.send_turn(text)

    async def reported(
        self, update: TaskUpdate, *, label: str, status: str, recent: Sequence[str]
    ) -> Sequence[Say]:
        # The coordinator agent hears every report and relays what matters.
        del update, label, status, recent
        return ()
