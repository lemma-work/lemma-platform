"""A PER_MEMBER webhook schedule's subscriptions: one on each member's own account.

The schedule itself subscribes to nothing. It says which connector, which event
and which filter; turning it on makes the subscription on the member's own
account, and their enrolment holds it (``provider_trigger_id``). An event is
then one member's: it names the subscription, and runs the schedule once, as
them.

- **Whose account.** Only the member's own, on a connector where each member
  uses theirs (``schedule_connector_policy.require_the_members_own``). An event
  that reaches the whole pod at once -- a Slack channel, a GitHub installation
  -- would run once for every member, so it is refused.
- **Editing the filter.** The editor's own subscription is made first, so a
  filter the provider refuses is refused to them; everybody else's follow as
  ``schedule.member_resubscribe`` items, and each keeps the old one until then.
- **Another event** is something else to read on their account, so everybody's
  is paused until they turn it on again (``NEEDS_YOUR_SETUP``).
- **Letting go.** Turning it off, leaving the pod, an edit and a delete all
  write a ``schedule.drop_trigger`` item in their own transaction. The item
  drops the subscription only if nothing else holds it.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol
from uuid import UUID, uuid7

from sqlalchemy import select

from app.core.authorization.context import Context
from app.core.infrastructure.db.transaction_locks import connection_released
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.core.infrastructure.work import SYSTEM_NAMESPACE, WorkWriter
from app.modules.schedule.domain.enrolment import EnrolmentEntity, as_member
from app.modules.schedule.domain.errors import (
    ScheduleChangedMeanwhileError,
    ScheduleNotFoundError,
    ScheduleValidationError,
)
from app.modules.schedule.domain.interfaces import ExternalScheduleWriter
from app.modules.schedule.domain.kinds import PauseReason, ScheduleKind
from app.modules.schedule.domain.schedule import (
    MCP_EVENT_SOURCE,
    ScheduleEntity,
    authored_config,
)
from app.modules.schedule.infrastructure.models.schedule import Schedule
from app.modules.schedule.repositories.enrolment_repository import (
    EndedTrigger,
    EnrolmentRepository,
)
from app.modules.schedule.repositories.schedule_repository import ScheduleRepository
from app.modules.schedule.services import trigger_resubscription as resub
from app.modules.schedule.services.paused_notice import stage_paused_notice
from app.modules.schedule.services.schedule_connector_policy import (
    ConnectorResolve,
    require_connector_use,
)
from app.modules.schedule.work.kinds import (
    SCHEDULE_DROP_TRIGGER,
    SCHEDULE_MEMBER_RESUBSCRIBE,
    DropTrigger,
    MemberResubscribe,
    schedule_namespace,
)


class _Service(Protocol):
    """What of the schedule service these writes use."""

    uow: SqlAlchemyUnitOfWork
    schedule_repository: ScheduleRepository
    external_schedule_writer: ExternalScheduleWriter


def listens_per_member(schedule: ScheduleEntity) -> bool:
    return (
        schedule.kind == ScheduleKind.PER_MEMBER.value
        and schedule.listens_through_connector
    )


def _listens_for(schedule: ScheduleEntity) -> tuple[object, ...]:
    """What a member's subscription is made from, besides their account."""
    return (
        schedule.pod_connector_slug,
        schedule.connector_trigger_id,
        authored_config(schedule.config),
    )


def _event_of(schedule: ScheduleEntity) -> tuple[object, ...]:
    """Which event it is, whatever the filter on it."""
    config = schedule.config or {}
    return (
        schedule.pod_connector_slug,
        schedule.connector_trigger_id,
        (config.get("source"), config.get("event"))
        if schedule.listens_to_mcp
        else None,
    )


def _new_instance(
    schedule: ScheduleEntity, member: UUID, pod_account_id: UUID | None
) -> EnrolmentEntity:
    assert schedule.pod_id is not None
    return EnrolmentEntity(
        id=uuid7(),
        schedule_id=schedule.id,
        user_id=member,
        pod_id=schedule.pod_id,
        pod_account_id=pod_account_id,
    )


