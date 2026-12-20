"""Members turning a PER_MEMBER schedule on and off for themselves.

An enrolment is a member's own instance of the definition: on, it runs at
every fire as them, with their accounts, and what it writes is theirs. Only
the member turns their own on -- nobody's personal account is ever used
because somebody else decided so. Turning it off is theirs too; the platform
pauses it with a reason (``PauseReason``), and leaving the pod ends it.

Who sees what: a member sees their own enrolment. Whoever may change the
definition (``schedule.update``) sees everyone's, as a list of who has it on
and why some are off -- not what their runs did.
"""

from __future__ import annotations

from uuid import UUID

from app.core.authorization.context import Context, ResourceRef, ResourceType
from app.core.authorization.permissions import Permissions
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.schedule.domain.enrolment import EnrolmentEntity
from app.modules.schedule.domain.errors import (
    ScheduleNotFoundError,
    ScheduleValidationError,
)
from app.modules.schedule.domain.kinds import ScheduleKind
from app.modules.schedule.domain.schedule import ScheduleEntity
from app.modules.schedule.repositories.enrolment_repository import (
    EnrolmentRepository,
)
from app.modules.schedule.repositories.schedule_repository import (
    ScheduleRepository,
)
from app.modules.schedule.services.schedule_target_policy import agent_execute_ref


async def enrol_author(
    uow: SqlAlchemyUnitOfWork, schedule: ScheduleEntity
) -> ScheduleEntity:
    """Whoever makes a per-member schedule has it on for themselves.

    They chose to make it, and their create already passed the same checks
    turning it on asks. Everybody else turns theirs on themselves.
    """
    if (
        schedule.kind == ScheduleKind.PER_MEMBER.value
        and schedule.is_active
        and schedule.pod_id is not None
    ):
        await EnrolmentRepository(uow).turn_on(
            schedule_id=schedule.id, user_id=schedule.user_id, pod_id=schedule.pod_id
        )
    return schedule


class EnrolmentService:
    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self.uow = uow
        self.enrolments = EnrolmentRepository(uow)
        self.schedules = ScheduleRepository(uow=uow)

    async def turn_on(self, schedule_id: UUID, ctx: Context) -> EnrolmentEntity:
        """On for the caller. They must be able to run its target themselves:
        otherwise every fire for them would only be skipped."""
        schedule, person = await self._per_member(schedule_id, ctx)
        await require_runs_as(schedule, ctx)
        assert schedule.pod_id is not None
        return await self.enrolments.turn_on(
            schedule_id=schedule.id, user_id=person, pod_id=schedule.pod_id
        )

    async def turn_off(self, schedule_id: UUID, ctx: Context) -> EnrolmentEntity | None:
        schedule, person = await self._per_member(schedule_id, ctx)
        await self.enrolments.turn_off(schedule.id, person)
        return await self.enrolments.get(schedule.id, person)

    async def mine(self, schedule_id: UUID, ctx: Context) -> EnrolmentEntity | None:
        schedule, person = await self._per_member(schedule_id, ctx)
        return await self.enrolments.get(schedule.id, person)

    async def listed(self, schedule_id: UUID, ctx: Context) -> list[EnrolmentEntity]:
        """Everyone's, for whoever may change it; otherwise only the caller's."""
        schedule, person = await self._per_member(schedule_id, ctx)
        if schedule.pod_id is not None and await ctx.can(
            Permissions.SCHEDULE_UPDATE,
            ResourceRef.schedule(schedule.pod_id, schedule.id),
        ):
            return await self.enrolments.for_schedule(schedule.id)
        own = await self.enrolments.get(schedule.id, person)
        return [own] if own is not None else []

    async def _per_member(
        self, schedule_id: UUID, ctx: Context
    ) -> tuple[ScheduleEntity, UUID]:
        schedule = await self.schedules.get(schedule_id, ctx=ctx)
        if schedule is None or schedule.is_internal:
            raise ScheduleNotFoundError()
        if schedule.kind != ScheduleKind.PER_MEMBER.value:
            raise ScheduleValidationError(
                "Only a schedule that runs for each member can be turned on for yourself"
            )
        if ctx.user_id is None:
            raise ScheduleValidationError(
                "Only a person turns a schedule on for themselves"
            )
        return schedule, ctx.user_id


async def require_runs_as(schedule: ScheduleEntity, ctx: Context) -> None:
    """The caller may run the definition's target as themselves."""
    if schedule.pod_id is None:
        return
    if schedule.agent_id is not None:
        await ctx.require(
            Permissions.AGENT_EXECUTE,
            agent_execute_ref(schedule.agent_id, pod_id=schedule.pod_id),
        )
    if schedule.workflow_id is not None:
        await ctx.require(
            Permissions.WORKFLOW_EXECUTE,
            ResourceRef(
                resource_type=ResourceType.WORKFLOW,
                resource_id=schedule.workflow_id,
                pod_id=schedule.pod_id,
            ),
        )


__all__ = ["EnrolmentService", "enrol_author", "require_runs_as"]
