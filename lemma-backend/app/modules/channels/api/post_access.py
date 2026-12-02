"""Who may post a line in a channel: a member, or software granted that channel.

Posting asks ``channel.post`` on the channel itself. A member holds it through
``channel.write`` (``IMPLIED_PERMISSIONS``), pod-wide, so nothing changes for
people. A named agent or function cannot hold ``channel.write`` -- it reaches
every member and every group -- but it can be granted ``channel.post`` on one
group channel (``resource_type`` ``channel``, ``resource_name`` the channel's
id). The authorizer then asks both halves: the grant, and that the person it
runs as could post there themselves.

What software posts is said by an agent for that person, never as them: a
named agent by itself, a function by the pod's agent. It counts against the
same per-minute budget as a notice (``contracts.post_rate``).

A person-less run -- a function serving a contact or an anonymous form -- has
nobody to bound the post or to say it for, so it may not post: its token does
not reach channel routes (``function_run.allows_path``), and this refuses it
again rather than trusting that it cannot.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import Request

from app.core.authorization.actor import WorkloadKind
from app.core.authorization.context import (
    Context,
    ResourceRef,
    ResourceType,
    ResourceVisibility,
)
from app.core.authorization.delegation import effective_agent_id
from app.core.authorization.function_run import NOBODY_USER_ID
from app.modules.channels.api.access import forbidden, missing
from app.modules.channels.contracts.post_rate import within_notice_rate
from app.modules.channels.domain.entities import Channel, ChannelKind


def channel_resource(pod_id: UUID, channel_id: UUID) -> ResourceRef:
    """The channel as the authorizer sees it: a pod resource every member's
    role reaches. Who may *see* it is ``api.access.visible``'s rule, asked
    after; this only decides who may post where they can see."""
    return ResourceRef(
        resource_type=ResourceType.CHANNEL,
        resource_id=channel_id,
        pod_id=pod_id,
        visibility=ResourceVisibility.POD,
    )


async def channel_from_path(request: Request) -> ResourceRef:
    try:
        pod_id = UUID(str(request.path_params["pod_id"]))
        channel_id = UUID(str(request.path_params["channel_id"]))
    except KeyError, ValueError:
        raise missing() from None
    return channel_resource(pod_id, channel_id)


async def software_poster(ctx: Context, channel: Channel) -> UUID | None:
    """The agent a post is said by, when software makes it; ``None`` for a
    member (or the pod's assistant acting as them), who posts as themselves.

    Raises 403 for a person-less run or a channel that is not a group, and
    429 past the per-minute budget.
    """
    workload = ctx.workload
    if workload is None:
        return None
    person = ctx.user_id
    if person is None or person == NOBODY_USER_ID or workload.for_user_id is None:
        raise forbidden(
            "Only software running for a member of this pod may post in a channel."
        )
    if channel.kind is not ChannelKind.GROUP:
        raise forbidden(
            "A channel.post grant reaches a group channel. To tell the person "
            "this runs for something, use their own channel (notices/me)."
        )
    await within_notice_rate(channel.pod_id, person)
    if workload.kind is WorkloadKind.AGENT:
        return workload.workload_id
    return effective_agent_id(None, pod_id=channel.pod_id)


__all__ = ["channel_from_path", "channel_resource", "software_poster"]
