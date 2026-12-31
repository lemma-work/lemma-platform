"""A person's work was handed over: the customers they answer go with it.

Subscribed to the pod's ``MemberWorkHandedOver``. Only to somebody who may read
contacts at all; otherwise the chats stay as they are. Questions waiting on the
person stay theirs: each was put to them. A FAST item: main-database statements
only.
"""

from __future__ import annotations

from app.core.authorization.permissions import Permissions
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
from app.modules.channels.infrastructure.cases import CaseRepository
from app.modules.pod.contracts.lifecycle import MemberWorkHandedOver
from app.modules.pod.contracts.members import pod_member_holds

CHANNELS_WORK_HANDED_OVER = "channels.work_handed_over"


async def cases_handed_over(ctx: FastContext, payload: MemberWorkHandedOver) -> None:
    if not await pod_member_holds(
        ctx.uow, payload.pod_id, payload.to_user_id, Permissions.CONTACT_READ
    ):
        return
    cases = CaseRepository(ctx.uow.session)
    for channel_id in await cases.assigned_to(
        pod_id=payload.pod_id, user_id=payload.from_user_id
    ):
        await cases.assign(channel_id, payload.to_user_id)


def register_channels_handover_work(registry: WorkRegistry) -> None:
    registry.handler(
        kind=CHANNELS_WORK_HANDED_OVER,
        cls=WorkClass.EVENTS,
        mode=WorkMode.FAST,
        payload=MemberWorkHandedOver,
    )(cases_handed_over)


register_channels_handover_work(default_registry)
facts.subscribe(
    MemberWorkHandedOver,
    kind=CHANNELS_WORK_HANDED_OVER,
    cls=WorkClass.EVENTS,
    dedup=lambda fact: (
        f"channels-handover:{fact.pod_id}:{fact.from_user_id}:{fact.to_user_id}"
    ),
)
