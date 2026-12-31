"""A member left the pod: what they had turned on there ends with them.

Subscribed to the pod's ``PodMemberRemoved``. Their enrolments in the pod's
``PER_MEMBER`` schedules are deleted, so somebody who comes back is asked
again rather than having them resume. A start that finds its person gone still
ends that one enrolment itself (``services/target_start.py``), for a run that
comes up first. What a webhook one listened with is dropped by an item of its
own (``events/member_trigger_work.py``). A FAST item: main-database statements only.
"""

from __future__ import annotations

from app.core.infrastructure.work import (
    FastContext,
    WorkClass,
    WorkMode,
    WorkRegistry,
    facts,
)
from app.core.infrastructure.work import (
    registry as default_registry,
)
from app.modules.pod.contracts.lifecycle import PodMemberRemoved

SCHEDULE_MEMBER_LEFT = "schedule.member_left"


async def member_left(ctx: FastContext, payload: PodMemberRemoved) -> None:
    from app.modules.schedule.repositories.enrolment_repository import (
        EnrolmentRepository,
    )
    from app.modules.schedule.services.member_triggers import drop_ended

    # The item was written with the removal, so its time is when they left:
    # back in the pod before this ran, what they turned on since is kept.
    ended = await EnrolmentRepository(ctx.uow).end_all_in_pod(
        payload.pod_id, payload.user_id, turned_on_before=ctx.item.created_at
    )
    await drop_ended(ctx.uow, ended, work=ctx.work)


def register_member_left_work(registry: WorkRegistry) -> None:
    registry.handler(
        kind=SCHEDULE_MEMBER_LEFT,
        cls=WorkClass.EVENTS,
        mode=WorkMode.FAST,
        payload=PodMemberRemoved,
    )(member_left)


register_member_left_work(default_registry)
# No dedup key: two removals with a return between them are two times to end
# at, and the later one must not be folded into the earlier.
facts.subscribe(PodMemberRemoved, kind=SCHEDULE_MEMBER_LEFT, cls=WorkClass.EVENTS)
