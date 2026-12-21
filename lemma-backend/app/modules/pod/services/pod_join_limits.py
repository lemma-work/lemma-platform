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
from app.modules.identity.contracts import OrganizationMemberEntity
from app.modules.pod.domain.errors import PodJoinRateLimitedError
from app.modules.pod.domain.ports import PodJoinRequestRepositoryPort


async def cap_joins(
    join_requests: PodJoinRequestRepositoryPort,
    org_member: Optional[OrganizationMemberEntity],
    requester_user_id: UUID,
) -> None:
    """Refuse a stranger's next reach into another organization past the limit.

    Only for someone outside the pod's organization (`org_member` is None): a
    member asking for a pod next door is not the abuse this guards against.
    """
    if org_member is not None:
        return
    limit = settings.pod_join_requests_per_day
    since = datetime.now(timezone.utc) - timedelta(days=1)
    used = int(await join_requests.count_by_user_since(requester_user_id, since))
    if used >= limit:
        raise PodJoinRateLimitedError(limit=limit, window="24 hours")
