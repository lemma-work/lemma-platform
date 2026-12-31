"""Members' own instances of PER_MEMBER schedules (``domain/kinds.py``)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from uuid import UUID, uuid7

from sqlalchemy import Row, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.schedule.domain.enrolment import EnrolmentEntity
from app.modules.schedule.infrastructure.models.enrolment import ScheduleEnrolment


#: An enrolment is one member of one pod, so a definition has at most as many
#: as the pod has members. Far above any pod's size; a bound, not a page.
MAX_ENROLMENTS = 10_000


#: ``(schedule_id, provider_trigger_id)`` of an instance that no longer listens.
EndedTrigger = tuple[UUID, str]


def _held(rows: Iterable[Row[tuple[UUID, str | None]]]) -> list[EndedTrigger]:
    return [(schedule_id, trigger) for schedule_id, trigger in rows if trigger]


class EnrolmentRepository:
    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow
        self.session = uow.session

    async def get(self, schedule_id: UUID, user_id: UUID) -> EnrolmentEntity | None:
        row = await self.session.scalar(
            select(ScheduleEnrolment).where(
                ScheduleEnrolment.schedule_id == schedule_id,
                ScheduleEnrolment.user_id == user_id,
            )
        )
        return row.to_entity() if row is not None else None

    async def get_for_update(
        self, schedule_id: UUID, user_id: UUID
    ) -> EnrolmentEntity | None:
        row = await self.session.scalar(
            select(ScheduleEnrolment)
            .where(
                ScheduleEnrolment.schedule_id == schedule_id,
                ScheduleEnrolment.user_id == user_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return row.to_entity() if row is not None else None

    async def turn_on(
        self,
        *,
        schedule_id: UUID,
        user_id: UUID,
        pod_id: UUID,
        pod_account_id: UUID | None = None,
        provider_trigger_id: str | None = None,
    ) -> EnrolmentEntity:
        """On for this member, creating it if they never had it.

        A webhook schedule's comes with the member's account it listens through
        and the subscription just made on it.

        Turning it on forgives the failures before it, as resuming a schedule
        does -- also for a member who left and came back, whose enrolment is
        new but whose old runs are still in the ledger.
        """
        now = datetime.now(timezone.utc)
        stmt = (
            insert(ScheduleEnrolment)
            .values(
                id=uuid7(),
                schedule_id=schedule_id,
                user_id=user_id,
                pod_id=pod_id,
                is_active=True,
                failures_reset_at=now,
                pod_account_id=pod_account_id,
                provider_trigger_id=provider_trigger_id,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_update(
                constraint="uq_schedule_enrolments_schedule_user",
                set_={
                    "is_active": True,
                    "paused_reason": None,
                    "consecutive_failures": 0,
                    "failures_reset_at": now,
                    "pod_account_id": pod_account_id,
                    "provider_trigger_id": provider_trigger_id,
                    "updated_at": now,
                },
            )
            .returning(ScheduleEnrolment)
        )
        row = (await self.session.execute(stmt)).scalar_one()
        return row.to_entity()

    async def turn_off(self, schedule_id: UUID, user_id: UUID) -> bool:
        """Off by the member's own choice: no reason, nothing to tell.

        One the platform had already paused becomes theirs too, so it stops
        saying the platform's reason.
        """
        changed = await self.session.execute(
            update(ScheduleEnrolment)
            .where(
                ScheduleEnrolment.schedule_id == schedule_id,
                ScheduleEnrolment.user_id == user_id,
                or_(
                    ScheduleEnrolment.is_active.is_(True),
                    ScheduleEnrolment.paused_reason.is_not(None),
                ),
            )
            .values(
                is_active=False,
                paused_reason=None,
                provider_trigger_id=None,
                updated_at=datetime.now(timezone.utc),
            )
            .returning(ScheduleEnrolment.id)
        )
        return changed.first() is not None

    async def set_trigger(
        self, schedule_id: UUID, user_id: UUID, provider_trigger_id: str | None
    ) -> None:
        """What this member's instance listens with now, or that it does not."""
        await self.session.execute(
            update(ScheduleEnrolment)
            .where(
                ScheduleEnrolment.schedule_id == schedule_id,
                ScheduleEnrolment.user_id == user_id,
            )
            .values(provider_trigger_id=provider_trigger_id)
        )

    async def pause(self, schedule_id: UUID, user_id: UUID, *, reason: str) -> bool:
        """The platform turns one member's enrolment off. False if it already was."""
        changed = await self.session.execute(
            update(ScheduleEnrolment)
            .where(
                ScheduleEnrolment.schedule_id == schedule_id,
                ScheduleEnrolment.user_id == user_id,
                ScheduleEnrolment.is_active.is_(True),
            )
            .values(
                is_active=False,
                paused_reason=reason,
                updated_at=datetime.now(timezone.utc),
            )
            .returning(ScheduleEnrolment.id)
        )
        return changed.first() is not None

    async def pause_all(self, schedule_id: UUID, *, reason: str) -> list[UUID]:
        """Every active enrolment off, saying why; the members it reached."""
        rows = await self.session.execute(
            update(ScheduleEnrolment)
            .where(
                ScheduleEnrolment.schedule_id == schedule_id,
                ScheduleEnrolment.is_active.is_(True),
            )
            .values(
                is_active=False,
                paused_reason=reason,
                updated_at=datetime.now(timezone.utc),
            )
            .returning(ScheduleEnrolment.user_id)
        )
        return [user_id for (user_id,) in rows.all()]

    async def end(self, schedule_id: UUID, user_id: UUID) -> list[EndedTrigger]:
        """Gone: the member left the pod. Their instance is theirs, not owed to
        anyone. The subscription it held, for the caller to drop."""
        rows = await self.session.execute(
            delete(ScheduleEnrolment)
            .where(
                ScheduleEnrolment.schedule_id == schedule_id,
                ScheduleEnrolment.user_id == user_id,
            )
            .returning(
                ScheduleEnrolment.schedule_id, ScheduleEnrolment.provider_trigger_id
            )
        )
        return _held(rows.all())

    async def end_all_in_pod(
        self, pod_id: UUID, user_id: UUID, *, turned_on_before: datetime
    ) -> list[EndedTrigger]:
        """Gone from every schedule of the pod they had turned on by then. The
        subscriptions those held, for the caller to drop."""
        rows = await self.session.execute(
            delete(ScheduleEnrolment)
            .where(
                ScheduleEnrolment.pod_id == pod_id,
                ScheduleEnrolment.user_id == user_id,
                func.coalesce(
                    ScheduleEnrolment.failures_reset_at, ScheduleEnrolment.created_at
                )
                <= turned_on_before,
            )
            .returning(
                ScheduleEnrolment.schedule_id, ScheduleEnrolment.provider_trigger_id
            )
        )
        return _held(rows.all())

    async def active_members(self, schedule_id: UUID) -> list[UUID]:
        """Whom a fire of the definition runs for, oldest enrolment first."""
        rows = await self.session.scalars(
            select(ScheduleEnrolment.user_id)
            .where(
                ScheduleEnrolment.schedule_id == schedule_id,
                ScheduleEnrolment.is_active.is_(True),
            )
            .order_by(ScheduleEnrolment.created_at, ScheduleEnrolment.id)
            .limit(MAX_ENROLMENTS)
        )
        return list(rows.all())

    async def for_schedule(self, schedule_id: UUID) -> list[EnrolmentEntity]:
        rows = await self.session.scalars(
            select(ScheduleEnrolment)
            .where(ScheduleEnrolment.schedule_id == schedule_id)
            .order_by(ScheduleEnrolment.created_at, ScheduleEnrolment.id)
            .limit(MAX_ENROLMENTS)
        )
        return [row.to_entity() for row in rows.all()]

    async def counts(self, schedule_ids: list[UUID]) -> dict[UUID, int]:
        """Active enrolments per schedule, for lists."""
        if not schedule_ids:
            return {}
        rows = await self.session.execute(
            select(ScheduleEnrolment.schedule_id, func.count())
            .where(
                ScheduleEnrolment.schedule_id.in_(schedule_ids),
                ScheduleEnrolment.is_active.is_(True),
            )
            .group_by(ScheduleEnrolment.schedule_id)
        )
        return {schedule_id: int(count) for schedule_id, count in rows.all()}

    async def of_member(
        self, schedule_ids: list[UUID], user_id: UUID
    ) -> dict[UUID, EnrolmentEntity]:
        """This member's own enrolment on each schedule that has one."""
        if not schedule_ids:
            return {}
        rows = await self.session.scalars(
            select(ScheduleEnrolment).where(
                ScheduleEnrolment.schedule_id.in_(schedule_ids),
                ScheduleEnrolment.user_id == user_id,
            )
        )
        return {row.schedule_id: row.to_entity() for row in rows.all()}

    async def set_consecutive_failures(
        self, schedule_id: UUID, user_id: UUID, count: int
    ) -> None:
        await self.session.execute(
            update(ScheduleEnrolment)
            .where(
                ScheduleEnrolment.schedule_id == schedule_id,
                ScheduleEnrolment.user_id == user_id,
            )
            .values(consecutive_failures=count)
        )


__all__ = ["EndedTrigger", "EnrolmentRepository"]
