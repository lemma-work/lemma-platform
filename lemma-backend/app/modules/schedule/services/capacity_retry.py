"""A fire whose function never started for want of a worker: retried, not counted.

The breaker exists to stop a schedule whose target is broken. A runtime with no
free worker is not that -- nothing ran, and nothing the owner changes in the
target would have helped -- yet every such failure counted, so a burst of load
paused webhook schedules and the events that arrived meanwhile were lost. The
breaker now passes over these (``NOT_COUNTED_BY_BREAKER``); this module does
the two things that replace its protection:

* **Retry with backoff.** The failed run is redriven -- a new run with the same
  event, under the run's own owner, marked as nobody's request -- and its start
  is delayed, doubling each time (plus jitter), up to
  ``schedule_capacity_retry_limit``. The chain of automatic redrives is the
  retry count, so it needs no column.
* **Tell the operator.** A target that only ever overloads would otherwise
  retry forever in silence. Once the schedule's newest runs are all capacity
  failures, ``schedule.capacity.only_overloads`` is logged, once per streak.
"""

from __future__ import annotations

import random
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.work import WorkWriter
from app.core.log.log import get_logger
from app.modules.function.contracts.failure_types import CAPACITY_FAILURE
from app.modules.schedule.config import schedule_settings
from app.modules.schedule.domain.schedule import (
    ScheduleEntity,
    ScheduleRunEntity,
    ScheduleRunStatus,
)
from app.modules.schedule.infrastructure.models.run import ScheduleRun
from app.modules.schedule.repositories.schedule_run_repository import (
    ScheduleRunRepository,
)

logger = get_logger(__name__)

# Spreads retries out, nothing more: not a secret, so not ``secrets``.
_jitter = random.Random()  # noqa: S311


async def capacity_retries_before(
    session: AsyncSession, run_id: UUID, *, limit: int
) -> int:
    """How many automatic capacity retries led up to ``run_id``, at most ``limit``.

    A capacity retry is a redrive nobody asked for (no ``redriven_by``) of a
    run that failed for capacity. Walked one link at a time; the chain is never
    longer than the retry limit, so neither is the number of reads.
    """
    count = 0
    current = run_id
    while count < limit:
        link = (
            await session.execute(
                select(
                    ScheduleRun.redrive_of_run_id, ScheduleRun.redriven_by_user_id
                ).where(ScheduleRun.id == current)
            )
        ).first()
        if link is None or link[0] is None or link[1] is not None:
            return count
        source_error = await session.scalar(
            select(ScheduleRun.error_type).where(ScheduleRun.id == link[0])
        )
        if source_error != CAPACITY_FAILURE:
            return count
        count += 1
        current = link[0]
    return count


async def capacity_streak(
    session: AsyncSession, schedule_id: UUID, *, limit: int
) -> int:
    """How many of the schedule's newest finished runs in a row failed for capacity.

    Skipped events are passed over, as the breaker passes over them. Counts at
    most ``limit``.
    """
    errors = (
        await session.scalars(
            select(ScheduleRun.error_type)
            .where(
                ScheduleRun.schedule_id == schedule_id,
                ScheduleRun.completed_at.is_not(None),
                ScheduleRun.status != ScheduleRunStatus.FILTERED.value,
            )
            .order_by(ScheduleRun.completed_at.desc(), ScheduleRun.id.desc())
            .limit(limit)
        )
    ).all()
    streak = 0
    for error in errors:
        if error != CAPACITY_FAILURE:
            break
        streak += 1
    return streak


#: How far past its doubled base a retry's wait may land, as a fraction of it.
CAPACITY_RETRY_JITTER = 0.5


def capacity_retry_delay(
    retries_so_far: int, *, rng: random.Random | None = None
) -> timedelta:
    """The wait before retry number ``retries_so_far + 1``: doubling from the base, jittered.

    An overload is a burst: every schedule it failed would otherwise come back
    at the same instant and overload the runtime again. The jitter only ever
    adds, so no retry comes back sooner than its doubled base.
    """
    base = schedule_settings.schedule_capacity_retry_base_seconds * (2**retries_so_far)
    spread = (rng or _jitter).uniform(0.0, CAPACITY_RETRY_JITTER)
    return timedelta(seconds=base * (1.0 + spread))


async def after_capacity_failure(
    uow: SqlAlchemyUnitOfWork,
    work: WorkWriter,
    schedule: ScheduleEntity,
    run: ScheduleRunEntity,
) -> UUID | None:
    """Retry ``run`` later if it may be, and report a schedule that only overloads.

    Returns the retry's run id, or ``None`` when none was scheduled: the
    schedule is paused, the retries are spent, or a retry already exists.
    """
    retry_id = await _retry_later(uow, work, schedule, run)
    await _report_if_only_overloads(uow.session, schedule)
    return retry_id


async def _retry_later(
    uow: SqlAlchemyUnitOfWork,
    work: WorkWriter,
    schedule: ScheduleEntity,
    run: ScheduleRunEntity,
) -> UUID | None:
    # Paused by a person (or the fire cap) since: they asked for no more runs.
    if not schedule.is_active:
        return None
    limit = schedule_settings.schedule_capacity_retry_limit
    retries = await capacity_retries_before(uow.session, run.id, limit=limit)
    if retries >= limit:
        return None
    result = await ScheduleRunRepository(uow).create_redrive(
        schedule_id=schedule.id,
        run_id=run.id,
        # Nobody asked: the retry runs as the failed run's own owner, and the
        # empty ``redriven_by`` is what marks it as automatic.
        redriven_by_user_id=None,
        fallback_user_id=schedule.user_id,
    )
    if result is None:
        return None
    retry, created = result
    if not created:
        return None
    from app.modules.schedule.services.trigger_fire import add_start_work

    delay = capacity_retry_delay(retries)
    await add_start_work(work, schedule, retry.id, delay=delay)
    logger.info(
        "schedule.capacity.retry_scheduled",
        schedule_id=str(schedule.id),
        schedule_run_id=str(run.id),
        retry_run_id=str(retry.id),
        attempt=retries + 1,
        delay_seconds=delay.total_seconds(),
    )
    return retry.id


async def _report_if_only_overloads(
    session: AsyncSession, schedule: ScheduleEntity
) -> None:
    threshold = schedule_settings.schedule_capacity_alert_after
    # One past the threshold, so the streak is reported when it reaches the
    # threshold and not again on every further failure of the same streak.
    streak = await capacity_streak(session, schedule.id, limit=threshold + 1)
    if streak != threshold:
        return
    logger.warning(
        "schedule.capacity.only_overloads",
        schedule_id=str(schedule.id),
        pod_id=str(schedule.pod_id) if schedule.pod_id else None,
        consecutive_capacity_failures=streak,
    )


__all__ = [
    "CAPACITY_RETRY_JITTER",
    "after_capacity_failure",
    "capacity_retries_before",
    "capacity_retry_delay",
    "capacity_streak",
]
