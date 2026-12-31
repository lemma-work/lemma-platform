"""Handing one person's work in a pod to another member."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, status

from app.core.api.dependencies import CurrentUser, UoWDep
from app.core.authorization.dependencies import (
    PodContextDep,
    pod_from_path,
    require_action,
)
from app.core.authorization.permissions import Permissions
from app.modules.pod.api.dependencies import PodMemberServiceDep
from app.modules.pod.api.schemas.handover_schemas import (
    HandoverRequest,
    HandoverResponse,
    MemberWorkResponse,
    OwnedResourcesResponse,
)
from app.modules.pod.services.handover import hand_over, owned_work

router = APIRouter(prefix="/pods/{pod_id}/handover", tags=["Pod Members"])

# As removing a member is: a delegated agent needs its own grant or an approval.
_PodMemberManageDep = require_action(Permissions.POD_MEMBER_MANAGE, pod_from_path)


@router.get(
    "/{user_id}",
    response_model=MemberWorkResponse,
    operation_id="pod.member.work",
    summary="See What A Person Owns In A Pod",
    dependencies=[_PodMemberManageDep],
)
async def get_member_work(
    pod_id: UUID,
    user_id: UUID,
    uow: UoWDep,
    ctx: PodContextDep,
    members: PodMemberServiceDep,
) -> MemberWorkResponse:
    """What this person owns here, by kind, before handing it to somebody.

    Works for somebody who has left the pod.
    """
    owned = await owned_work(uow, pod_id=pod_id, user_id=user_id, ctx=ctx)
    return MemberWorkResponse(
        user_id=user_id,
        is_member=await members.is_member(pod_id, user_id),
        resources=[
            OwnedResourcesResponse(
                resource_type=kind.resource_type.value,
                count=kind.count,
                personal_count=kind.personal,
                can_hand_over=kind.can_hand_over,
            )
            for kind in owned
        ],
    )


@router.post(
    "",
    response_model=HandoverResponse,
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="pod.member.hand_over",
    summary="Hand A Person's Work To Another Member",
    dependencies=[_PodMemberManageDep],
)
async def hand_over_work(
    pod_id: UUID,
    data: HandoverRequest,
    uow: UoWDep,
    ctx: PodContextDep,
    members: PodMemberServiceDep,
    user: CurrentUser,
) -> HandoverResponse:
    """Put another member's name on what one person has been responsible for.

    Their agents, apps, functions and workflows move at once. Their tables, the
    rows that are theirs on tables whose every row you may change, their team
    automations and the customers they look after follow in the background.
    Team automations arrive paused: they run as a person, so the new one turns
    each on. Private files, conversations, connected accounts and personal
    automations stay where they are.
    """
    await members.require_may_manage(pod_id, data.from_user_id, user.id)
    moved = await hand_over(
        uow,
        pod_id=pod_id,
        from_user_id=data.from_user_id,
        to_user_id=data.to_user_id,
        ctx=ctx,
        include_personal=data.include_personal,
    )
    return HandoverResponse(moved_count=moved)
