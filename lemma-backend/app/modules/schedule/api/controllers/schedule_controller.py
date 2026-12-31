"""Schedule API controller."""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.core.api.dependencies import UoWDep
from app.core.api.deprecation import note_deprecated_use
from app.core.api.pagination import parse_uuid_page_token
from app.core.authorization.context import Context, ResourceRef
from app.core.authorization.dependencies import PodContextDep, require_pod_membership
from app.core.authorization.permissions import Permissions
from app.modules.connectors.contracts.deprecations import (
    ACCOUNT_ADDRESSING_SUNSET,
    ACCOUNT_ID_REPLACEMENT,
)
from app.modules.connectors.contracts.pod_connectors import pod_connector_for_account
from app.modules.schedule.api.dependencies import (
    ScheduleIdDep,
    ScheduleServiceDep,
    get_current_user_id,
)
from app.modules.schedule.api.schemas.schedule_schemas import (
    CreateScheduleRequest,
    ScheduleDetailResponse,
    ListeningResponse,
    ScheduleListResponse,
    UpdateScheduleRequest,
    ScheduleResponse,
    ScheduleRunListResponse,
    ScheduleRunResponse,
    TriggerSkipListResponse,
    TriggerSkipReason,
    TriggerSkipResponse,
)
from app.modules.schedule.api.controllers.enrolment_controller import (
    with_enrolments,
)
from app.modules.schedule.domain.schedule import (
    MCP_EVENT_SOURCE,
    ScheduleCreateEntity,
    ScheduleEntity,
    ScheduleRunStatus,
    ScheduleType,
    ScheduleUpdateEntity,
)

router = APIRouter(prefix="/pods/{pod_id}/schedules", tags=["Schedules"])


async def _schedule_detail_response(
    schedule, service, ctx: Context
) -> ScheduleDetailResponse:
    [response] = await with_enrolments(
        await _with_listening(
            [
                ScheduleDetailResponse(
                    **ScheduleResponse.model_validate(schedule).model_dump(),
                    allowed_actions=schedule.allowed_actions,
                )
            ]
        ),
        service.uow,
        ctx.user_id,
    )
    return response


async def _with_listening(
    responses: list[ScheduleDetailResponse],
) -> list[ScheduleDetailResponse]:
    """Say, for each schedule on an MCP server's event, whether it is still
    hearing from the server. Without it a schedule whose subscription lapsed
    reads exactly like one that is working and has had no events."""
    from app.modules.connectors.contracts.mcp_events import mcp_listening_states

    wanted = {
        response.id: str(response.config.get("provider_trigger_id"))
        for response in responses
        if response.config.get("source") == MCP_EVENT_SOURCE
        and response.config.get("provider_trigger_id")
    }
    if not wanted:
        return responses
    states = await mcp_listening_states(
        list(wanted.values()), now=datetime.now(timezone.utc)
    )
    shown: list[ScheduleDetailResponse] = []
    for response in responses:
        state = states.get(wanted.get(response.id, ""))
        if state is None:
            shown.append(response)
            continue
        shown.append(
            response.model_copy(
                update={
                    "listening": ListeningResponse(
                        state=(
                            "pending"
                            if not state.granted
                            else "lapsed"
                            if state.lapsed
                            else "retrying"
                            if state.renew_failures
                            else "listening"
                        ),
                        last_error=state.last_error,
                        last_event_at=state.last_event_at,
                        refresh_before=state.refresh_before,
                        server=state.server,
                    )
                }
            )
        )
    return shown


