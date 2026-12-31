"""The provider calls behind members' own subscriptions, as work items.

``schedule.drop_trigger`` drops a subscription its holder let go of;
``schedule.member_resubscribe`` makes one member's again after the schedule's
filter changed. Both are written by the transaction that decided them
(``services/member_triggers.py``), so neither is lost with a request.
"""

from __future__ import annotations

from app.core.infrastructure.work import (
    DeadContext,
    JobContext,
    WorkClass,
    WorkMode,
    WorkRegistry,
)
from app.core.infrastructure.work import (
    registry as default_registry,
)
from app.modules.schedule.work.kinds import (
    SCHEDULE_DROP_TRIGGER,
    SCHEDULE_MEMBER_RESUBSCRIBE,
    DropTrigger,
    MemberResubscribe,
)


async def drop_trigger(ctx: JobContext, payload: DropTrigger) -> None:
    from app.modules.connectors.contracts.mcp_events import unsubscribe_from_mcp_event
    from app.modules.connectors.contracts.triggers import delete_trigger_subscription
    from app.modules.schedule.repositories.listening_queries import (
        subscription_is_held,
    )

    async with ctx.checkpoint() as uow:
        held = await subscription_is_held(uow.session, payload.provider_trigger_id)
    if held:
        return
    drop = unsubscribe_from_mcp_event if payload.mcp else delete_trigger_subscription
    await drop(payload.provider_trigger_id)


async def member_resubscribe(ctx: JobContext, payload: MemberResubscribe) -> None:
    from app.modules.connectors.contracts.pod_connectors import ConnectorDomainError
    from app.modules.connectors.contracts.triggers import ConnectorInfrastructureError
    from app.modules.schedule.api.dependencies import get_schedule_service
    from app.modules.schedule.domain.errors import ScheduleValidationError
    from app.modules.schedule.services.member_triggers import (
        pause_for_setup,
        resubscribe_member,
    )

    try:
        async with ctx.checkpoint() as uow:
            await resubscribe_member(payload, get_schedule_service(uow))
    except ConnectorInfrastructureError:
        raise
    except ScheduleValidationError, ConnectorDomainError:
        # The provider or the connector said no, and would again.
        async with ctx.complete_work() as uow:
            await pause_for_setup(uow, payload, work=ctx.writer(uow))


async def on_resubscribe_dead(ctx: DeadContext) -> None:
    """Out of tries: say so, rather than go on with the filter it replaced."""
    from app.modules.schedule.services.member_triggers import pause_for_setup

    try:
        payload = MemberResubscribe.model_validate(ctx.item.payload)
    except ValueError:
        return
    await pause_for_setup(ctx.uow, payload, work=ctx.work)


def register_member_trigger_work(registry: WorkRegistry) -> None:
    registry.handler(
        kind=SCHEDULE_DROP_TRIGGER,
        cls=WorkClass.AUTOMATION,
        mode=WorkMode.JOB,
        payload=DropTrigger,
    )(drop_trigger)
    registry.handler(
        kind=SCHEDULE_MEMBER_RESUBSCRIBE,
        cls=WorkClass.AUTOMATION,
        mode=WorkMode.JOB,
        payload=MemberResubscribe,
        on_dead=on_resubscribe_dead,
    )(member_resubscribe)


register_member_trigger_work(default_registry)