async def _subscribe(
    mine: EnrolmentEntity, schedule: ScheduleEntity, service: _Service
) -> EnrolmentEntity:
    """``mine`` with a new subscription on its account. The request's connection
    is handed back meanwhile: an MCP server proves our callback while we wait."""
    asked = as_member(schedule, mine.model_copy(update={"provider_trigger_id": None}))
    async with connection_released(service.uow.session):
        made = await service.external_schedule_writer.create_provider_trigger(asked)
    if made.provider_trigger_id is None:
        raise ScheduleValidationError(
            "This event reaches the whole space at once, not each member's own "
            "account, so it cannot run for each member. Make it a TEAM schedule"
        )
    return mine.model_copy(update={"provider_trigger_id": made.provider_trigger_id})


async def _let_go(
    mine: EnrolmentEntity, schedule: ScheduleEntity, service: _Service
) -> None:
    """Drop a subscription made for a write that then did not happen."""
    async with connection_released(service.uow.session):
        await resub.drop_subscription(
            as_member(schedule, mine), service.external_schedule_writer
        )


async def create_listening(
    schedule: ScheduleEntity, service: _Service
) -> ScheduleEntity:
    """Write a schedule that listens through a connector, subscribed first.

    A PER_MEMBER one subscribes its author's own instance. ``schedule`` comes pinned to the author's account. The pin is theirs, so it
    goes to their enrolment and the schedule keeps none. One created off (a
    bundle's) is only written: nobody has turned it on.
    """
    if not listens_per_member(schedule):
        return await resub.create_listening(schedule, service)
    definition = schedule.model_copy(
        update={"pod_account_id": None, "config": authored_config(schedule.config)}
    )
    if not schedule.is_active:
        return await service.schedule_repository.create(definition)
    mine = await _subscribe(
        _new_instance(schedule, schedule.user_id, schedule.pod_account_id),
        definition,
        service,
    )
    written = False
    try:
        created = await service.schedule_repository.create(definition)
        await _write(mine, created, service.uow)
        written = True
    finally:
        if not written:
            await _let_go(mine, definition, service)
    return created


async def _write(
    mine: EnrolmentEntity, schedule: ScheduleEntity, uow: SqlAlchemyUnitOfWork
) -> EnrolmentEntity:
    assert schedule.pod_id is not None
    return await EnrolmentRepository(uow).turn_on(
        schedule_id=schedule.id,
        user_id=mine.user_id,
        pod_id=schedule.pod_id,
        pod_account_id=mine.pod_account_id,
        provider_trigger_id=mine.provider_trigger_id,
    )


async def turn_on_listening(
    schedule: ScheduleEntity,
    service: _Service,
    ctx: Context,
    *,
    pod_account_id: UUID | None = None,
    resolve: ConnectorResolve | None = None,
) -> EnrolmentEntity:
    """On for the caller, listening through their own account.

    ``pod_account_id`` says which of theirs; without it, the one it already
    listened through while that is still theirs, else their default. With no
    account, the connector's own refusal says how to connect one.
    """
    assert ctx.user_id is not None
    enrolments = EnrolmentRepository(service.uow)
    current = await enrolments.get(schedule.id, ctx.user_id)
    asked = pod_account_id or (current.pod_account_id if current else None)
    bound = await require_connector_use(
        schedule.model_copy(update={"user_id": ctx.user_id, "pod_account_id": asked}),
        ctx,
        service.uow,
        resolve=resolve,
    )
    if pod_account_id is not None and bound.pod_account_id != pod_account_id:
        raise ScheduleValidationError(
            "That is not one of your own accounts for this connector in this space"
        )
    if (
        current is not None
        and current.is_active
        and current.provider_trigger_id is not None
        and current.pod_account_id == bound.pod_account_id
    ):
        return current
    mine = await _subscribe(
        _new_instance(schedule, ctx.user_id, bound.pod_account_id), schedule, service
    )
    written: EnrolmentEntity | None = None
    try:
        # Held, so an edit or a second turn-on either sees this or is seen by it.
        latest = await service.schedule_repository.get_for_update(schedule.id)
        if latest is None:
            raise ScheduleNotFoundError()
        if _listens_for(latest) != _listens_for(schedule):
            raise ScheduleChangedMeanwhileError()
        before = await enrolments.get_for_update(schedule.id, ctx.user_id)
        written = await _write(mine, latest, service.uow)
    finally:
        if written is None:
            await _let_go(mine, schedule, service)
    await _drop_replaced(before, written, latest, service.uow)
    return written


