"""Schedule module dependencies."""

from functools import lru_cache
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Path, Request, status

from app.core.api.dependencies import UoWDep, get_uow_factory
from app.core.authorization.dependencies import PodContextDep
from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.modules.schedule.repositories.schedule_filters import own_schedule_named
from app.modules.schedule.repositories.schedule_repository import ScheduleRepository
from app.modules.schedule.services.schedule_naming import schedule_id_in
from app.modules.schedule.services.schedule_service import ScheduleService
from app.modules.schedule.services.webhook_schedule_matcher import (
    WebhookScheduleMatcher,
)
from app.modules.schedule.services.webhook_handler import WebhookHandler
from app.modules.schedule.contracts.webhook_source import WebhookSourceRegistry


def get_schedule_service(uow: UoWDep) -> ScheduleService:
    """Provide schedule service.

    The webhook registry comes in here because this is the one factory every
    creator of a schedule reaches -- the API, pod-bundle import, surface
    lifecycle -- so a WEBHOOK schedule is checked against the sources this
    deployment actually accepts no matter which door it arrives through.
    """
    return ScheduleService(uow=uow, webhook_sources=get_webhook_source_registry())


def get_webhook_handler(
    uow_factory: UnitOfWorkFactory = Depends(get_uow_factory),
) -> WebhookHandler:
    """Provide the webhook handler in factory mode.

    Factory rather than a live ``UoWDep``: the handler holds a connection only
    for its schedule lookup, and the Redis enqueue plus outbox write that follow
    run with nothing checked out. On an inbound webhook the request rate belongs
    to the sender, so this is where a held connection hurts most.
    """

    def _matcher(uow) -> WebhookScheduleMatcher:
        return WebhookScheduleMatcher(schedule_repository=ScheduleRepository(uow=uow))

    return WebhookHandler(matcher_factory=_matcher, uow_factory=uow_factory)


@lru_cache(maxsize=1)
def get_webhook_source_registry() -> WebhookSourceRegistry:
    """The sources this deployment accepts on `POST /webhooks/{source}`.

    Cached: the registry is a lookup table of stateless plugins, and rebuilding
    it per delivery would reach the Composio SDK client on a path whose rate an
    external sender chooses.
    """
    from app.modules.connectors.contracts.webhook_sources import (
        default_webhook_sources,
    )

    return default_webhook_sources()


def get_current_user_id(request: Request) -> UUID:
    """Get current user ID from request state."""
    # Assuming verify_auth middleware/dependency has run
    return request.state.user.id


ScheduleServiceDep = Annotated[ScheduleService, Depends(get_schedule_service)]
WebhookHandlerDep = Annotated[WebhookHandler, Depends(get_webhook_handler)]
WebhookSourceRegistryDep = Annotated[
    WebhookSourceRegistry, Depends(get_webhook_source_registry)
]


async def schedule_id_in_path(
    pod_id: UUID,
    ctx: PodContextDep,
    uow: UoWDep,
    schedule_name: Annotated[
        str,
        Path(
            description=(
                "The schedule's name. Its id is accepted too, and is the only "
                "way to address one the platform made for itself."
            )
        ),
    ],
) -> UUID:
    """The id of the schedule a path names.

    Only finds it. What the caller may do with it is each route's own check,
    the same whichever way it was addressed; ``ctx`` is here so that only a
    member gets this far.
    """
    del ctx
    schedule_id = schedule_id_in(schedule_name)
    if schedule_id is None:
        schedule_id = await uow.session.scalar(
            own_schedule_named(pod_id, schedule_name)
        )
    if schedule_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
        )
    return schedule_id


ScheduleIdDep = Annotated[UUID, Depends(schedule_id_in_path)]
