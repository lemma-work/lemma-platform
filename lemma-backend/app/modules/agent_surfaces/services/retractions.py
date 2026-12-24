"""Deleting, on its platform, a line that was deleted in Lemma.

A line's send outlives it: the words are gone here and still in the group.
Each send that put something at a place is taken back there -- every message
a long line went as -- where the platform lets a bot delete its own
(``MessageRetractor``: Slack, Teams, Telegram). Elsewhere, and where the
platform refuses, the send says the copy may still be there, so nobody
believes it is gone.

Not taken back: files sent beside an answer, which are messages of their own
whose ids no send keeps.
"""

from __future__ import annotations

from uuid import UUID

from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.core.log.log import get_logger
from app.modules.agent_surfaces.domain.adapter_port import message_retractor
from app.modules.agent_surfaces.platforms.common import platform_transport_errors
from app.modules.agent_surfaces.platforms.delivery import track_sends
from app.modules.agent_surfaces.platforms.platform_capabilities import (
    PLATFORM_CAPABILITIES,
)
from app.modules.agent_surfaces.services.run_answer_sends import EgressFor
from app.modules.agent_surfaces.services.surface_route_types import SurfaceEgressTarget
from app.modules.channels.contracts import Delivery, source_by_id
from app.modules.channels.contracts.deliveries import (
    delivery_by_id,
    delivery_taken_back,
)
from app.modules.channels.contracts.lines import line_by_id
from app.modules.channels.contracts.places import conversation_at

logger = get_logger(__name__)

TAKEN_BACK = "Deleted there too."


def still_there(platform: str | None) -> str:
    """What a member reads when the copy could not be deleted."""
    known = PLATFORM_CAPABILITIES.get(platform or "")
    where = known.display_name if known is not None else "the other side"
    return f"Deleted here. The copy sent to {where} may still be there."


class Retractions:
    def __init__(self, uow_factory: UnitOfWorkFactory, *, egress_for: EgressFor):
        self.uow_factory = uow_factory
        self.egress_for = egress_for

    async def retract(self, delivery_id: UUID) -> None:
        """Take one send back, and say on it what became of that. Raises after
        recording it when the platform may do better shortly: deleting is safe
        to repeat, so the item is tried again."""
        async with self.uow_factory() as uow:
            delivery = await delivery_by_id(uow, delivery_id)
            target = await self._where(uow, delivery) if delivery is not None else None
            await uow.commit()
        if delivery is None:
            return
        again: BaseException | None = None
        gone = False
        with track_sends() as sends:
            try:
                gone = await self._delete(delivery, target)
            except platform_transport_errors() as exc:
                logger.warning(
                    "agent_surfaces.retractions.delete_failed.degraded",
                    delivery_id=str(delivery_id),
                    platform=delivery.platform,
                    exc_info=True,
                )
                if sends.gave_up_transient or sends.ambiguous:
                    again = exc
        async with self.uow_factory() as uow:
            await delivery_taken_back(
                uow,
                delivery_id,
                reason=TAKEN_BACK if gone else still_there(delivery.platform),
            )
            await uow.commit()
        if again is not None:
            raise again

    async def _where(self, uow, delivery: Delivery) -> SurfaceEgressTarget | None:
        """The place it went to, and the bot to delete it with."""
        if delivery.source_id is None:
            return None
        source = await source_by_id(uow, delivery.source_id)
        line = await line_by_id(uow, delivery.message_id)
        if source is None or line is None:
            return None
        conversation_id = line.conversation_id or await conversation_at(uow, source.id)
        if conversation_id is None:
            return None
        return await self.egress_for(uow).delivery.resolve_egress_target(
            conversation_id, at=source
        )

    @staticmethod
    async def _delete(delivery: Delivery, target: SurfaceEgressTarget | None) -> bool:
        ids = delivery.platform_message_ids
        retractor = message_retractor(target.adapter) if target is not None else None
        if target is None or retractor is None or not ids:
            return False
        for message_id in ids:
            await retractor.delete_sent_message(
                credentials=target.credentials,
                event=target.event,
                message_id=message_id,
            )
        return True


__all__ = ["TAKEN_BACK", "Retractions", "still_there"]