@router.post(
    "",
    response_model=ScheduleDetailResponse,
    status_code=status.HTTP_201_CREATED,
    operation_id="schedule.create",
)
async def create_schedule(
    pod_id: UUID,
    request: CreateScheduleRequest,
    service: ScheduleServiceDep,
    ctx: PodContextDep,
    uow: UoWDep,
    http_request: Request,
    response: Response,
    current_user_id: UUID = Depends(get_current_user_id),
):
    """Create a new pod schedule."""
    await ctx.require(Permissions.SCHEDULE_CREATE, ResourceRef.pod(pod_id))
    pinned = None
    if request.account_id is not None and request.pod_connector is None:
        # The account it named stays the one it listens through (pinned),
        # not whichever of the owner's accounts is their default.
        binding = await pod_connector_for_account(
            uow, ctx, pod_id=pod_id, account_id=request.account_id
        )
        request.pod_connector, pinned = binding.slug, binding.pod_account_id
        note_deprecated_use(
            http_request,
            response,
            use="schedule.create.account_id",
            replacement=ACCOUNT_ID_REPLACEMENT,
            sunset=ACCOUNT_ADDRESSING_SUNSET,
        )
    schedule_create_data = {
        "user_id": current_user_id,
        "pod_id": pod_id,
        "name": request.name,
        "schedule_type": request.schedule_type,
        "agent_name": request.agent_name,
        "workflow_name": request.workflow_name,
        "config": request.config,
        "instruction": request.instruction,
        "pod_connector_slug": request.pod_connector,
        "pod_account_id": pinned,
        "connector_trigger_id": request.connector_trigger_id,
        "filter_instruction": request.filter_instruction,
        "filter_output_schema": request.filter_output_schema,
        "include_outside_rows": request.include_outside_rows,
        "created_by_workload_id": _acting_workload_id(ctx, pod_id),
    }
    if request.visibility is not None:
        schedule_create_data["visibility"] = request.visibility
    if request.kind is not None:
        schedule_create_data["kind"] = request.kind
    schedule_create = ScheduleCreateEntity(**schedule_create_data)
    schedule = await service.create_schedule(schedule_create, ctx=ctx)
    schedule = await service.get_schedule(schedule.id, ctx=ctx) or schedule
    return await _schedule_detail_response(schedule, service, ctx)


@router.get(
    "",
    response_model=ScheduleListResponse,
    operation_id="schedule.list",
    dependencies=[require_pod_membership("list schedules", enumerates=True)],
)
async def list_schedules(
    pod_id: UUID,
    service: ScheduleServiceDep,
    ctx: PodContextDep,
    uow: UoWDep,
    schedule_type: Optional[ScheduleType] = None,
    is_active: Optional[bool] = None,
    agent_name: str | None = None,
    workflow_name: str | None = None,
    name: str | None = None,
    limit: int = 100,
    page_token: str | None = None,
) -> ScheduleListResponse:
    """List pod schedules."""
    cursor = parse_uuid_page_token(page_token)
    schedules, next_cursor = await service.list_schedules(
        schedule_type=schedule_type,
        is_active=is_active,
        pod_id=pod_id,
        agent_name=agent_name,
        workflow_name=workflow_name,
        name=name,
        limit=limit,
        cursor=cursor,
        ctx=ctx,
    )
    # The read is done -- hand the pooled connection back before building and
    # serializing the response below. `uow` is the same request-scoped unit of
    # work `service` used (FastAPI caches `UoWDep` per request), so this just
    # ends the read-only transaction the repository call above opened; nothing
    # in this handler writes. Left uncommitted, the connection stays checked
    # out through `ScheduleDetailResponse.model_validate` and FastAPI's
    # `response_model` serialization below, exactly the shape
    # `_release_after_authorization` (app/core/authorization/dependencies.py)
    # fixes for the context-building step that runs before this handler.
    items = await with_enrolments(
        [ScheduleDetailResponse.model_validate(t) for t in schedules], uow, ctx.user_id
    )
    await uow.commit()
    return ScheduleListResponse(
        items=await _with_listening(items),
        limit=limit,
        next_page_token=str(next_cursor) if next_cursor else None,
    )


