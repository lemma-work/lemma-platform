"""Stopping a function run: ``POST .../runs/{run_id}/cancel``.

Mostly for a delayed run (``run_at``) that is no longer wanted: cancelled
before its time, its ``function.run`` item finds it no longer PENDING and
never starts it. A run already executing is cancelled too, and its sandbox is
asked to stop (``function.cancel``), best effort.

Whoever started the run may cancel it with ``function.execute``, the right
they started it with; anybody else's run takes ``function.update``.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, status

from app.core.api.dependencies import CurrentUser, UoWDep
from app.core.authorization.context import ResourceRef, ResourceType
from app.core.authorization.dependencies import PodContextDep
from app.core.authorization.permissions import Permissions
from app.modules.function.api.dependencies import (
    FunctionResourceViewerDep,
    FunctionServiceDep,
)
from app.modules.function.api.schemas.function_schemas import FunctionRunResponse
from app.modules.function.domain.errors import (
    FunctionConflictError,
    FunctionRunNotFoundError,
)
from app.modules.function.infrastructure.execution_repository import (
    FunctionExecutionRepository,
)

router = APIRouter(
    prefix="/pods/{pod_id}/functions",
    tags=["Functions"],
    redirect_slashes=False,
)


@router.post(
    "/{function_name}/runs/{run_id}/cancel",
    response_model=FunctionRunResponse,
    status_code=status.HTTP_200_OK,
    operation_id="function.run.cancel",
    summary="Cancel Run",
    description=(
        "Cancel a run that has not finished. A delayed run cancelled before "
        "its `run_at` never starts. Your own run takes function.execute; "
        "anybody else's takes function.update. A finished run is a 409."
    ),
    dependencies=[FunctionResourceViewerDep],
)
async def cancel_run(
    pod_id: UUID,
    function_name: str,
    run_id: UUID,
    function_service: FunctionServiceDep,
    user: CurrentUser,
    ctx: PodContextDep,
    uow: UoWDep,
) -> FunctionRunResponse:
    """Cancel a function run."""
    run = await function_service.get_run(
        pod_id, function_name, run_id, user.id, ctx=ctx
    )
    own = run.user_id is not None and run.user_id == user.id
    await ctx.require(
        Permissions.FUNCTION_EXECUTE if own else Permissions.FUNCTION_UPDATE,
        ResourceRef(
            resource_type=ResourceType.FUNCTION,
            resource_id=run.function_id,
            pod_id=pod_id,
        ),
    )
    cancelled = await FunctionExecutionRepository(uow).cancel_open(
        run_id, error="Function run was cancelled before it finished"
    )
    if not cancelled:
        raise FunctionConflictError(
            f"Run {run_id} has already finished ({run.status})."
        )
    await uow.commit()
    after = await function_service.run_repository.get_run(run_id)
    if after is None:
        raise FunctionRunNotFoundError(f"Run {run_id} not found")
    return FunctionRunResponse.model_validate(after)
