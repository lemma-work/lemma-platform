"""How often a stranger may reach into other organizations' pods.

A pod's id is not a secret -- every public app's page carries it -- so the id
alone must not let one account ask its way into many strangers'
organizations, emailing every owner and joining every public pod it finds.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from app.core.config import settings
from app.modules.identity.contracts import OrganizationMemberEntity, OrganizationRole
from app.modules.pod.domain.errors import PodJoinRateLimitedError
from app.modules.pod.domain.pod_entities import PodJoinRequestEntity, PodRole
from app.modules.pod.domain.ports import PodJoinRequestRepositoryPort


async def cap_joins(
    join_requests: PodJoinRequestRepositoryPort,
    org_member: Optional[OrganizationMemberEntity],
    requester_user_id: UUID,
    pod_id: UUID,
) -> datetime:
    """Refuse a stranger's next reach into another organization past the limit.

    Returns the moment they asked, for `record_self_join`.

    Only for someone outside the pod's organization (`org_member` is None): a
    member asking for a pod next door is not the abuse this guards against.
    """
    now = datetime.now(timezone.utc)
    if org_member is not None:
        return now
    limit = settings.pod_join_requests_per_day
    since = now - timedelta(days=1)
    used, already_counted = await join_requests.lock_and_count_outsider_pods(
        requester_user_id, since, pod_id
    )
    # The limit is on distinct pods: asking one already counted -- again, after
    # a refusal -- reaches nobody new.
    if not already_counted and used >= limit:
        raise PodJoinRateLimitedError(limit=limit, window="24 hours")
    return now


async def record_self_join(
    join_requests: PodJoinRequestRepositoryPort,
    *,
    pod_id: UUID,
    organization_id: UUID,
    requester_user_id: UUID,
    org_role: OrganizationRole,
    asked_at: datetime,
    outsider: bool,
) -> PodJoinRequestEntity:
    """Record a self-join as an approved request, reusing a pending one.

    The record is what the limit counts, so it outlives the membership: leaving
    the organization afterwards does not hand the join back. `asked_at` is from
    before the membership was made, which is how the count tells an outsider's
    join (membership after the ask) from a member's (membership before it).
    """
    # Locked: a manager deciding this request at the same moment must not have
    # their rejection overwritten by a stale copy.
    existing = await join_requests.get_pending_by_pod_and_user(
        pod_id, requester_user_id, lock=True
    )
    request = existing or PodJoinRequestEntity(
        pod_id=pod_id,
        organization_id=organization_id,
        user_id=requester_user_id,
        requested_at=asked_at,
    )
    request.mark_approved(
        approved_by_user_id=requester_user_id, org_role=org_role, pod_role=PodRole.USER
    )
    if existing is not None:
        if outsider:
            # Charged now, not when first asked: an old pending request must
            # not let a join made today fall outside today's window. Not for a
            # member, whose join is not charged -- moving the time past their
            # membership would erase the charge their earlier ask carries.
            request.requested_at = asked_at
        return await join_requests.update(request)
    return await join_requests.create(request)
