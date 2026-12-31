"""A person's team schedules, handed to another member of the pod.

A team schedule runs as its steward, with their access and their accounts, on
an instruction somebody else wrote. So nobody is made one by being handed the
work: each schedule waits, paused, until a person resumes it, and whoever does
becomes its steward (``schedule_ownership.takes_over_on_resume``).

One that listens through a connector keeps naming the person before until then:
its subscription is theirs, and it is made again, on the new steward's account,
by the same resume. A per-member schedule lends its maintainer no authority, so
it changes hands and keeps running. Personal schedules are not the job's and
stay; so do members' own enrolments.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select, update

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.work import WorkWriter
from app.modules.schedule.domain.kinds import PauseReason, ScheduleKind
from app.modules.schedule.infrastructure.models.schedule import Schedule
from app.modules.schedule.repositories.schedule_repository import ScheduleRepository
from app.modules.schedule.services.paused_notice import stage_paused_notice

_WAITING = PauseReason.NEEDS_YOUR_SETUP.value


@dataclass(frozen=True, slots=True)
class HandedOver:
    #: Team schedules now waiting for the new steward.
    waiting: int
    #: Per-member schedules they now look after.
    maintained: int


async def hand_over_schedules(
    uow: SqlAlchemyUnitOfWork,
    *,
    pod_id: UUID,
    from_user_id: UUID,
    to_user_id: UUID,
    work: WorkWriter | None = None,
) -> HandedOver:
    repository = ScheduleRepository(uow=uow)
    maintained = await uow.session.scalars(
        update(Schedule)
        .where(
            Schedule.pod_id == pod_id,
            Schedule.user_id == from_user_id,
            Schedule.kind == ScheduleKind.PER_MEMBER.value,
        )
        .values(user_id=to_user_id)
        .returning(Schedule.id)
    )
    team = await uow.session.scalars(
        select(Schedule.id)
        .where(
            Schedule.pod_id == pod_id,
            Schedule.user_id == from_user_id,
            Schedule.kind == ScheduleKind.TEAM.value,
        )
        .order_by(Schedule.id)
    )
    waiting = 0
    for schedule_id in team.all():
        schedule = await repository.get_for_update(schedule_id)
        if schedule is None or schedule.user_id != from_user_id:
            continue
        # Told only about one that was running, or stopped because its steward
        # left: one a person paused was not running for anybody.
        stopped = await repository.pause(schedule_id, reason=_WAITING)
        tell = stopped or schedule.paused_reason == PauseReason.STEWARD_LEFT.value
        moved: dict[str, object] = {"paused_reason": _WAITING}
        if not schedule.listens_through_connector:
            moved.update(user_id=to_user_id, pod_account_id=None)
        await uow.session.execute(
            update(Schedule).where(Schedule.id == schedule_id).values(**moved)
        )
        waiting += 1
        if tell:
            await stage_paused_notice(
                uow,
                schedule_id=schedule_id,
                user_id=to_user_id,
                pod_id=pod_id,
                schedule_type=schedule.schedule_type,
                reason=_WAITING,
                work=work,
            )
    return HandedOver(waiting=waiting, maintained=len(maintained.all()))


__all__ = ["HandedOver", "hand_over_schedules"]