@router.get(
    "/{schedule_name}/runs",
    response_model=ScheduleRunListResponse,
    operation_id="schedule.run.list",
)
async def list_schedule_runs(
    pod_id: UUID,
    schedule_id: ScheduleIdDep,
    service: ScheduleServiceDep,
    ctx: PodContextDep,
    limit: int = 100,
    status: Optional[ScheduleRunStatus] = Query(
        None,
        description=(
            "Only runs that report this status -- the target's outcome once "
            "there is one."
        ),
    ),
    skipped: Optional[bool] = Query(
        None,
        description=(
            "true: only events the schedule's filter skipped. false: leave them "
            "out, which is what a busy webhook schedule's history usually needs. "
            "Omitted: both."
        ),
    ),
) -> ScheduleRunListResponse:
    # Straight to the run service: the schedule service only passed it along.
    runs = await service.run_service.list_schedule_runs(
        pod_id=pod_id,
        schedule_id=schedule_id,
        ctx=ctx,
        limit=max(1, min(limit, 1000)),
        status=status,
        skipped=skipped,
    )
    return ScheduleRunListResponse(
        items=[ScheduleRunResponse.model_validate(item) for item in runs],
        limit=max(1, min(limit, 1000)),
    )


@router.get(
    "/{schedule_name}/skips",
    response_model=TriggerSkipListResponse,
    operation_id="schedule.skip.list",
)
async def list_schedule_skips(
    pod_id: UUID,
    schedule_id: ScheduleIdDep,
    service: ScheduleServiceDep,
    ctx: PodContextDep,
    limit: int = Query(50, ge=1, le=500),
    page_token: str | None = None,
) -> TriggerSkipListResponse:
    """What the trigger let pass without firing -- e.g. the changes of a bulk
    write or an import it is set to skip -- newest first."""
    skips, next_page_token = await service.run_service.list_trigger_skips(
        pod_id=pod_id,
        schedule_id=schedule_id,
        ctx=ctx,
        limit=limit,
        page_token=page_token,
    )
    return TriggerSkipListResponse(
        items=[
            TriggerSkipResponse(
                id=skip.id,
                reason=TriggerSkipReason(skip.reason),
                first=skip.first,
                last=skip.last,
                count=skip.count,
                at=skip.at,
            )
            for skip in skips
        ],
        limit=limit,
        next_page_token=next_page_token,
    )


@router.post(
    "/{schedule_name}/runs",
    response_model=ScheduleRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="schedule.run.create",
    responses={
        404: {"description": "No such schedule in this pod."},
        409: {
            "description": "The schedule is paused, has no target, is full, or has reached its daily ceiling."
        },
        422: {
            "description": "A WEBHOOK or DATASTORE schedule, which has no event to carry."
        },
    },
)
async def create_schedule_run(
    pod_id: UUID,
    schedule_id: ScheduleIdDep,
    service: ScheduleServiceDep,
    ctx: PodContextDep,
) -> ScheduleRunResponse:
    """Start one run of a TIME schedule now, outside its timing.

    Takes no body. The run carries what the schedule's own firing would, is
    held to the same daily ceiling and `max_concurrent_runs`, and its target
    is started by the same job, so the run answers `PROCESSING` until it is
    handed over. It runs as the person asking, who must be able to change the
    schedule and run its target; its metadata says `manual: true` and who
    started it. Refused with 422 for a WEBHOOK or DATASTORE schedule, which
    has no event to carry, and with 409 while the schedule is paused, has no
    target, is full, or has reached its daily ceiling.
    """
    schedule_run = await service.run_service.start_manual_run(
        pod_id=pod_id, schedule_id=schedule_id, ctx=ctx
    )
    return ScheduleRunResponse.model_validate(schedule_run)


@router.post(
    "/{schedule_name}/runs/{run_id}/retry",
    response_model=ScheduleRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="schedule.run.retry",
)
async def retry_schedule_run(
    pod_id: UUID,
    schedule_id: ScheduleIdDep,
    run_id: UUID,
    service: ScheduleServiceDep,
    ctx: PodContextDep,
) -> ScheduleRunResponse:
    schedule_run = await service.retry_schedule_run(
        pod_id=pod_id,
        schedule_id=schedule_id,
        run_id=run_id,
        ctx=ctx,
    )
    return ScheduleRunResponse.model_validate(schedule_run)


