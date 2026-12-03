"""Reading back what a conversation's stream missed while it was down.

A stream is live only: a frame published while the call was not subscribed is
gone. What matters of it is in the store -- the relays the coordinator sent,
the reports the call was to say itself, and the canvas -- so a stream that comes
back reads those since it dropped, and the call says only what it did not hear.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from app.modules.agent.contracts.calls import CanvasItem, call_canvas, relays_since
from app.modules.calls.services.caller import Party, as_caller
from app.modules.calls.services.signals import AgentSignal, Relay, Shown

#: ``(tool_call_id, text, urgency, agent_run_id)``: a relay as the store has it.
type StoredRelay = tuple[str, str, str, str | None]


async def read_back(
    party: Party,
    call_id: UUID,
    conversation_id: UUID,
    since: datetime,
    heard: frozenset[str],
) -> tuple[list[StoredRelay], list[CanvasItem]]:
    """The relays (only the call's own conversation sends them) and the canvas."""
    async with as_caller(party) as scope:
        relays = (
            await relays_since(scope.uow, call_id, since, heard=heard)
            if conversation_id == call_id
            else []
        )
        canvas = await call_canvas(scope.uow, call_id)
    return relays, canvas


def resent(
    relays: list[StoredRelay], canvas: list[CanvasItem], heard: set[str]
) -> list[AgentSignal]:
    """What a catch-up says: each relay not ``heard`` (added to it), late
    already so said at the next pause and never cutting in; and the canvas,
    whose items the session puts up once."""
    signals: list[AgentSignal] = []
    for tool_call_id, text, urgency, _run in relays:
        if tool_call_id in heard:
            continue
        heard.add(tool_call_id)
        signals.append(
            Relay(text=text, urgency="context" if urgency == "context" else "when_idle")
        )
    signals.extend(
        Shown(
            conversation_id=item.conversation_id,
            tool_call_id=item.tool_call_id,
            tool_name=item.tool_name,
            args=item.args,
            result=item.result,
        )
        for item in canvas
    )
    return signals
