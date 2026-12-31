"""A person's work was handed over: their team schedules go with it.

Subscribed to the pod's ``MemberWorkHandedOver``. A FAST item: main-database
statements only (``services/handover``).
"""

from __future__ import annotations

from app.core.infrastructure.work import (
    FastContext,
    WorkClass,
    WorkMode,
    WorkRegistry,
    facts,
    registry as default_registry,
)
from app.modules.pod.contracts.lifecycle import MemberWorkHandedOver
from app.modules.pod.contracts.members import pod_member_id

SCHEDULE_WORK_HANDED_OVER = "schedule.work_handed_over"


async def run_schedules_handed_over(
    ctx: FastContext, payload: MemberWorkHandedOver
) -> None:
    from app.modules.schedule.services.handover import hand_over_schedules

    # Gone since: nobody to hand them to.
    if await pod_member_id(ctx.uow, payload.pod_id, payload.to_user_id) is None:
        return
    await hand_over_schedules(
        ctx.uow,
        pod_id=payload.pod_id,
        from_user_id=payload.from_user_id,
        to_user_id=payload.to_user_id,
    )


def register_schedule_handover_work(registry: WorkRegistry) -> None:
    registry.handler(
        kind=SCHEDULE_WORK_HANDED_OVER,
        cls=WorkClass.EVENTS,
        mode=WorkMode.FAST,
        payload=MemberWorkHandedOver,
    )(run_schedules_handed_over)


register_schedule_handover_work(default_registry)
facts.subscribe(
    MemberWorkHandedOver,
    kind=SCHEDULE_WORK_HANDED_OVER,
    cls=WorkClass.EVENTS,
    dedup=lambda fact: (
        f"schedule-handover:{fact.pod_id}:{fact.from_user_id}:{fact.to_user_id}"
    ),
)
