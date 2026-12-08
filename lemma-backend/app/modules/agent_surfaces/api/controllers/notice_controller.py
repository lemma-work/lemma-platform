"""A member telling another member something: a line in their own channel.

A member cannot write in another member's own channel, so this is how a page
in Lemma -- a doc comment that names somebody, say -- tells them: a line from
the pod's agent, said on the writer's behalf, in the recipient's channel. It
is pushed to them like any line of theirs (``services.channel_deliveries``).

A member sends at most ``NOTICES_PER_MINUTE`` a minute in a pod: a page that
loops, or a script, cannot flood a colleague's channel and phone. The budget
(``channels.contracts.post_rate``) is shared with a granted workload's posts in
a group channel.

``/members/me/notices`` is the same line to the caller themselves: the one
way a named function or agent tells the person it runs as something -- a
morning note, a brief the evening before. It takes ``channel.notify_self``,
which such a workload can be granted on the pod, where ``channel.write`` (to
anybody) cannot. It has no recipient to name: the line goes to whoever the
request acts for, so a grant of it reaches that person and nobody else.

``/members/{member}/notices`` takes ``channel.notify_member``. A member holds
it with ``channel.write``; a named function or agent can be granted it on the
pod to tell any one member something -- a line at a time, said by an agent for
the person it runs as, against that person's budget and a smaller one of the
workload's own (``WORKLOAD_NOTICES_PER_MINUTE``). Whoever it was said for can
read back where it went (``GET .../notices/{message_id}``).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Path, status
from pydantic import AfterValidator, BaseModel, Field

from app.core.api.dependencies import UoWDep
from app.core.authorization.actor import WorkloadKind
from app.core.authorization.context import Context
from app.core.authorization.dependencies import PodContextDep, require_action
from app.core.authorization.function_run import NOBODY_USER_ID
from app.core.authorization.permissions import Permissions
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.agent_surfaces.composition import build_direct_messages
from app.modules.agent_surfaces.domain.errors import AgentSurfaceValidationError
from app.modules.agent_surfaces.services.direct_messages import DirectMessage
from app.modules.channels.contracts import (
    ChannelKind,
    ChannelMessage,
    channel_by_id,
    keyed_client_id,
)
from app.modules.channels.contracts.deliveries import deliveries_of
from app.modules.channels.contracts.lines import line_by_id
from app.modules.channels.contracts.post_rate import (
    NOTICES_PER_MINUTE,
    within_notice_rate as _within_rate,
)

router = APIRouter(prefix="/pods/{pod_id}/members", tags=["Agent Surfaces"])

__all__ = ["NOTICES_PER_MINUTE", "router"]


def _no_nul(value: str) -> str:
    """Stored as Postgres text, which cannot hold a NUL character."""
    if "\x00" in value:
        raise ValueError("Text cannot contain a NUL character")
    return value


class NoticeRequest(BaseModel):
    text: Annotated[str, AfterValidator(_no_nul)] = Field(min_length=1, max_length=4000)


class NoticeDeliveryResponse(BaseModel):
    """One push of the notice to the member, outside Lemma."""

    id: UUID
    platform: str | None = None
    status: str = Field(
        description="PENDING, SENT, FAILED (to be tried again), SKIPPED or DEAD."
    )


class NoticeResponse(BaseModel):
    message_id: UUID
    channel_id: UUID
    deliveries: list[NoticeDeliveryResponse] = Field(
        default_factory=list,
        description=(
            "Where the line has gone outside Lemma so far. A push may be "
            "planned after the line is written; read the notice back "
            "(`GET .../notices/{message_id}`) to follow it."
        ),
    )
    remaining_this_minute: int | None = Field(
        default=None,
        description=(
            "How many more notices the caller may send this minute. Absent on "
            "a read, or when it could not be counted."
        ),
    )


MemberRef = Annotated[
    str,
    Path(
        min_length=1,
        max_length=320,
        description="The member to tell: a pod member id, user id, or email address.",
    ),
]


def _person(ctx: Context) -> UUID:
    """The member the request acts for; 403 for a run acting for nobody."""
    person = ctx.user_id
    if person is None or person == NOBODY_USER_ID:
        # A run for a contact or an anonymous form has nobody to tell or to
        # speak for; its token never reaches here (`function_run.allows_path`),
        # and this says so again rather than trusting that it cannot.
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Only a request acting for a member of this pod has someone to tell.",
        )
    return person


def _speaking_agent(ctx: Context) -> UUID | None:
    """An agent says it as itself; a function, or a member, as the pod's agent."""
    workload = ctx.workload
    if workload is not None and workload.kind is WorkloadKind.AGENT:
        return workload.workload_id
    return None


async def _response(
    uow: SqlAlchemyUnitOfWork, line: ChannelMessage, *, remaining: int | None = None
) -> NoticeResponse:
    return NoticeResponse(
        message_id=line.id,
        channel_id=line.channel_id,
        deliveries=[
            NoticeDeliveryResponse(
                id=delivery.id, platform=delivery.platform, status=delivery.status
            )
            for delivery in await deliveries_of(uow, [line.id])
        ],
        remaining_this_minute=remaining,
    )


async def _send(uow: SqlAlchemyUnitOfWork, message: DirectMessage) -> ChannelMessage:
    try:
        return await build_direct_messages(uow).send(message)
    except AgentSurfaceValidationError as refused:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, detail=refused.message
        ) from refused