async def _drop_replaced(
    before: EnrolmentEntity | None,
    after: EnrolmentEntity,
    schedule: ScheduleEntity,
    uow: SqlAlchemyUnitOfWork,
) -> None:
    old = before.provider_trigger_id if before is not None else None
    if old is not None and old != after.provider_trigger_id:
        await _drop_later(WorkWriter.of(uow), [old], mcp=schedule.listens_to_mcp)


async def _drop_later(work: WorkWriter, triggers: Iterable[str], *, mcp: bool) -> None:
    for trigger in triggers:
        await work.add(
            SCHEDULE_DROP_TRIGGER,
            # Not the pod's: a deleted pod takes its own queue with it.
            SYSTEM_NAMESPACE,
            DropTrigger(provider_trigger_id=trigger, mcp=mcp),
        )


async def drop_ended(
    uow: SqlAlchemyUnitOfWork,
    ended: list[EndedTrigger],
    *,
    work: WorkWriter | None = None,
) -> None:
    """Drop, once this commits, the subscriptions of instances just ended."""
    if not ended:
        return
    source = Schedule.config["source"].astext
    listens_to_mcp = {
        schedule_id: trigger_id is None and named == MCP_EVENT_SOURCE
        for schedule_id, trigger_id, named in (
            await uow.session.execute(
                select(Schedule.id, Schedule.connector_trigger_id, source).where(
                    Schedule.id.in_({schedule_id for schedule_id, _ in ended})
                )
            )
        ).all()
    }
    for schedule_id, trigger in ended:
        await _drop_later(
            work or WorkWriter.of(uow),
            [trigger],
            mcp=listens_to_mcp.get(schedule_id, False),
        )


async def drop_all_of(schedule: ScheduleEntity, uow: SqlAlchemyUnitOfWork) -> None:
    """Every member's subscription, for a schedule about to be deleted."""
    if schedule.kind != ScheduleKind.PER_MEMBER.value:
        return
    held = await EnrolmentRepository(uow).for_schedule(schedule.id)
    await _drop_later(
        WorkWriter.of(uow),
        [one.provider_trigger_id for one in held if one.provider_trigger_id],
        mcp=schedule.listens_to_mcp,
    )


async def update_listening(
    existing: ScheduleEntity,
    update_data: dict[str, object],
    service: _Service,
    *,
    caller_id: UUID | None,
) -> ScheduleEntity | None:
    """Write an edit, and bring what it listens with into step: its one
    subscription, or each member's."""
    if not listens_per_member(existing):
        return await resub.update_schedule_resubscribing(
            existing, update_data, service, caller_id=caller_id
        )
    if isinstance(update_data.get("config"), dict):
        update_data["config"] = authored_config(update_data["config"])  # type: ignore[arg-type]
    candidate = existing.model_copy(update=update_data)
    if not candidate.listens_through_connector:
        raise ScheduleValidationError(
            "A schedule that listens through a connector keeps listening "
            "through it. Make a new schedule to listen for something else."
        )
    if _listens_for(candidate) == _listens_for(existing):
        return await service.schedule_repository.update(existing.id, **update_data)
    if _event_of(candidate) != _event_of(existing):
        updated = await service.schedule_repository.update(existing.id, **update_data)
        await _ask_everybody_again(existing, service.uow)
        return updated
    mine = await _subscribe_the_editor(candidate, service, caller_id)
    updated = None
    try:
        locked = await service.schedule_repository.get_for_update(existing.id)
        if locked is not None and _listens_for(locked) != _listens_for(existing):
            raise ScheduleChangedMeanwhileError()
        updated = await service.schedule_repository.update(existing.id, **update_data)
    finally:
        if updated is None and mine is not None:
            await _let_go(mine, candidate, service)
    if updated is None:
        return None
    if mine is not None:
        await _replace_trigger(mine, updated, service.uow)
    await _resubscribe_the_others(
        updated, service.uow, besides=mine.user_id if mine is not None else None
    )
    return updated


async def _subscribe_the_editor(
    candidate: ScheduleEntity, service: _Service, caller_id: UUID | None
) -> EnrolmentEntity | None:
    """The editor's own instance on the new filter, when they have it on."""
    if caller_id is None:
        return None
    own = await EnrolmentRepository(service.uow).get(candidate.id, caller_id)
    if own is None or not own.is_active:
        return None
    return await _subscribe(own, candidate, service)


