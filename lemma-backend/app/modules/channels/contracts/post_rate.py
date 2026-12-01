"""How many lines software may say for one person in a pod, each minute.

One budget for every way a run reaches people without being a person typing:
a notice to a member, a note to oneself, and a post a granted agent or function
makes in a group channel. Shared on purpose -- a loop that is capped on one
route must not carry on through another -- so the counter's key names the pod
and the person the requests act for, not the route.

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


async def within_notice_rate(pod_id: UUID, user_id: UUID) -> None:
    """Count one line for this person this minute; 429 past the limit."""
    minute = int(time.time() // 60)
    try:
        sent = await incr_with_ttl(
            get_redis(), f"notices:rate:{pod_id}:{user_id}:{minute}", 120
        )
    except RedisError, OSError:
        logger.warning(
            "agent_surfaces.notice.rate_count_unavailable.degraded",
            pod_id=str(pod_id),
            exc_info=True,
        )
        return
    if sent > NOTICES_PER_MINUTE:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "TOO_MANY_NOTICES",
                "message": (
                    f"At most {NOTICES_PER_MINUTE} notices a minute; try again shortly"
                ),
            },
            headers={"Retry-After": str(max(1, (minute + 1) * 60 - int(time.time())))},
        )


__all__ = ["NOTICES_PER_MINUTE", "within_notice_rate"]