# Before `/{member}/notices`, which would otherwise take "me" as a member to
# look up -- and ask for `channel.notify_member`, which this grant is not.
@router.post(
    "/me/notices",
    operation_id="agent.notice.send_self",
    response_model=NoticeResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[require_action(Permissions.CHANNEL_NOTIFY_SELF)],
    responses={
        403: {"description": "The request acts for nobody in this pod."},
        404: {"description": "The person it acts for is not in this pod."},
        429: {"description": "Too many notices this minute; see Retry-After."},
    },
)
async def send_self_notice(
    pod_id: UUID,
    body: NoticeRequest,
    ctx: PodContextDep,
    uow: UoWDep,
    idempotency_key: str | None = Header(
        default=None, alias="Idempotency-Key", min_length=1, max_length=255
    ),
) -> NoticeResponse:
    """Tell the person this request acts for something, in their own channel:
    a function or agent writing to the person it runs as, or a member writing
    a note to themselves. There is no recipient to name. A workload needs
    `channel.notify_self` granted on the pod (`resource_type` `pod`,
    `resource_name` `/`); a member holds it with `channel.write`. Idempotency
    and the per-minute cap are the same as for a notice to another member."""
    person = _person(ctx)
    remaining = await _within_rate(pod_id, person)
    messages = build_direct_messages(uow)
    # Asked of the person's own user id, not through the "member id, user id
    # or email" resolver: there is nothing here to resolve.
    if await messages.membership.get_pod_member_id(person, pod_id) is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail="The person this acts for is not a member of this pod.",
        )
    line = await _send(
        uow,
        DirectMessage(
            pod_id=pod_id,
            recipient_user_id=person,
            text=body.text,
            actor_user_id=person,
            actor_agent_id=_speaking_agent(ctx),
            key=keyed_client_id(idempotency_key, user_id=person),
        ),
    )
    response = await _response(uow, line, remaining=remaining)
    await uow.commit()
    return response


@router.post(
    "/{member}/notices",
    operation_id="agent.notice.send",
    response_model=NoticeResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[require_action(Permissions.CHANNEL_NOTIFY_MEMBER)],
    responses={
        403: {"description": "The request acts for nobody in this pod."},
        404: {"description": "Nobody in this pod is that member."},
        429: {"description": "Too many notices this minute; see Retry-After."},
    },
)
async def send_notice(
    pod_id: UUID,
    member: MemberRef,
    body: NoticeRequest,
    ctx: PodContextDep,
    uow: UoWDep,
    idempotency_key: str | None = Header(
        default=None, alias="Idempotency-Key", min_length=1, max_length=255
    ),
) -> NoticeResponse:
    """Tell another member of the pod something, in their own channel. A
    member holds `channel.notify_member` with `channel.write`; a function or
    agent needs it granted on the pod (`resource_type` `pod`, `resource_name`
    `/`), and says the line as an agent for the person it runs as. The same
    `Idempotency-Key` from the same person is the same notice; sent with other
    text, it is refused (422). At most `NOTICES_PER_MINUTE` a minute for the
    person, and fewer for one function or agent, whoever it runs for (429,
    with Retry-After)."""
    person = _person(ctx)
    workload = ctx.workload
    remaining = await _within_rate(
        pod_id, person, workload_id=workload.workload_id if workload else None
    )
    recipient = await build_direct_messages(uow).membership.resolve_pod_recipient(
        pod_id=pod_id, reference=member
    )
    if recipient is None:
        # 404, not 422: from the caller's side, nobody in this pod and somebody
        # outside it are the same fact.
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, detail="No pod member matches that."
        )
    line = await _send(
        uow,
        DirectMessage(
            pod_id=pod_id,
            recipient_user_id=recipient,
            text=body.text,
            actor_user_id=person,
            actor_agent_id=_speaking_agent(ctx),
            key=keyed_client_id(idempotency_key, user_id=person),
        ),
    )
    response = await _response(uow, line, remaining=remaining)
    await uow.commit()
    return response


@router.get(
    "/{member}/notices/{message_id}",
    operation_id="agent.notice.get",
    response_model=NoticeResponse,
    dependencies=[require_action(Permissions.CHANNEL_NOTIFY_MEMBER)],
    responses={
        404: {"description": "No notice of the caller's to that member."},
    },
)
async def get_notice(
    pod_id: UUID,
    member: MemberRef,
    message_id: UUID,
    ctx: PodContextDep,
    uow: UoWDep,
) -> NoticeResponse:
    """A notice the caller sent a member, and where it has gone outside
    Lemma: each push with its platform and status. Only a notice said for the
    person the request acts for is found; anybody else's is a 404, like one
    that does not exist."""
    person = _person(ctx)
    recipient = await build_direct_messages(uow).membership.resolve_pod_recipient(
        pod_id=pod_id, reference=member
    )
    line = await line_by_id(uow, message_id)
    if (
        recipient is None
        or line is None
        or line.pod_id != pod_id
        or line.sender.on_behalf_of is None
        or line.sender.on_behalf_of.user_id != person
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such notice.")
    channel = await channel_by_id(uow, line.channel_id)
    if (
        channel is None
        or channel.kind is not ChannelKind.DIRECT
        or channel.member_user_id != recipient
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such notice.")
    return await _response(uow, line)