@router.get(
    "/{schedule_name}",
    response_model=ScheduleDetailResponse,
    operation_id="schedule.get",
)
async def get_schedule(
    pod_id: UUID,
    schedule_id: ScheduleIdDep,
    service: ScheduleServiceDep,
    ctx: PodContextDep,
):
    """Get a schedule."""
    schedule = await service.get_schedule(schedule_id, ctx=ctx)
    if not schedule or schedule.pod_id != pod_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
        )
    await ctx.require(
        Permissions.SCHEDULE_READ, ResourceRef.schedule(pod_id, schedule_id)
    )

    return await _schedule_detail_response(schedule, service, ctx)


@router.patch(
    "/{schedule_name}",
    response_model=ScheduleDetailResponse,
    operation_id="schedule.update",
)
async def update_schedule(
    pod_id: UUID,
    schedule_id: ScheduleIdDep,
    request: UpdateScheduleRequest,
    service: ScheduleServiceDep,
    ctx: PodContextDep,
):
    """Update a schedule."""
    schedule = await service.get_schedule(schedule_id, ctx=ctx)
    if not schedule or schedule.pod_id != pod_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
        )
    await ctx.require(
        Permissions.SCHEDULE_UPDATE, ResourceRef.schedule(pod_id, schedule_id)
    )

    schedule_update = ScheduleUpdateEntity(
        config=request.config,
        name=request.name,
        agent_name=request.agent_name,
        workflow_name=request.workflow_name,
        instruction=request.instruction,
        filter_instruction=request.filter_instruction,
        filter_output_schema=request.filter_output_schema,
        include_outside_rows=request.include_outside_rows,
        is_active=request.is_active,
        visibility=request.visibility,
        kind=request.kind,
    )

    updated_schedule = await service.update_schedule(
        schedule_id, schedule_update, ctx=ctx
    )
    updated_schedule = (
        await service.get_schedule(schedule_id, ctx=ctx) or updated_schedule
    )
    return await _schedule_detail_response(updated_schedule, service, ctx)


@router.delete(
    "/{schedule_name}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="schedule.delete",
)
async def delete_schedule(
    pod_id: UUID,
    schedule_id: ScheduleIdDep,
    service: ScheduleServiceDep,
    ctx: PodContextDep,
):
    """Delete a schedule."""
    schedule = await service.get_schedule(schedule_id)
    if not schedule or schedule.pod_id != pod_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
        )
    if _deleting_own_agent_schedule(ctx, schedule, pod_id):
        await ctx.require(Permissions.SCHEDULE_CREATE, ResourceRef.pod(pod_id))
    else:
        await ctx.require(
            Permissions.SCHEDULE_DELETE, ResourceRef.schedule(pod_id, schedule_id)
        )

    await service.delete_schedule(schedule_id)
    return


def _acting_workload_id(ctx: Context, pod_id: UUID) -> UUID | None:
    """The agent acting for a person on this request: a named agent's id, or
    the pod's id for its default assistant, which is how its row is keyed.
    ``None`` for a person acting for themselves."""
    if ctx.is_assistant:
        return pod_id
    workload = ctx.workload
    if ctx.is_named_workload and workload is not None:
        return workload.workload_id
    return None


def _deleting_own_agent_schedule(
    ctx: Context, schedule: ScheduleEntity, pod_id: UUID
) -> bool:
    """Whether an agent is deleting a schedule it created, for the same person.

    ``schedule.delete`` is a destructive action no agent holds by default, so
    an agent that made a schedule -- to try something out, or by mistake --
    could not take it back without asking the person to approve the delete,
    and the pod kept both the schedule and the approval request. Undoing your
    own creation needs no more authority than making it did: the delete is
    authorized as ``schedule.create`` on the pod. Only for the same agent
    acting for the schedule's owner; anyone else's schedule keeps the gate.
    """
    acting = _acting_workload_id(ctx, pod_id)
    return (
        acting is not None
        and schedule.created_by_workload_id == acting
        and schedule.user_id == ctx.delegating_user_id
    )
