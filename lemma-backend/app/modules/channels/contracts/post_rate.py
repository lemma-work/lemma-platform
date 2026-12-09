"""How many lines software may say for one person in a pod, each minute.

One budget for every way a run reaches people without being a person typing:
a notice to a member, a note to oneself, and a post a granted agent or function
makes in a group channel. Shared on purpose -- a loop that is capped on one
route must not carry on through another -- so the counter's key names the pod
and the person the requests act for, not the route.

A notice to another member sent by a named function or agent also counts
against that workload's own, smaller budget, whoever it runs for.

A count Redis cannot give lets the line through: the cap is a guard against
floods, not a promise to anybody.
"""

from __future__ import annotations

import time
from uuid import UUID

from fastapi import HTTPException, status
from redis.exceptions import RedisError

from app.core.infrastructure.redis.client import get_redis
from app.core.infrastructure.redis.counters import incr_with_ttl
from app.core.log.log import get_logger

logger = get_logger(__name__)

#: How many such lines one person's requests may send in a pod each minute.
NOTICES_PER_MINUTE = 20
#: How many notices to members one named function or agent may send in a pod
#: each minute, whoever it runs for: a workload fanned out over many people
#: (one run each) is one sender, not one budget per person.
WORKLOAD_NOTICES_PER_MINUTE = 10


async def within_notice_rate(
    pod_id: UUID, user_id: UUID, *, workload_id: UUID | None = None
) -> int | None:
    """Count one line for this person this minute -- and for ``workload_id``,
    when software sends it -- and answer how many more may go this minute;
    429 past either limit. ``None`` when Redis could not count."""
    minute = int(time.time() // 60)
    budgets = [(f"notices:rate:{pod_id}:{user_id}:{minute}", NOTICES_PER_MINUTE)]
    if workload_id is not None:
        budgets.append(
            (
                f"notices:rate:workload:{pod_id}:{workload_id}:{minute}",
                WORKLOAD_NOTICES_PER_MINUTE,
            )
        )
    remaining: int | None = None
    for key, limit in budgets:
        try:
            sent = await incr_with_ttl(get_redis(), key, 120)
        except RedisError, OSError:
            logger.warning(
                "agent_surfaces.notice.rate_count_unavailable.degraded",
                pod_id=str(pod_id),
                exc_info=True,
            )
            return None
        if sent > limit:
            raise _too_many(limit, minute)
        left = limit - sent
        remaining = left if remaining is None else min(remaining, left)
    return remaining


def _too_many(limit: int, minute: int) -> HTTPException:
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        detail={
            "code": "TOO_MANY_NOTICES",
            "message": f"At most {limit} notices a minute; try again shortly",
        },
        headers={"Retry-After": str(max(1, (minute + 1) * 60 - int(time.time())))},
    )


__all__ = ["NOTICES_PER_MINUTE", "WORKLOAD_NOTICES_PER_MINUTE", "within_notice_rate"]
