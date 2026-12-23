"""Cross-cutting validation for schedule mutations."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from app.core.authorization.context import Context
from app.modules.schedule.domain.schedule import ScheduleEntity, ScheduleType
from app.modules.schedule.services.schedule_kinds import (
    kind_implied_by_visibility,
    resolve_update_kind,
)
from app.modules.schedule.services.schedule_ownership import (
    refuse_resuming_for_a_leaver,
)
from app.modules.schedule.services.time_schedule_policy import (
    refuse_new_time_schedule_filter,
    validated_time_schedule_config,
)

if TYPE_CHECKING:
    from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork


DatastoreUpdateCheck = Callable[[ScheduleEntity, Context | None], Awaitable[None]]


def is_explicit_reactivation(existing, updated, update_data: dict) -> bool:
    return bool(
        updated and update_data.get("is_active") is True and not existing.is_active
    )


async def _settle_kind(
    existing: ScheduleEntity, update_data: dict[str, object], *, ctx: Context | None
) -> None:
    """The kind this update leaves the schedule with, refused if not allowed."""
    if implied := kind_implied_by_visibility(existing, update_data, ctx):
        update_data["kind"] = implied
    await resolve_update_kind(existing, update_data, ctx=ctx)
    if update_data.get("kind") is not None:
        update_data["kind"] = str(update_data["kind"]).upper()


async def validate_schedule_update_policies(
    existing: ScheduleEntity,
    update_data: dict,
    *,
    ctx: Context | None,
    require_datastore_update: DatastoreUpdateCheck,
    session: object | None = None,
    uow: SqlAlchemyUnitOfWork | None = None,
) -> None:
    """Refuse an update the schedule's type does not allow.

    ``session`` is forwarded so the TIME branch can hand the pooled connection
    back across its cron walk; see `validated_time_schedule_config`. ``uow``
    lets the pod's plan set the frequency floor.

    It also refuses a kind or visibility the kind does not allow, and records
    who paused it when a person turns it off.
    """
    await _settle_kind(existing, update_data, ctx=ctx)
    if uow is not None:
        await refuse_resuming_for_a_leaver(existing, update_data, ctx=ctx, uow=uow)
    if update_data.get("is_active") is False and existing.is_active:
        update_data["paused_by_user_id"] = ctx.user_id if ctx is not None else None
    if existing.schedule_type == ScheduleType.TIME:
        refuse_new_time_schedule_filter(
            existing.filter_instruction, existing.filter_output_schema, update_data
        )
    if existing.schedule_type == ScheduleType.TIME and (
        "config" in update_data or update_data.get("is_active") is True
    ):
        await validated_time_schedule_config(
            update_data.get("config", existing.config),
            session=session,
            uow=uow,
            pod_id=existing.pod_id,
        )
    if existing.schedule_type == ScheduleType.DATASTORE:
        await require_datastore_update(existing.model_copy(update=update_data), ctx)
