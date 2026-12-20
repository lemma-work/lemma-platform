"""Standing schedules down when what they listen to stops existing.

Owned by this module for the same reason as its sibling in `connectors`: the
rows are this module's, and a webhook source that has learned its installation
is gone should be able to say so without knowing how `schedules` is shaped.
"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.schedule.contracts.webhook_source import WebhookPayload
from app.modules.schedule.domain.kinds import PauseReason
from app.modules.schedule.domain.schedule import ScheduleType
from app.modules.schedule.infrastructure.models.schedule import Schedule


async def deactivate_matching_schedules(
    session: AsyncSession, *, criteria: WebhookPayload, reason: str
) -> int:
    """Deactivate the active webhook schedules whose config contains `criteria`.

    The reason is written into the config rather than dropped, so someone
    looking at a trigger that stopped can see *why* rather than finding it
    merely off. The routing key survives untouched, so repairing the cause and
    reactivating is enough -- nothing has to be rebuilt.
    """
    result = await session.execute(
        update(Schedule)
        .where(
            Schedule.schedule_type == ScheduleType.WEBHOOK.value,
            Schedule.is_active.is_(True),
            Schedule.config.op("@>")(criteria),
        )
        .values(
            is_active=False,
            paused_reason=PauseReason.SOURCE_GONE.value,
            config=Schedule.config.op("||")({"deactivated_reason": reason}),
        )
    )
    return int(result.rowcount or 0)


async def _in_organization(
    session: AsyncSession, scope: list, organization_id: UUID
) -> list[tuple[UUID, UUID]]:
    """``(schedule_id, pod_id)`` of the schedules in ``scope`` whose pod is the
    organization's. Pods are read on this session: a fresh unit of work would
    take the request's ``after_commit`` slot from the one that commits."""
    from app.modules.pod.contracts.agent_access import organizations_of_pods

    matched = (
        await session.execute(select(Schedule.id, Schedule.pod_id).where(*scope))
    ).all()
    owners = await organizations_of_pods(
        session, {pod_id for _, pod_id in matched if pod_id is not None}
    )
    return [
        (schedule_id, pod_id)
        for schedule_id, pod_id in matched
        if pod_id is not None and owners.get(pod_id) == organization_id
    ]


async def stand_down_organization_schedules(
    session: AsyncSession,
    *,
    criteria: WebhookPayload,
    reason: str,
    organization_id: UUID,
) -> list[UUID]:
    """`deactivate_matching_schedules`, only in one organization's pods.

    For one organization giving up something others still hold: their
    schedules match the same criteria and keep firing. Returns the pods whose
    schedules stood down, so the people there can be told.
    """
    ours = await _in_organization(
        session,
        [
            Schedule.schedule_type == ScheduleType.WEBHOOK.value,
            Schedule.is_active.is_(True),
            Schedule.config.op("@>")(criteria),
        ],
        organization_id,
    )
    if not ours:
        return []
    await session.execute(
        update(Schedule)
        .where(Schedule.id.in_([schedule_id for schedule_id, _ in ours]))
        .values(
            is_active=False,
            paused_reason=PauseReason.ORG_STOOD_DOWN.value,
            config=Schedule.config.op("||")({"deactivated_reason": reason}),
        )
    )
    return sorted({pod_id for _, pod_id in ours})


async def reactivate_organization_schedules(
    session: AsyncSession,
    *,
    criteria: WebhookPayload,
    reasons: Collection[str],
    organization_id: UUID,
) -> int:
    """Switch back on the organization's schedules that stood down for one of
    ``reasons``, now that the cause is repaired. One switched off for any other
    reason -- by a person, or because what it listens to is gone -- stays off.
    """
    ours = await _in_organization(
        session,
        [
            Schedule.schedule_type == ScheduleType.WEBHOOK.value,
            Schedule.is_active.is_(False),
            Schedule.config.op("@>")(criteria),
            Schedule.config.op("->>")("deactivated_reason").in_(list(reasons)),
        ],
        organization_id,
    )
    if not ours:
        return 0
    result = await session.execute(
        update(Schedule)
        .where(Schedule.id.in_([schedule_id for schedule_id, _ in ours]))
        .values(
            is_active=True,
            paused_reason=None,
            config=Schedule.config.op("-")("deactivated_reason"),
        )
    )
    return int(result.rowcount or 0)
