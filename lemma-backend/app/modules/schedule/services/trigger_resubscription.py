"""Keeping a webhook schedule's remote subscription in step with its config.

A connector trigger's config is the subscription's filter: Composio is told
which repository, label or inbox to watch when the subscription is made. An
update that changed the config and left the subscription alone kept the
schedule firing on the old filter. Two keys in the stored config are also not
the author's -- `provider_trigger_id`, and the routing key a local binder such
as GitHub's writes -- and an author's update never carries them, so writing
the config back as sent dropped them: the schedule stopped routing, and delete
no longer knew what to unsubscribe. Nor may an update *add* them: they are
dropped from whatever is sent, on every schedule (`PROVISIONED_CONFIG_KEYS`).

A subscription is made through the schedule's pod connector, as its owner:
whatever the connector resolves to for them. Whoever changes what a schedule
does becomes its owner (`schedule_ownership.py`), on their own use of the
connector, so an owner change is a new subscription too -- made as the new
owner, even on an unchanged filter. Otherwise a per-member connector would keep
delivering the previous owner's events to a schedule that runs as somebody
else.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.core.infrastructure.db.transaction_locks import connection_released
from app.core.log.log import get_logger
from app.modules.schedule.domain.errors import (
    ScheduleAccessDeniedError,
    ScheduleChangedMeanwhileError,
    ScheduleInfrastructureError,
    ScheduleValidationError,
)
from app.modules.schedule.domain.interfaces import (
    ExternalScheduleWriter,
    ScheduleConfig,
)
from app.modules.schedule.domain.schedule import ScheduleEntity, authored_config

logger = get_logger(__name__)


class _RowWriter(Protocol):
    async def create(self, entity: ScheduleEntity) -> ScheduleEntity: ...

    async def get_for_update(self, schedule_id: UUID) -> ScheduleEntity | None: ...

    async def update(
        self, schedule_id: UUID, **kwargs: object
    ) -> ScheduleEntity | None: ...


class _AfterCommit(Protocol):
    @property
    def session(self) -> object: ...

    def after_commit(self, callback: Callable[[], Awaitable[object]]) -> None: ...


@dataclass(frozen=True)
class SubscriptionSwap:
    """The subscription a schedule had, and the one made for its new config."""

    old: ScheduleEntity
    new: ScheduleEntity


async def resubscribe_for_new_config(
    existing: ScheduleEntity,
    update_data: dict[str, object],
    writer: ExternalScheduleWriter,
) -> SubscriptionSwap | None:
    """Rewrite ``update_data["config"]`` so it still routes; make a new
    subscription when the filter or the owner changed.

    Returns the swap when a remote subscription was made, so the caller can
    drop whichever one loses. ``None`` means nothing remote changed.
    """
    sent = update_data.get("config")
    owner = update_data.get("user_id", existing.user_id)
    owner_changes = owner != existing.user_id
    if not isinstance(sent, dict):
        if not (owner_changes and existing.listens_through_connector):
            return None
        sent = existing.config
    authored: ScheduleConfig = authored_config(sent)
    if not existing.listens_through_connector:
        update_data["config"] = authored
        return None
    if authored == authored_config(existing.config) and not owner_changes:
        update_data["config"] = dict(existing.config)
        return None
    candidate = existing.model_copy(update={"config": authored, "user_id": owner})
    if not candidate.listens_through_connector:
        # The old subscription would be left renewing on the author's
        # account with nothing routed to it, and delete could no longer find it.
        raise ScheduleValidationError(
            "A schedule that listens through a connector keeps listening "
            "through it. Make a new schedule to listen for something else."
        )
    provisioned = await writer.create_provider_trigger(candidate)
    config = dict(authored)
    provisioned.apply_to(config)
    update_data["config"] = config
    if provisioned.provider_trigger_id in (
        None,
        # The provider answered with the one it already has -- the same account
        # and filter, under a new owner -- so there is no old one to drop.
        existing.config.get("provider_trigger_id"),
    ):
        return None
    return SubscriptionSwap(
        old=existing, new=candidate.model_copy(update={"config": config})
    )


async def resubscribe_on_reactivation(
    existing: ScheduleEntity,
    update_data: dict[str, object],
    writer: ExternalScheduleWriter,
    *,
    caller_id: UUID | None = None,
) -> ScheduleEntity | None:
    """Subscribe again when a schedule that lost its subscription is turned
    back on; the schedule with its new routing key, or None.

    A schedule listening through an account is turned off with its
    subscription dropped when it can no longer listen -- its author left the
    pod, or the server stopped renewing it. Turning it on again without a new
    subscription would show it active with nothing that could ever reach it.
    It is the author's account, so it is the author's to turn back on.
    """
    if (
        update_data.get("is_active") is not True
        or existing.is_active
        or not existing.listens_to_mcp
        or existing.config.get("provider_trigger_id")
    ):
        return None
    if caller_id is not None and caller_id != existing.user_id:
        raise ScheduleAccessDeniedError(
            "This schedule listens through its author's account, so only its "
            "author can turn it back on."
        )
    config = authored_config(
        update_data["config"]
        if isinstance(update_data.get("config"), dict)
        else existing.config
    )
    candidate = existing.model_copy(update={"config": config})
    provisioned = await writer.create_provider_trigger(candidate)
    provisioned.apply_to(config)
    update_data["config"] = config
    return candidate.model_copy(update={"config": config})


async def drop_subscription(
    schedule: ScheduleEntity, writer: ExternalScheduleWriter
) -> None:
    """Best effort. A subscription left behind delivers events that no schedule
    matches, because routing is by the provider id the row no longer holds."""
    try:
        await writer.delete_provider_trigger(schedule)
    except ScheduleInfrastructureError, ScheduleValidationError:
        logger.warning(
            "schedule.trigger_resubscription.drop.degraded",
            schedule_id=str(schedule.id),
            exc_info=True,
        )


class _Writes(Protocol):
    """The three things of the schedule service an update touches."""

    @property
    def schedule_repository(self) -> _RowWriter: ...

    @property
    def external_schedule_writer(self) -> ExternalScheduleWriter: ...

    @property
    def uow(self) -> _AfterCommit: ...


async def create_listening(
    schedule: ScheduleEntity, service: _Writes
) -> ScheduleEntity:
    """Write a schedule that listens through an account, subscribed first.

    Subscribed before the row is written, with the request's connection handed
    back: an MCP server proves our callback while we wait, and that challenge
    needs a connection of its own. Holding one here while waiting for another
    is how a busy pool starves itself. Nothing the provider is told depends on
    the row, so nothing is lost by the order -- and a row that then fails to
    write drops the subscription it was given.
    """
    writer, uow = service.external_schedule_writer, service.uow
    try:
        async with connection_released(uow.session):
            provisioned = await writer.create_provider_trigger(schedule)
    except Exception as exc:
        logger.debug("schedule.trigger_resubscription.create.propagated", exc_info=True)
        raise ScheduleValidationError(
            f"Failed to create external schedule: {exc}"
        ) from exc
    # A source needing no subscription still supplies a routing key.
    provisioned.apply_to(schedule.config)
    created: ScheduleEntity | None = None
    try:
        created = await service.schedule_repository.create(schedule)
    finally:
        if created is None and provisioned.provider_trigger_id:
            async with connection_released(uow.session):
                await drop_subscription(schedule, writer)
    return created


async def _refuse_if_no_longer_whose_it_was(
    existing: ScheduleEntity, rows: _RowWriter
) -> None:
    """Hold the row, and refuse if its owner or kind moved since it was read.

    Who may make this edit, and whom the schedule runs as after it, was decided
    from ``existing``, read without a lock and before the provider calls above.
    An owner making it personal meanwhile would otherwise have it taken over by
    an edit that was only allowed while it was the team's.
    """
    current = await rows.get_for_update(existing.id)
    if current is not None and (current.user_id, current.kind) != (
        existing.user_id,
        existing.kind,
    ):
        raise ScheduleChangedMeanwhileError()


async def update_schedule_resubscribing(
    existing: ScheduleEntity,
    update_data: dict[str, object],
    service: _Writes,
    *,
    caller_id: UUID | None = None,
) -> ScheduleEntity | None:
    """Write the row, swapping its remote subscription if the filter changed.

    The new subscription is made before the row is written, so a provider that
    refuses the new config refuses the update and the old one keeps firing. The
    old one is dropped only after the commit: dropping it first and then failing
    to commit would leave the row pointing at a subscription that is gone. Both
    provider calls hand the request's pooled connection back while they run.
    """
    writer, uow = service.external_schedule_writer, service.uow
    async with connection_released(uow.session):
        swap = await resubscribe_for_new_config(existing, update_data, writer)
        # A reactivation has no old subscription to drop, only a new one.
        made = (
            await resubscribe_on_reactivation(
                existing, update_data, writer, caller_id=caller_id
            )
            if swap is None
            else None
        )
    updated: ScheduleEntity | None = None
    try:
        await _refuse_if_no_longer_whose_it_was(existing, service.schedule_repository)
        updated = await service.schedule_repository.update(existing.id, **update_data)
    finally:
        fresh = swap.new if swap is not None else made
        if fresh is not None and updated is None:
            async with connection_released(uow.session):
                await drop_subscription(fresh, writer)
    if swap is not None and updated is not None:
        old = swap.old
        uow.after_commit(lambda: drop_subscription(old, writer))
    return updated
