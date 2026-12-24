"""A member's files and rows, kept out of a group that people outside the pod read.

In a group, a member's run reads pod files and table rows with that member's
authority -- that is what being a member means. ``display_resource`` then posted
them to the whole chat, and the chat may hold a client in a WhatsApp group, the
other company in a Slack Connect channel, or strangers a group was opened to.
Nothing asked whether they should see what the member can.

An answer in words waits for that member's OK there (``channels``'
``services/drafts``); a file or rows shown while the run works does not wait:
the contents are not posted. The chat gets a short note and the resource's link card, which
opens in Lemma and so only for people with access to the pod -- the member who
asked among them.

"Outside the pod" is what is known without reading history: Slack saying the
channel is shared with another organisation, and the pod's own record of the
group (shared outside, or opened to outsiders).
"""

from __future__ import annotations

from uuid import UUID

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.log.log import get_logger
from app.modules.agent.contracts.tools import (
    DisplayResourceRequest,
    DisplayResourceType,
)
from app.modules.agent_surfaces.domain.envelope import SurfaceEnvelope
from app.modules.agent_surfaces.domain.models import SurfaceDisplayRenderPlan
from app.modules.agent_surfaces.services.egress_delivery import SurfaceDelivery
from app.modules.agent_surfaces.services.surface_route_types import SurfaceEgressTarget
from app.modules.channels.contracts.places import confirms_answers_at

logger = get_logger(__name__)

#: The resources whose contents are read with the asking member's authority.
_MEMBER_DATA = frozenset({DisplayResourceType.FILE, DisplayResourceType.TABLE})

_WITHHELD_NOTE = (
    "People outside the pod are in this chat, so I haven't posted this here. "
    "It opens in Lemma for those who have access:"
)


def outsiders_would_see(
    target: SurfaceEgressTarget,
    request: DisplayResourceRequest,
) -> bool:
    """Whether showing this resource here would show a member's data to outsiders."""
    if (
        request.type not in _MEMBER_DATA
        or not target.is_group
        or target.surface.surface_type.is_email
    ):
        return False
    if target.event.metadata.get("is_ext_shared_channel"):
        return True
    group = target.source
    return group.shared_externally or group.welcomes_outsiders


async def answers_wait_here(
    uow: SqlAlchemyUnitOfWork, target: SurfaceEgressTarget
) -> bool:
    """Whether what a member's run says here waits for that member's OK: then
    nothing of it is posted while it works either."""
    if not target.is_group or target.audience.answers_outsiders:
        return False
    return await confirms_answers_at(uow, target.source)


async def withheld_here(
    uow: SqlAlchemyUnitOfWork,
    target: SurfaceEgressTarget,
    request: DisplayResourceRequest,
) -> bool:
    """Whether this resource's contents stay out of the chat."""
    if outsiders_would_see(target, request):
        return True
    return request.type in _MEMBER_DATA and await answers_wait_here(uow, target)


async def deliver_withheld(
    delivery: SurfaceDelivery,
    target: SurfaceEgressTarget,
    *,
    render_plan: SurfaceDisplayRenderPlan,
    metadata: dict[str, object],
    conversation_id: UUID,
) -> bool:
    """The note and the link card, in place of the resource's contents."""
    logger.info(
        "agent_surfaces.channel_exposure.resource_withheld",
        conversation_id=str(conversation_id),
        platform=target.surface.surface_type.value,
    )
    return await delivery.deliver_envelope(
        target,
        envelope=SurfaceEnvelope(text=_WITHHELD_NOTE, resources=[render_plan]),
        metadata=metadata,
        conversation_id=conversation_id,
    )
