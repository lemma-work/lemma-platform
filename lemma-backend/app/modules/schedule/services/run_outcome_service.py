"""Apply target outcomes to the schedule ledger and failure circuit breaker."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from uuid import UUID

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.work import WorkWriter
from app.core.origin import Origin, OriginKind
from app.modules.function.contracts.failure_types import CAPACITY_FAILURE
from app.modules.schedule.config import schedule_settings
from app.modules.schedule.domain.events.schedule import ScheduleRunCompleted
from app.modules.schedule.domain.schedule import (
    ScheduleEntity,
    ScheduleRunEntity,
    ScheduleRunStatus,
    ScheduleType,
)
from app.modules.schedule.domain.time_cursor import is_one_shot
from app.modules.schedule.repositories.enrolment_repository import (
    EnrolmentRepository,
)
from app.modules.schedule.repositories.schedule_repository import ScheduleRepository
from app.modules.schedule.repositories.schedule_run_repository import (
    ScheduleRunRepository,
)
from app.modules.schedule.repositories.spent_one_shot import explain_spent_one_shot
from app.core.log.log import get_logger
from app.core.observability.product_metrics import (
    record_schedule_run,
    record_schedule_run_duration,
)
from app.modules.schedule.domain.kinds import PauseReason, ScheduleKind
from app.modules.schedule.services.paused_notice import (
    OWNER_INACTIVE,
    OWNER_LEFT_POD,
    stage_paused_notice,
)

logger = get_logger(__name__)

#: What fired a schedule, as the platform's origin: a clock, a table write, or a
#: webhook from outside the pod.
_FIRED_BY: dict[ScheduleType, OriginKind] = {
    ScheduleType.TIME: OriginKind.SCHEDULE,
    ScheduleType.DATASTORE: OriginKind.DATA_TRIGGER,
    ScheduleType.WEBHOOK: OriginKind.CONNECTOR,
}


def schedule_run_origin(
    schedule: ScheduleEntity, schedule_run: ScheduleRunEntity
) -> Origin | None:
    """How the run being recorded arrived, named on its outcome event.

    The outcome is recorded by a work item, which starts with no origin bound,
    so the event would otherwise carry none -- and ``schedule_run.completed``,
    which only an automated origin may raise, never fired at all. A redrive is
    a person asking for the run again, which the schedule's type does not
    describe: it carries no origin rather than a wrong one.
    """
    if getattr(schedule_run, "redrive_of_run_id", None) is not None:
        return None
    return Origin(_FIRED_BY.get(schedule.schedule_type, OriginKind.SCHEDULE))


class ScheduleRunOutcomeService:
    """Own schedule-run terminal transitions and breaker accounting."""

    def __init__(
        self, uow: SqlAlchemyUnitOfWork, *, work: WorkWriter | None = None
    ) -> None:
        self.uow = uow
        self.run_repository = ScheduleRunRepository(uow)
        self.schedule_repository = ScheduleRepository(uow=uow)
        # The breaker's pause writes its owner notice through this.
        self.work = work or WorkWriter.of(uow)

    async def record_target_outcome(
        self,
        *,
        target_kind: str,
        target_run_id: str,
        status: ScheduleRunStatus,
        completed_at: datetime | None,
        error_type: str | None = None,
    ) -> bool:
        """Record a target outcome once and update its schedule's streak."""
        schedule_run = await self.run_repository.transition_target_outcome(
            target_kind=target_kind,
            target_run_id=target_run_id,
            status=status,
            completed_at=completed_at,
            error_type=error_type,
        )
        if schedule_run is None:
            return False

        schedule = await self.schedule_repository.get_for_update(
            schedule_run.schedule_id
        )
        if schedule is None:
            raise LookupError(
                f"Schedule {schedule_run.schedule_id} disappeared during outcome update"
            )

        # In the same transaction as the outcome it reports, and after the
        # schedule is loaded so the pod is known without a second read.
        origin = schedule_run_origin(schedule, schedule_run)
        self.uow.collect_events(
            [
                ScheduleRunCompleted(
                    schedule_id=schedule.id,
                    schedule_type=schedule.schedule_type,
                    pod_id=schedule.pod_id,
                    status=status.value,
                    # The run's own owner first: for a datastore trigger that is
                    # the row owner, who is not the schedule owner.
                    user_id=getattr(schedule_run, "user_id", None) or schedule.user_id,
                    origin=origin.kind.value if origin else None,
                    origin_platform=None,
                )
            ]
        )

        started_at = getattr(schedule_run, "started_at", None)
        if started_at is not None:
            finished = getattr(schedule_run, "completed_at", None) or datetime.now(
                timezone.utc
            )
            record_schedule_run_duration(
                schedule.schedule_type,
                status.value,
                (finished - started_at).total_seconds(),
            )
        await self._apply_breaker(schedule, getattr(schedule_run, "user_id", None))
        if status is ScheduleRunStatus.TARGET_FAILED and error_type == CAPACITY_FAILURE:
            from app.modules.schedule.services.capacity_retry import (
                after_capacity_failure,
            )

            # The breaker passed over it; a retry later is what replaces it.
            await after_capacity_failure(self.uow, self.work, schedule, schedule_run)
        return True

    async def record_filtered(
        self,
        schedule: ScheduleEntity,
        *,
        source_event_id: str,
        user_id: UUID,
        metadata: Mapping[str, object] | None,
        llm_output: Mapping[str, object] | None,
    ) -> bool:
        """Record an event the schedule's filter skipped, with its answers.

        A skip is an outcome the owner is owed (PS-SCHED-012): told apart from
        an event that never arrived and from one that failed. It is not a
        failure, so the breaker is left alone. Returns whether a row was
        written; a redelivered event writes nothing the second time.
        """
        written = await self.run_repository.insert_filtered(
            schedule_id=schedule.id,
            user_id=user_id,
            source_event_id=source_event_id,
            target_kind=_target_kind_of(schedule),
            metadata=metadata,
            llm_output=llm_output,
        )
        if written:
            record_schedule_run(schedule.schedule_type, "filtered")
        return written

    async def record_pre_dispatch_failure(
        self,
        schedule: ScheduleEntity,
        *,
        source_event_id: str,
        error_type: str,
        user_id: UUID | None = None,
        payload: Mapping[str, object] | None = None,
        metadata: Mapping[str, object] | None = None,
    ) -> bool:
        """Record a fire that never reached a target, and count it on the breaker.

        The ledger is written when a fire is *dispatched*, so a fire that failed
        before that — the LLM filter could not run because the pod is out of
        budget — left no row at all. The breaker counts rows, so nothing counted
        it, and the schedule retried indefinitely with no ceiling and nothing to
        show the owner. Thirty of those in a day came from one pod.

        Dead-lettered rather than failed: ``consecutive_terminal_failures``
        deliberately ignores FAILED, which is the retryable intermediate state,
        and a fire whose budget has run out is not going to succeed by being
        tried again inside the same window. Five of them trips the breaker,
        deactivates the schedule, and emails the owner — which is the only part
        of this the user ever sees.

        Returns whether a new failure was recorded; a repeat of the same
        ``source_event_id`` is a no-op, so a redelivery cannot inflate the streak.

        The event itself is kept when the caller has it: a person retrying the
        run by hand starts the target from this row, and an empty payload made
        that retry start the target with nothing.
        """
        run = await self.run_repository.claim(
            schedule_id=schedule.id,
            # A table change runs as the changed row's owner, and so does a
            # retry of it by hand.
            user_id=user_id or schedule.user_id,
            source_event_id=source_event_id,
            target_kind=_target_kind_of(schedule),
            payload=dict(payload or {}),
            metadata=dict(metadata) if metadata else None,
            llm_output=None,
        )
        if run is None:
            return False

        await self.run_repository.dead_letter(run.id, error_type=error_type)
        record_schedule_run(schedule.schedule_type, "failed")
        await self.recompute_breaker(
            schedule.id, run_user_id=user_id or schedule.user_id
        )
        return True

    async def record_dispatch_dead_letter(
        self, schedule: ScheduleEntity, *, run_user_id: UUID | None = None
    ) -> None:
        """Count a delivery failure in the transaction that first dead-lettered it.

        ``run_user_id`` is whom the run was for: a member's run of a per-member
        schedule counts on that member's streak, not on everybody's.
        """
        locked = await self.schedule_repository.get_for_update(schedule.id)
        if locked is None:
            raise LookupError(f"Schedule {schedule.id} disappeared during dispatch")
        record_schedule_run(schedule.schedule_type, "failed")
        await self._apply_breaker(locked, run_user_id)

    async def recompute_breaker(
        self, schedule_id: UUID, *, run_user_id: UUID | None = None
    ) -> None:
        schedule = await self.schedule_repository.get_for_update(schedule_id)
        if schedule is None:
            raise LookupError(
                f"Schedule {schedule_id} disappeared during reconciliation"
            )
        await self._apply_breaker(schedule, run_user_id)

    async def reconcile_tripped_schedules(self) -> int:
        """Deactivate backfilled schedules already beyond the configured threshold."""
        threshold = schedule_settings.schedule_max_consecutive_failures
        if threshold <= 0:
            return 0

        schedules = await self.schedule_repository.lock_breaker_candidates(threshold)
        deactivated = 0
        for schedule in schedules:
            if await self._deactivate(schedule, schedule.consecutive_failures):
                deactivated += 1
        return deactivated

    async def _apply_breaker(
        self,
        schedule: ScheduleEntity,
        run_user_id: UUID | None = None,
    ) -> None:
        """Advance the breaker for the *schedule*, whoever owned the run.

        Deliberate: on a shared RLS table any pod user's rows can drive runs, so
        a run owned by a row owner still counts toward the schedule owner's
        streak. The breaker protects the system from a persistently broken
        target, which is a property of the schedule and not of whoever happened
        to insert the row. The trade-off is that one user's bad data can pause a
        schedule for everyone; the owner is emailed on deactivation and can
        reactivate. See
        ``test_five_row_owner_workflow_failures_deactivate_schedule_owner_schedule``.

        A per-member schedule is the exception: each member's runs are their
        own instance, with their own accounts, and one member's broken account
        pauses their enrolment only (``_apply_member_breaker``).
        """
        if schedule.kind == ScheduleKind.PER_MEMBER.value:
            # A run whose person's account is deleted counts for nobody: its
            # enrolment went with them, and the others' are not to pay for it.
            if run_user_id is not None:
                await self._apply_member_breaker(schedule, run_user_id)
            return
        count = await self.run_repository.consecutive_terminal_failures(
            schedule.id, since=schedule.failures_reset_at
        )
        await self.schedule_repository.set_consecutive_failures(schedule.id, count)
        threshold = schedule_settings.schedule_max_consecutive_failures
        if threshold <= 0 or count < threshold:
            return
        await self._deactivate(schedule, count)

    async def _apply_member_breaker(
        self, schedule: ScheduleEntity, member: UUID
    ) -> None:
        enrolments = EnrolmentRepository(self.uow)
        enrolment = await enrolments.get_for_update(schedule.id, member)
        if enrolment is None or not enrolment.is_active:
            return
        count = await self.run_repository.consecutive_terminal_failures(
            schedule.id, since=enrolment.failures_reset_at, user_id=member
        )
        await enrolments.set_consecutive_failures(schedule.id, member, count)
        threshold = schedule_settings.schedule_max_consecutive_failures
        if threshold <= 0 or count < threshold:
            return
        if not await enrolments.pause(
            schedule.id, member, reason=PauseReason.CONSECUTIVE_FAILURES.value
        ):
            return
        await stage_paused_notice(
            self.uow,
            schedule_id=schedule.id,
            user_id=member,
            pod_id=schedule.pod_id,
            schedule_type=schedule.schedule_type,
            reason=PauseReason.CONSECUTIVE_FAILURES.value,
            consecutive_failures=count,
            work=self.work,
        )
        record_schedule_run(schedule.schedule_type, "breaker_tripped")
        logger.warning(
            "schedule.enrolment_breaker.tripped",
            schedule_id=str(schedule.id),
            consecutive_failures=count,
        )

    async def turn_off_for_owner_who_left(self, schedule: ScheduleEntity) -> bool:
        """Turn off a schedule whose owner is no longer in its pod, once.

        Its runs would otherwise skip at every fire with nobody told: the
        skip is no failure, so the breaker never trips. The notice goes to
        the pod's administrators, since the owner can no longer act on it.

        ``schedule`` is the caller's unlocked read. Re-read under the row lock
        and act only while the departed person still owns it: an administrator
        may have handed it to a current member since, and that schedule is
        theirs to keep running.
        """
        return await self._turn_off_for_owner(
            schedule, reason=OWNER_LEFT_POD, outcome="owner_left_pod"
        )

    async def turn_off_for_inactive_owner(self, schedule: ScheduleEntity) -> bool:
        """Turn off a schedule whose owner's account is closed, once.

        As for an owner who left: it stays off if the account is reopened,
        until somebody turns it back on.
        """
        return await self._turn_off_for_owner(
            schedule, reason=OWNER_INACTIVE, outcome="owner_inactive"
        )

    async def _turn_off_for_owner(
        self, schedule: ScheduleEntity, *, reason: str, outcome: str
    ) -> bool:
        current = await self.schedule_repository.get_for_update(schedule.id)
        if current is None or current.user_id != schedule.user_id:
            return False
        if reason == OWNER_LEFT_POD and current.kind == ScheduleKind.TEAM.value:
            # A team's job waits for somebody to take it over; a person's own stops.
            reason = PauseReason.STEWARD_LEFT.value
        if not current.is_active and _is_one_shot(current):
            told = await explain_spent_one_shot(
                self.uow.session, schedule.id, reason=reason
            )
        else:
            told = await self.schedule_repository.deactivate_if_active(
                schedule.id, reason=reason
            )
        if not told:
            return False
        await stage_paused_notice(
            self.uow,
            schedule_id=schedule.id,
            user_id=schedule.user_id,
            pod_id=schedule.pod_id,
            schedule_type=schedule.schedule_type,
            reason=reason,
            work=self.work,
        )
        record_schedule_run(schedule.schedule_type, outcome)
        logger.info(
            "schedule.owner_gone.turned_off",
            schedule_id=str(schedule.id),
            reason=reason,
        )
        return True

    async def _deactivate(self, schedule: ScheduleEntity, count: int) -> bool:
        if not await self.schedule_repository.deactivate_if_active(schedule.id):
            return False

        await stage_paused_notice(
            self.uow,
            schedule_id=schedule.id,
            user_id=schedule.user_id,
            pod_id=schedule.pod_id,
            schedule_type=schedule.schedule_type,
            reason="consecutive_failures",
            consecutive_failures=count,
            work=self.work,
        )
        record_schedule_run(schedule.schedule_type, "breaker_tripped")
        logger.warning(
            "schedule.breaker.tripped",
            schedule_id=str(schedule.id),
            consecutive_failures=count,
        )
        return True


def _is_one_shot(schedule: ScheduleEntity) -> bool:
    return schedule.schedule_type == ScheduleType.TIME and is_one_shot(schedule.config)


def _target_kind_of(schedule: ScheduleEntity) -> str:
    return "WORKFLOW" if schedule.workflow_id is not None else "AGENT"
