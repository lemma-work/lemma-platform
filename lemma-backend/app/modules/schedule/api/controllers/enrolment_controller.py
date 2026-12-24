"""Members turning a per-member schedule on and off for themselves."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from app.core.api.dependencies import UoWDep
from app.core.authorization.dependencies import PodContextDep
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.schedule.api.dependencies import ScheduleIdDep
from app.modules.schedule.api.schemas.schedule_schemas import (
    EnrolmentListResponse,
    EnrolmentResponse,
    ScheduleDetailResponse,
)
from app.modules.schedule.domain.kinds import ScheduleKind
from app.modules.schedule.repositories.enrolment_repository import (
    EnrolmentRepository,
)
from app.modules.schedule.services.enrolments import EnrolmentService

router = APIRouter(
    prefix="/pods/{pod_id}/schedules/{schedule_name}/enrolments", tags=["Schedules"]
)


async def with_enrolments(
    responses: list[ScheduleDetailResponse],
    uow: SqlAlchemyUnitOfWork,
    user_id: UUID | None,
) -> list[ScheduleDetailResponse]:
    """Say, for each per-member schedule, whether it runs for the caller and
    for how many members."""
    ids = [r.id for r in responses if r.kind == ScheduleKind.PER_MEMBER.value]
    if not ids:
        return responses
    enrolments = EnrolmentRepository(uow)
    counts = await enrolments.counts(ids)
    mine = await enrolments.of_member(ids, user_id) if user_id is not None else {}
    shown: list[ScheduleDetailResponse] = []
    for response in responses:
        if response.id not in ids:
            shown.append(response)
            continue
        own = mine.get(response.id)
        shown.append(
            response.model_copy(
                update={
                    "enrolled_count": counts.get(response.id, 0),
                    "my_enrolment": (
                        EnrolmentResponse.model_validate(own) if own else None
                    ),
                }
            )
        )
    return shown


async def _service(pod_id: UUID, schedule_id: UUID, uow: SqlAlchemyUnitOfWork):
    service = EnrolmentService(uow)
    schedule = await service.schedules.get(schedule_id)
    if schedule is None or schedule.pod_id != pod_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
        )
    return service


@router.get(
    "",
    response_model=EnrolmentListResponse,
    operation_id="schedule.enrolment.list",
)
async def list_enrolments(
    pod_id: UUID, schedule_id: ScheduleIdDep, ctx: PodContextDep, uow: UoWDep
) -> EnrolmentListResponse:
    """Who has a per-member schedule on: everyone, for those who may change
    it; only yourself, for everyone else."""
    service = await _service(pod_id, schedule_id, uow)
    items = [
        EnrolmentResponse.model_validate(item)
        for item in await service.listed(schedule_id, ctx)
    ]
    return EnrolmentListResponse(
        items=[
            item
            if item.user_id == ctx.user_id
            # Which of their accounts somebody else uses is their own business.
            else item.model_copy(update={"pod_account_id": None})
            for item in items
        ]
    )


@router.put(
    "/me",
    response_model=EnrolmentResponse,
    operation_id="schedule.enrolment.turn_on",
)
async def turn_on_for_me(
    pod_id: UUID,
    schedule_id: ScheduleIdDep,
    ctx: PodContextDep,
    uow: UoWDep,
    pod_account_id: Annotated[
        UUID | None,
        Query(
            description=(
                "For one that listens for an event: which of your own accounts in "
                "the pod it listens through. Omitted: the one it used before, else "
                "your default for its connector. Never somebody else's, nor one "
                "shared with the pod."
            )
        ),
    ] = None,
) -> EnrolmentResponse:
    """Turn a per-member schedule on for yourself: it runs as you, with your
    accounts, at every fire from now on. One that listens for an event listens
    on your own account, and is refused until you have connected one."""
    service = await _service(pod_id, schedule_id, uow)
    enrolment = await service.turn_on(schedule_id, ctx, pod_account_id=pod_account_id)
    await uow.commit()
    return EnrolmentResponse.model_validate(enrolment)


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="schedule.enrolment.turn_off",
)
async def turn_off_for_me(
    pod_id: UUID, schedule_id: ScheduleIdDep, ctx: PodContextDep, uow: UoWDep
) -> None:
    """Turn a per-member schedule off for yourself. Others' stay on."""
    service = await _service(pod_id, schedule_id, uow)
    await service.turn_off(schedule_id, ctx)
    await uow.commit()