async def _resubscribe_the_others(
    schedule: ScheduleEntity, uow: SqlAlchemyUnitOfWork, *, besides: UUID | None
) -> None:
    work = WorkWriter.of(uow)
    for one in await EnrolmentRepository(uow).for_schedule(schedule.id):
        if one.is_active and one.user_id != besides:
            await work.add(
                SCHEDULE_MEMBER_RESUBSCRIBE,
                schedule_namespace(schedule.pod_id),
                MemberResubscribe(schedule_id=schedule.id, user_id=one.user_id),
            )


async def _replace_trigger(
    mine: EnrolmentEntity, schedule: ScheduleEntity, uow: SqlAlchemyUnitOfWork
) -> bool:
    """Swap an instance's subscription for the one just made. False when the
    member has turned it off, or moved it to another account, meanwhile."""
    enrolments = EnrolmentRepository(uow)
    current = await enrolments.get_for_update(schedule.id, mine.user_id)
    if (
        current is None
        or not current.is_active
        or current.pod_account_id != mine.pod_account_id
    ):
        assert mine.provider_trigger_id is not None
        await _drop_later(
            WorkWriter.of(uow), [mine.provider_trigger_id], mcp=schedule.listens_to_mcp
        )
        return False
    await enrolments.set_trigger(schedule.id, mine.user_id, mine.provider_trigger_id)
    await _drop_replaced(current, mine, schedule, uow)
    return True


async def _ask_everybody_again(
    schedule: ScheduleEntity, uow: SqlAlchemyUnitOfWork
) -> None:
    """Pause every instance until its member turns it on for the new event."""
    enrolments = EnrolmentRepository(uow)
    held = await enrolments.for_schedule(schedule.id)
    reason = PauseReason.NEEDS_YOUR_SETUP.value
    paused = await enrolments.pause_all(schedule.id, reason=reason)
    await _drop_later(
        WorkWriter.of(uow),
        [one.provider_trigger_id for one in held if one.provider_trigger_id],
        mcp=schedule.listens_to_mcp,
    )
    for one in held:
        await enrolments.set_trigger(schedule.id, one.user_id, None)
    for member in paused:
        await _tell(schedule, member, uow, reason=reason)


async def _tell(
    schedule: ScheduleEntity,
    member: UUID,
    uow: SqlAlchemyUnitOfWork,
    *,
    reason: str,
    work: WorkWriter | None = None,
) -> None:
    await stage_paused_notice(
        uow,
        schedule_id=schedule.id,
        user_id=member,
        pod_id=schedule.pod_id,
        schedule_type=schedule.schedule_type,
        reason=reason,
        work=work,
    )


async def pause_for_setup(
    uow: SqlAlchemyUnitOfWork,
    asked: MemberResubscribe,
    *,
    work: WorkWriter | None = None,
) -> None:
    """Their subscription could not be made for the new filter: paused, and told."""
    schedule = await ScheduleRepository(uow=uow).get(asked.schedule_id)
    reason = PauseReason.NEEDS_YOUR_SETUP.value
    if schedule is not None and await EnrolmentRepository(uow).pause(
        asked.schedule_id, asked.user_id, reason=reason
    ):
        await _tell(schedule, asked.user_id, uow, reason=reason, work=work)


async def resubscribe_member(asked: MemberResubscribe, service: _Service) -> None:
    """Make one member's subscription for the schedule's filter as it is now."""
    schedule = await service.schedule_repository.get(asked.schedule_id)
    enrolments = EnrolmentRepository(service.uow)
    own = await enrolments.get(asked.schedule_id, asked.user_id)
    if schedule is None or own is None or not own.is_active:
        return
    mine = await _subscribe(own, schedule, service)
    latest = await service.schedule_repository.get_for_update(schedule.id)
    if latest is None or _listens_for(latest) != _listens_for(schedule):
        # Edited again since; that edit wrote an item of its own.
        assert mine.provider_trigger_id is not None
        await _drop_later(
            WorkWriter.of(service.uow),
            [mine.provider_trigger_id],
            mcp=schedule.listens_to_mcp,
        )
        return
    await _replace_trigger(mine, latest, service.uow)


__all__ = [
    "create_listening",
    "drop_all_of",
    "drop_ended",
    "listens_per_member",
    "pause_for_setup",
    "resubscribe_member",
    "turn_on_listening",
    "update_listening",
]
