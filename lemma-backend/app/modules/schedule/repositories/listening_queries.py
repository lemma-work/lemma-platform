"""What holds which provider subscriptions: schedules, and members' own instances."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.schedule.domain.enrolment import as_member
from app.modules.schedule.domain.schedule import ScheduleEntity, ScheduleType
from app.modules.schedule.infrastructure.models.enrolment import ScheduleEnrolment
from app.modules.schedule.infrastructure.models.schedule import Schedule


async def schedules_listening_through(
    session: AsyncSession, provider_trigger_ids: list[str]
) -> dict[str, ScheduleEntity]:
    """The webhook schedules that hold these subscription ids, active or not,
    by id -- for telling a live subscription from an orphan. A member's own
    instance of a PER_MEMBER one comes back as theirs (``as_member``)."""
    if not provider_trigger_ids:
        return {}
    key = Schedule.config["provider_trigger_id"].astext
    rows = (
        await session.execute(
            select(Schedule).where(
                Schedule.schedule_type == ScheduleType.WEBHOOK,
                key.in_(provider_trigger_ids),
            )
        )
    ).scalars()
    found: dict[str, ScheduleEntity] = {}
    for row in rows:
        entity = row.to_entity()
        found[str(entity.config.get("provider_trigger_id"))] = entity
    for entity in await members_listening_through(session, provider_trigger_ids):
        found[str(entity.config.get("provider_trigger_id"))] = entity
    return found


async def members_listening_through(
    session: AsyncSession, provider_trigger_ids: list[str]
) -> list[ScheduleEntity]:
    """Members' own instances that hold these subscription ids, active or not."""
    if not provider_trigger_ids:
        return []
    rows = await session.execute(
        select(Schedule, ScheduleEnrolment)
        .join(ScheduleEnrolment, ScheduleEnrolment.schedule_id == Schedule.id)
        .where(
            Schedule.schedule_type == ScheduleType.WEBHOOK,
            ScheduleEnrolment.provider_trigger_id.in_(provider_trigger_ids),
        )
        .order_by(ScheduleEnrolment.id)
        .limit(_MAX_HOLDERS)
    )
    return [
        as_member(schedule.to_entity(), enrolment.to_entity())
        for schedule, enrolment in rows.all()
    ]


#: One subscription has one holder, or a few of the same person's; the
#: reconciler asks about a page of them at once. A bound, not a page.
_MAX_HOLDERS = 1_000


async def subscription_is_held(
    session: AsyncSession, provider_trigger_id: str, *, besides: UUID | None = None
) -> bool:
    """Whether anything still listens with this subscription, paused or not.

    Composio answers a second request for the same account and filter with the
    subscription it already has, so one person's schedule and their instance of
    a PER_MEMBER one can hold the same id, and dropping it for one would
    silence the other. ``besides`` is the schedule that is letting go of it.
    """
    schedules = select(Schedule.id).where(
        Schedule.schedule_type == ScheduleType.WEBHOOK,
        Schedule.config.op("@>")({"provider_trigger_id": provider_trigger_id}),
    )
    if besides is not None:
        schedules = schedules.where(Schedule.id != besides)
    members = select(ScheduleEnrolment.id).where(
        ScheduleEnrolment.provider_trigger_id == provider_trigger_id
    )
    return bool(await session.scalar(select(exists(schedules) | exists(members))))
