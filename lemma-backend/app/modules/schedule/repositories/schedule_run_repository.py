"""Persistence operations for durable schedule-run dispatch."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid7

from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import insert

from app.core.infrastructure.db.transaction_locks import mark_transaction_scoped_lock
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.function.contracts.failure_types import CAPACITY_FAILURE
from app.modules.schedule.repositories.fire_ledger import REDRIVE_EVENT_PREFIX
from app.modules.schedule.config import BREAKER_STREAK_SCAN_LIMIT
from app.modules.schedule.domain.schedule import (
    ScheduleRunEntity,
    ScheduleRunStatus,
)
from app.modules.schedule.infrastructure.models.run import ScheduleRun

# Re-exported under the private name this module has always used. The definition
# lives in config because ``schedule_max_consecutive_failures`` is validated
# against it: a threshold past the scan depth is a breaker that can never trip,
# and two copies of the number is how that becomes true silently.
_BREAKER_SCAN_LIMIT = BREAKER_STREAK_SCAN_LIMIT

#: The error a filtered fire is dead-lettered with when no decision provider
#: answered after every retry. An outage, not the schedule's failure.
FILTER_UNAVAILABLE = "ScheduleFilterUnavailable"
#: ... and when the deployment has no decision provider to ask at all.
FILTER_NOT_CONFIGURED = "ScheduleFilterNotConfigured"
#: ... and when its question was interrupted (a crash, a lost lease, the
#: database unreachable) every time it was asked.
FILTER_INTERRUPTED = "ScheduleFilterInterrupted"
#: A fire the release found waiting from before its live window and did not
#: start (migration 0055): the upgrade's doing, not the schedule's.
NOT_STARTED_BEFORE_UPGRADE = "ScheduleNotStartedBeforeUpgrade"
#: Failures that belong to the deployment rather than to any schedule: the
#: breaker passes over them. A spent budget, an event too large to judge and an
#: invalid filter are the pod's or the schedule's, and are counted.
DEPLOYMENT_FAILURES = (
    FILTER_UNAVAILABLE,
    FILTER_NOT_CONFIGURED,
    FILTER_INTERRUPTED,
    NOT_STARTED_BEFORE_UPGRADE,
)
#: ... and a function that never started for want of a worker: not the
#: owner's to fix, so retried with backoff instead (``capacity_retry``).
NOT_COUNTED_BY_BREAKER = (*DEPLOYMENT_FAILURES, CAPACITY_FAILURE)


class ScheduleRunRepository:
    MAX_ATTEMPTS = 10
    ABANDON_AFTER = timedelta(seconds=60)

    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow
        self.session = uow.session

    async def claim(
        self,
        *,
        schedule_id: UUID,
        user_id: UUID,
        source_event_id: str,
        target_kind: str,
        payload: dict,
        metadata: dict | None,
        llm_output: dict | None,
        source_occurred_at: datetime | None = None,
    ) -> ScheduleRunEntity | None:
        now = datetime.now(timezone.utc)
        created_id = await self.session.scalar(
            insert(ScheduleRun)
            .values(
                schedule_id=schedule_id,
                user_id=user_id,
                source_event_id=source_event_id,
                status=ScheduleRunStatus.PROCESSING.value,
                attempts=1,
                target_kind=target_kind,
                target_run_id=str(uuid7()),
                payload=payload,
                fire_metadata=metadata or {},
                llm_output=llm_output or {},
                source_occurred_at=source_occurred_at,
                started_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_schedule_run_source_event")
            .returning(ScheduleRun.id)
        )
        if created_id is not None:
            model = await self.session.get(ScheduleRun, created_id)
            assert model is not None
            return model.to_entity()

        model = await self.session.scalar(
            select(ScheduleRun)
            .where(
                ScheduleRun.schedule_id == schedule_id,
                ScheduleRun.source_event_id == source_event_id,
            )
            .with_for_update()
        )
        if model is None:
            return None
        if model.user_id is None:
            model.user_id = user_id
        if model.target_run_id is None:
            model.target_run_id = str(uuid7())
        await self.session.flush()
        if model.target_outcome is not None:
            return None
        if model.status in {
            ScheduleRunStatus.DISPATCHED.value,
            ScheduleRunStatus.COMPLETED.value,
            ScheduleRunStatus.TARGET_FAILED.value,
            ScheduleRunStatus.CANCELLED.value,
            ScheduleRunStatus.FILTERED.value,
            ScheduleRunStatus.DEAD_LETTERED.value,
        }:
            return None
        if (
            model.status == ScheduleRunStatus.PROCESSING.value
            and model.started_at is not None
            and model.started_at > now - self.ABANDON_AFTER
        ):
            return None
        if model.attempts >= self.MAX_ATTEMPTS:
            model.status = ScheduleRunStatus.DEAD_LETTERED.value
            model.completed_at = now
            await self.session.flush()
            return model.to_entity()

        model.status = ScheduleRunStatus.PROCESSING.value
        model.attempts += 1
        model.started_at = now
        model.completed_at = None
        model.error_type = None
        model.error_code = None
        await self.session.flush()
        return model.to_entity()

    async def has_run_for_event(
        self, *, schedule_id: UUID, source_event_id: str
    ) -> bool:
        """Whether this event already has a run, whatever became of it."""
        found = await self.session.scalar(
            select(ScheduleRun.id)
            .where(
                ScheduleRun.schedule_id == schedule_id,
                ScheduleRun.source_event_id == source_event_id,
            )
            .limit(1)
        )
        return found is not None

    async def get_for_event(
        self, *, schedule_id: UUID, source_event_id: str
    ) -> ScheduleRunEntity | None:
        """The run this event became, whatever became of it."""
        model = await self.session.scalar(
            select(ScheduleRun).where(
                ScheduleRun.schedule_id == schedule_id,
                ScheduleRun.source_event_id == source_event_id,
            )
        )
        return model.to_entity() if model is not None else None

    async def lock_admission(self, schedule_id: UUID) -> None:
        """Serialize admission to one schedule until this transaction ends.

        Counting runs in flight and then claiming one is a race between two
        fires of the same schedule: both count below the cap and both claim.
        The transaction-scoped advisory lock closes it -- the second fire's
        count waits until the first's claim is committed -- and, unlike a lock
        on the schedule row, it does not hold up the outcome and breaker
        writes that lock that row.
        """
        digest = hashlib.blake2b(
            schedule_id.bytes, digest_size=8, person=b"lemma-sched-cap"
        ).digest()
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": int.from_bytes(digest, "big", signed=True)},
        )
        mark_transaction_scoped_lock(self.session)

    async def count_in_flight(
        self,
        schedule_id: UUID,
        *,
        excluding_source_event_id: str,
        limit: int,
        user_id: UUID | None = None,
    ) -> int:
        """Runs (``user_id``'s alone, if given) claimed or handed to their target
        with no outcome yet, up to ``limit``: the caller compares only to that."""
        in_flight = (
            select(ScheduleRun.id)
            .where(
                ScheduleRun.schedule_id == schedule_id,
                ScheduleRun.target_outcome.is_(None),
                ScheduleRun.status.in_(
                    (
                        ScheduleRunStatus.PROCESSING.value,
                        ScheduleRunStatus.DISPATCHED.value,
                    )
                ),
                ScheduleRun.source_event_id != excluding_source_event_id,
                *([] if user_id is None else [ScheduleRun.user_id == user_id]),
            )
            .limit(limit)
            .subquery()
        )
        counted = await self.session.scalar(select(func.count()).select_from(in_flight))
        return int(counted or 0)

    async def insert_filtered(
        self,
        *,
        schedule_id: UUID,
        user_id: UUID,
        source_event_id: str,
        target_kind: str,
        metadata: Mapping[str, object] | None,
        llm_output: Mapping[str, object] | None,
    ) -> bool:
        """Record an event the filter skipped, as a run that finished there.

        No payload and no target run: nothing was started, and a skipped
        event's body is the bulk of the row for no reader. The filter's answers
        are what the owner needs to see why. A repeat of the same event writes
        nothing, so a redelivery cannot count twice.
        """
        now = datetime.now(timezone.utc)
        created_id = await self.session.scalar(
            insert(ScheduleRun)
            .values(
                schedule_id=schedule_id,
                user_id=user_id,
                source_event_id=source_event_id,
                status=ScheduleRunStatus.FILTERED.value,
                attempts=1,
                target_kind=target_kind,
                target_run_id=None,
                payload={},
                fire_metadata=dict(metadata or {}),
                llm_output=dict(llm_output or {}),
                started_at=now,
                completed_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_schedule_run_source_event")
            .returning(ScheduleRun.id)
        )
        return created_id is not None

    async def mark_dispatched(self, run_id: UUID) -> None:
        """Mark launch complete unless a synchronous target outcome won the race.

        The ``PROCESSING`` predicate is the whole mechanism: a target that
        already finished has moved the row to a terminal state, and dispatch
        must not drag it back. Callers get no result because there is nothing
        to decide — the ledger row is the authority either way.
        """
        model = await self.session.get(ScheduleRun, run_id, with_for_update=True)
        if model is None or model.status != ScheduleRunStatus.PROCESSING.value:
            return
        model.status = ScheduleRunStatus.DISPATCHED.value
        if model.target_outcome is None:
            model.error_type = None
            model.error_code = None
            model.completed_at = None
        await self.session.flush()

    async def mark_failed(self, run_id: UUID, exc: Exception) -> ScheduleRunStatus:
        model = await self.session.get(ScheduleRun, run_id, with_for_update=True)
        if model is None:
            raise LookupError(f"Schedule run {run_id} no longer exists")
        if model.target_outcome is not None:
            return ScheduleRunStatus(model.target_outcome)
        if model.status in {
            ScheduleRunStatus.COMPLETED.value,
            ScheduleRunStatus.TARGET_FAILED.value,
            ScheduleRunStatus.CANCELLED.value,
            ScheduleRunStatus.DEAD_LETTERED.value,
        }:
            return ScheduleRunStatus(model.status)
        if model.status != ScheduleRunStatus.PROCESSING.value:
            raise RuntimeError(f"Cannot fail schedule run {run_id} from {model.status}")
        status = (
            ScheduleRunStatus.DEAD_LETTERED
            if model.attempts >= self.MAX_ATTEMPTS
            else ScheduleRunStatus.FAILED
        )
        model.status = status.value
        model.error_type = type(exc).__name__
        model.error_code = getattr(exc, "code", None)
        model.completed_at = datetime.now(timezone.utc)
        await self.session.flush()
        return status

    async def dead_letter(self, run_id: UUID, *, error_type: str) -> bool:
        """End a run terminally without spending its remaining attempts.

        ``mark_failed`` decides between FAILED and DEAD_LETTERED from the attempt
        count, because it serves a run that might still succeed on a retry. Some
        failures are not like that: a fire whose pod is out of budget will fail
        the same way for the rest of the window, so retrying it nine more times
        only delays the moment the owner is told.

        The distinction matters to the breaker, which counts DEAD_LETTERED and
        deliberately ignores FAILED as an intermediate state — so a run that
        stops here is one that counts.
        """
        model = await self.session.get(ScheduleRun, run_id, with_for_update=True)
        if model is None:
            raise LookupError(f"Schedule run {run_id} no longer exists")
        if model.target_outcome is not None or model.status in {
            ScheduleRunStatus.COMPLETED.value,
            ScheduleRunStatus.TARGET_FAILED.value,
            ScheduleRunStatus.CANCELLED.value,
            ScheduleRunStatus.DEAD_LETTERED.value,
        }:
            return False
        model.status = ScheduleRunStatus.DEAD_LETTERED.value
        model.error_type = error_type
        model.completed_at = datetime.now(timezone.utc)
        await self.session.flush()
        return True

    async def transition_target_outcome(
        self,
        *,
        target_kind: str,
        target_run_id: str,
        status: ScheduleRunStatus,
        completed_at: datetime | None,
        error_type: str | None = None,
    ) -> ScheduleRunEntity | None:
        """Apply one target outcome, using the state transition as its idempotency gate.

        Once recorded, an outcome is final -- with one exception. A workflow run
        that failed can be retried from its failed step under the same run id,
        and when it then finishes it reports again, later. That second report
        replaces the failure: left as TARGET_FAILED, the schedule shows a run
        that in fact succeeded, and its breaker counts it toward deactivation.
        """
        if status not in {
            ScheduleRunStatus.COMPLETED,
            ScheduleRunStatus.TARGET_FAILED,
            ScheduleRunStatus.CANCELLED,
        }:
            raise ValueError(f"Invalid target outcome status: {status.value}")
        completed_at = _as_utc(completed_at)

        model = await self.session.scalar(
            select(ScheduleRun)
            .where(
                ScheduleRun.target_kind == target_kind,
                ScheduleRun.target_run_id == target_run_id,
            )
            .with_for_update()
        )
        if model is None:
            return None
        if model.target_outcome is not None:
            if not _is_retried_workflow_outcome(
                model, target_kind=target_kind, status=status, completed_at=completed_at
            ):
                return None
            model.target_outcome = status.value
            model.error_type = error_type
            model.completed_at = completed_at
            await self.session.flush()
            return model.to_entity()

        if model.status in {
            ScheduleRunStatus.COMPLETED.value,
            ScheduleRunStatus.TARGET_FAILED.value,
            ScheduleRunStatus.CANCELLED.value,
        }:
            model.target_outcome = model.status
            await self.session.flush()
            return model.to_entity()
        if model.status not in {
            ScheduleRunStatus.PROCESSING.value,
            ScheduleRunStatus.DISPATCHED.value,
        }:
            return None

        model.target_outcome = status.value
        model.error_type = error_type
        model.error_code = None
        model.completed_at = completed_at or datetime.now(timezone.utc)
        await self.session.flush()
        return model.to_entity()

    async def consecutive_terminal_failures(
        self, schedule_id: UUID, *, since: datetime | None = None, user_id=None
    ) -> int:
        """Length of the current failure streak, counted back from the newest run.

        Bounded: this runs on *every* run completion over an append-only
        ledger, so unbounded it paid for the schedule's whole history each time.
        ``user_id`` narrows it to one member's runs (a PER_MEMBER enrolment).

        The window is safe because of what the caller does with the number: it
        compares against a threshold of five, and ``schedule_max_consecutive_
        failures`` is validated at startup to be no deeper than the scan, so the
        count can never be truncated below a threshold it would have reached.

        **The streak has no time component, deliberately.** Five failures over
        five months trip the breaker exactly as five over five minutes do, and
        an old success arbitrarily far back still resets it. A decay window was
        considered and rejected: the alternative is a schedule that fires
        monthly, fails every single time for a year, and is never deactivated
        because no window ever holds enough failures at once. "Consecutive" is
        the property the owner is told about in the deactivation email, and it
        is the one that is actually true of the schedule. The cost is that a
        rarely-firing schedule takes a long wall-clock time to trip -- which is
        the correct amount of patience for something that rarely fires.

        Two kinds of row are not the schedule's doing and are passed over. A
        FILTERED run is an event the filter skipped -- not a failure, and not a
        success either; left in the scan, a schedule that skips most events
        would push its real failures out of the window. A fire dead-lettered
        because no decision provider answered, or because the deployment has
        none, is the deployment's failure, not the schedule's: no owner can fix
        it, and counting it would deactivate every filtered schedule at once.
        The operator hears of it instead, from
        ``schedule.filter.dead_lettered.degraded``. So is a fire the upgrade found
        waiting too long to start, and failed rather than replayed.

        ``since`` is when a person last reactivated the schedule: runs that
        completed before it belong to the streak that paused it, which the
        reactivation forgave.
        """
        after_reset = [] if since is None else [ScheduleRun.completed_at > since]
        if user_id is not None:
            after_reset.append(ScheduleRun.user_id == user_id)
        rows = (
            await self.session.execute(
                select(ScheduleRun.status, ScheduleRun.target_outcome)
                .where(
                    ScheduleRun.schedule_id == schedule_id,
                    ScheduleRun.completed_at.is_not(None),
                    *after_reset,
                    ScheduleRun.status != ScheduleRunStatus.FILTERED.value,
                    or_(
                        ScheduleRun.error_type.is_(None),
                        ScheduleRun.error_type.not_in(NOT_COUNTED_BY_BREAKER),
                    ),
                )
                .order_by(ScheduleRun.completed_at.desc(), ScheduleRun.id.desc())
                .limit(_BREAKER_SCAN_LIMIT)
            )
        ).all()
        failures = 0
        for dispatch_status, target_outcome in rows:
            effective_status = target_outcome or dispatch_status
            if effective_status in {
                ScheduleRunStatus.COMPLETED.value,
                ScheduleRunStatus.CANCELLED.value,
            }:
                break
            if effective_status in {
                ScheduleRunStatus.TARGET_FAILED.value,
                ScheduleRunStatus.DEAD_LETTERED.value,
            }:
                failures += 1
        return failures

    async def create_redrive(
        self,
        *,
        schedule_id: UUID,
        run_id: UUID,
        redriven_by_user_id: UUID | None,
        required_user_id: UUID | None = None,
    ) -> tuple[ScheduleRunEntity, bool] | None:
        source_query = select(ScheduleRun).where(
            ScheduleRun.id == run_id,
            ScheduleRun.schedule_id == schedule_id,
        )
        if required_user_id is not None:
            source_query = source_query.where(ScheduleRun.user_id == required_user_id)
        source = await self.session.scalar(source_query.with_for_update())
        if source is None:
            return None
        existing = await self.session.scalar(
            select(ScheduleRun).where(ScheduleRun.redrive_of_run_id == source.id)
        )
        if existing is not None:
            return existing.to_entity(), False
        effective_status = source.target_outcome or source.status
        if effective_status not in {
            ScheduleRunStatus.FAILED.value,
            ScheduleRunStatus.DEAD_LETTERED.value,
            ScheduleRunStatus.TARGET_FAILED.value,
        }:
            return None
        # As whoever asked for it again, never borrowing the first person's
        # access; an automatic retry, as that person. Once their account is
        # gone nobody is left to run it as, the schedule's owner least of all.
        user_id = redriven_by_user_id or source.user_id
        if user_id is None:
            return None
        redrive = ScheduleRun(
            schedule_id=schedule_id,
            user_id=user_id,
            source_event_id=f"{REDRIVE_EVENT_PREFIX}{source.id}",
            status=ScheduleRunStatus.PROCESSING.value,
            attempts=0,
            target_kind=source.target_kind,
            target_run_id=str(uuid7()),
            payload=source.payload or {},
            fire_metadata=source.fire_metadata or {},
            llm_output=source.llm_output or {},
            source_occurred_at=source.source_occurred_at,
            redrive_of_run_id=source.id,
            redriven_by_user_id=redriven_by_user_id,
        )
        self.session.add(redrive)
        await self.session.flush()
        return redrive.to_entity(), True

    async def list_for_schedule(
        self,
        schedule_id: UUID,
        *,
        limit: int = 100,
        user_id: UUID | None = None,
        status: ScheduleRunStatus | None = None,
        skipped: bool | None = None,
    ) -> list[ScheduleRunEntity]:
        """Newest first. `status` matches what a run reports -- its target's
        outcome once there is one -- and `skipped` keeps only, or leaves out,
        the events the filter skipped."""
        stmt = select(ScheduleRun).where(ScheduleRun.schedule_id == schedule_id)
        if user_id is not None:
            stmt = stmt.where(ScheduleRun.user_id == user_id)
        if status is not None:
            stmt = stmt.where(
                func.coalesce(ScheduleRun.target_outcome, ScheduleRun.status)
                == status.value
            )
        if skipped is not None:
            filtered = ScheduleRun.status == ScheduleRunStatus.FILTERED.value
            stmt = stmt.where(filtered if skipped else ~filtered)
        rows = await self.session.scalars(
            stmt.order_by(ScheduleRun.created_at.desc(), ScheduleRun.id.desc()).limit(
                limit
            )
        )
        return [row.to_entity() for row in rows.all()]


def _as_utc(value: datetime | None) -> datetime | None:
    """A target's finish time, aware.

    Workflow run times are stored with their zone now (migration 0052), so a
    terminal event published since carries an aware ``completed_at``. Events
    published before it carried a naive one -- UTC wall time -- and those
    outlive the deploy: a stream entry still pending in the consumer group, an
    older replica publishing during the rollout. Left naive, comparing one
    with the recorded time raised, and storing it let the database read it in
    the server's local zone. So a naive time is still read as UTC here.
    """
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


def _is_retried_workflow_outcome(
    model: ScheduleRun,
    *,
    target_kind: str,
    status: ScheduleRunStatus,
    completed_at: datetime | None,
) -> bool:
    """A failed workflow run's later, different outcome, after a retry.

    Workflow only: an agent conversation is not retried under the same id.
    Strictly later, so a redelivered copy of the original failure -- or an
    out-of-order one -- cannot flip a recorded outcome back and forth. A failed
    retry leaves the failure as it was.
    """
    return (
        target_kind == "WORKFLOW"
        and model.target_outcome == ScheduleRunStatus.TARGET_FAILED.value
        and status is not ScheduleRunStatus.TARGET_FAILED
        and completed_at is not None
        and model.completed_at is not None
        and completed_at > model.completed_at
    )
