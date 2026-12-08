"""The call's worker conversations, for a call coordinated by decisions."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from uuid import UUID

from app.modules.agent.contracts.calls import open_call_worker, speak_into_worker
from app.modules.calls.services.caller import Party, as_caller

#: ``(conversation, label)``: follow it, returning once subscribed
#: (``CallAgents.watch_task``).
type Watch = Callable[[UUID, str], Awaitable[None]]


class CallWorkers:
    def __init__(self, *, call_id: UUID, party: Party, watch: Watch) -> None:
        self._call_id = call_id
        self._party = party
        self._watch = watch

    async def open_task(self, label: str) -> UUID:
        async with as_caller(self._party) as scope:
            conversation_id = await open_call_worker(
                scope.uow,
                call_id=self._call_id,
                user_id=self._party.user_id,
                pod_id=self._party.pod_id,
            )
        # Committed, then followed, then given its request: not a frame of
        # its first run goes unheard.
        await self._watch(conversation_id, label)
        return conversation_id

    async def give(self, conversation_id: UUID, content: str) -> None:
        async with as_caller(self._party) as scope:
            await speak_into_worker(
                scope.uow,
                call_id=self._call_id,
                conversation_id=conversation_id,
                user_id=self._party.user_id,
                pod_id=self._party.pod_id,
                content=content,
            )
