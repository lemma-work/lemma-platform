"""``surface.line_retract``: one send of a deleted line, taken back.

Subscribed to ``ChannelDeliveryRetracted``. A JOB: it calls a platform. Runs
in turn with the sends to the same target, and again if the platform could not
be reached: deleting twice is deleting once.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel

from app.core.infrastructure.db.session import async_session_maker
from app.core.infrastructure.db.uow_factory import (
    SessionUnitOfWorkFactory,
    UnitOfWorkFactory,
)
from app.core.infrastructure.work import (
    JobContext,
    WorkClass,
    WorkMode,
    WorkRegistry,
    facts,
    registry as default_registry,
)
from app.modules.agent_surfaces.events.work_kinds import (
    SURFACE_LINE_RETRACT,
    channel_delivery_target_key,
    line_retract_key,
)
from app.modules.channels.contracts.facts import ChannelDeliveryRetracted


class LineRetractPayload(BaseModel):
    delivery_id: UUID


def make_line_retract(uow_factory: UnitOfWorkFactory | None = None):
    async def line_retract(ctx: JobContext, payload: LineRetractPayload) -> None:
        del ctx
        from app.modules.agent_surfaces.composition import build_retractions

        await build_retractions(
            uow_factory or SessionUnitOfWorkFactory(async_session_maker)
        ).retract(payload.delivery_id)

    return line_retract


def register_line_retract_work(
    registry: WorkRegistry, *, uow_factory: UnitOfWorkFactory | None = None
) -> None:
    registry.handler(
        kind=SURFACE_LINE_RETRACT,
        cls=WorkClass.DELIVERY,
        mode=WorkMode.JOB,
        payload=LineRetractPayload,
        concurrency=1,
    )(make_line_retract(uow_factory))


register_line_retract_work(default_registry)
facts.subscribe(
    ChannelDeliveryRetracted,
    kind=SURFACE_LINE_RETRACT,
    cls=WorkClass.DELIVERY,
    dedup=lambda fact: line_retract_key(fact.delivery_id),
    concurrency_key=lambda fact: channel_delivery_target_key(
        fact.target, fact.delivery_id
    ),
)
