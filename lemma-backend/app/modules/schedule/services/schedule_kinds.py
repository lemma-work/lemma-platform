"""What a schedule's kind allows, decided once for create and for update.

The kinds are in ``domain/kinds.py``. This module holds the rules that tie a
kind to the rest of the schedule:

- **Default.** A caller who names no kind gets what the schedule already was
  before kinds existed: ``PERSONAL`` when nobody else can see it, ``TEAM``
  otherwise -- or still ``PERSONAL`` when its author may not keep the team's
  schedules. Nothing is ever made ``PER_MEMBER`` without being asked.
- **Who.** Writing a ``TEAM`` or ``PER_MEMBER`` schedule takes
  ``schedule.update`` in the pod, not only ``schedule.create``.
- **Shape.** ``TEAM`` and ``PER_MEMBER`` are for the pod, so they cannot be
  PERSONAL-visible. ``PER_MEMBER`` is TIME, or a WEBHOOK that listens through
  a connector where each member uses their own account
  (``schedule_connector_policy.require_the_members_own``).
- **Changes.** ``PERSONAL`` and ``TEAM`` may become each other, when the person
  it runs as says so. ``PER_MEMBER``
  is fixed for life: its enrolments are people's own state, and turning it
  into one schedule would pick one of them to run as.
- **Editing.** Only its owner changes what a ``PERSONAL`` schedule does. A
  ``TEAM`` schedule's editor becomes its steward (``schedule_ownership``).
  A ``PER_MEMBER`` definition runs as each enrolled member, never as its
  editor, so editing it moves no authority.
"""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from app.core.authorization.context import (
    Context,
    ResourceRef,
    ResourceVisibility,
)
from app.core.authorization.permissions import Permissions
from app.modules.schedule.domain.errors import (
    ScheduleDomainError,
    ScheduleValidationError,
)
from app.modules.schedule.domain.kinds import PER_MEMBER_TYPES, ScheduleKind
from app.modules.schedule.domain.schedule import (
    ScheduleCreateEntity,
    ScheduleEntity,
)


class PersonalScheduleEditRefused(ScheduleDomainError):
    """Somebody other than its owner changed what a PERSONAL schedule does."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message, code="SCHEDULE_PERSONAL_EDIT_REFUSED", status_code=403
        )


def parse_kind(value: str | None) -> ScheduleKind | None:
    if value is None:
        return None
    try:
        return ScheduleKind(str(value).upper())
    except ValueError as exc:
        raise ScheduleValidationError(
            f"Invalid kind: {value}. Use PERSONAL, TEAM or PER_MEMBER"
        ) from exc


async def resolve_create_kind(
    schedule: ScheduleCreateEntity, ctx: Context | None
) -> str:
    """The kind a new schedule is stored with; visibility is already resolved.

    One the pod can see is the team's when its author may keep the team's
    schedules, and their own otherwise.
    """
    kind = parse_kind(schedule.kind)
    if kind is None:
        private = (
            schedule.is_internal
            or schedule.visibility == ResourceVisibility.PERSONAL.value
        )
        shared = not private and await _keeps_shared(schedule.pod_id, ctx)
        kind = ScheduleKind.TEAM if shared else ScheduleKind.PERSONAL
    else:
        await require_shared_kind(kind, pod_id=schedule.pod_id, ctx=ctx)
    validate_kind_shape(
        kind,
        schedule_type=str(schedule.schedule_type),
        visibility=schedule.visibility,
        listens_through_connector=bool(schedule.pod_connector_slug),
    )
    return kind.value


async def _keeps_shared(pod_id: UUID | None, ctx: Context | None) -> bool:
    if pod_id is None or ctx is None:
        return True
    return await ctx.can(Permissions.SCHEDULE_UPDATE, ResourceRef.pod(pod_id))


async def require_shared_kind(
    kind: ScheduleKind, *, pod_id: UUID | None, ctx: Context | None
) -> None:
    """Writing a schedule for other people takes ``schedule.update``.

    A PER_MEMBER instruction runs with the access of everyone who turned it
    on, so owning the definition is not enough: a member who could only make
    their own would otherwise rewrite what runs as an admin.
    """
    if kind == ScheduleKind.PERSONAL or pod_id is None or ctx is None:
        return
    await ctx.require(Permissions.SCHEDULE_UPDATE, ResourceRef.pod(pod_id))


def kind_implied_by_visibility(
    existing: ScheduleEntity, update_data: Mapping[str, object], ctx: Context | None
) -> str | None:
    """The kind an update that names none asks for by its visibility.

    Whom a team schedule runs as makes it private: only they will see it, so it
    is theirs -- what creating it private would have made it. Clients from
    before kinds send only the visibility. Anybody else's is refused as it is.
    """
    if (
        update_data.get("kind") is None
        and update_data.get("visibility") == ResourceVisibility.PERSONAL.value
        and existing.kind == ScheduleKind.TEAM.value
        and ctx is not None
        and ctx.user_id == existing.user_id
    ):
        return ScheduleKind.PERSONAL.value
    return None


async def resolve_update_kind(
    existing: ScheduleEntity,
    update_data: Mapping[str, object],
    *,
    ctx: Context | None,
) -> None:
    """Refuse a kind change, or a visibility change, the kind does not allow.

    Whom it runs as decides whose it is: anybody else making a personal
    schedule the team's could then rewrite it, and making the team's schedule
    personal would lock the team out of it.
    """
    if "kind" not in update_data and "visibility" not in update_data:
        return
    current = ScheduleKind(existing.kind)
    kind = parse_kind(update_data.get("kind")) or current  # type: ignore[arg-type]
    if (current == ScheduleKind.PER_MEMBER) != (kind == ScheduleKind.PER_MEMBER):
        raise ScheduleValidationError(
            "A schedule that runs for each member stays one; make a new schedule instead"
        )
    if kind != current:
        if ctx is not None and ctx.user_id != existing.user_id:
            raise PersonalScheduleEditRefused(
                "Only the person a schedule runs as can change whose it is"
            )
        await require_shared_kind(kind, pod_id=existing.pod_id, ctx=ctx)
    visibility = update_data.get("visibility", existing.visibility)
    validate_kind_shape(
        kind,
        schedule_type=str(existing.schedule_type),
        visibility=str(visibility) if visibility is not None else None,
        listens_through_connector=bool(existing.pod_connector_slug),
    )


def validate_kind_shape(
    kind: ScheduleKind,
    *,
    schedule_type: str,
    visibility: str | None,
    listens_through_connector: bool,
) -> None:
    if kind == ScheduleKind.PERSONAL:
        return
    if visibility == ResourceVisibility.PERSONAL.value:
        raise ScheduleValidationError(
            f"A {kind.value} schedule is for the pod, so it cannot be PERSONAL-visible"
        )
    if kind != ScheduleKind.PER_MEMBER:
        return
    type_name = schedule_type.rsplit(".", 1)[-1].upper()
    if type_name not in PER_MEMBER_TYPES:
        raise ScheduleValidationError(
            "A table trigger cannot run for each member: it already runs as the "
            "row's owner (run_as: ROW_OWNER)"
        )
    if type_name == "WEBHOOK" and not listens_through_connector:
        raise ScheduleValidationError(
            "A webhook schedule that runs for each member listens on their own "
            "account, so it names the connector they connect (pod_connector)"
        )


def refuse_personal_edit_by_others(
    existing: ScheduleEntity, ctx: Context | None
) -> None:
    """Only its owner changes what a PERSONAL schedule does.

    Others who can see it may still pause it, and administrators may delete
    it; the edit itself would run their words with the owner's authority, or
    take the owner's schedule from them unasked.
    """
    if existing.kind != ScheduleKind.PERSONAL.value or ctx is None:
        return
    if ctx.user_id is not None and ctx.user_id == existing.user_id:
        return
    raise PersonalScheduleEditRefused(
        "Only its owner changes what a personal schedule does. Ask them, make your "
        "own, or ask them to make it the team's"
    )


def moves_authority(existing: ScheduleEntity) -> bool:
    """Whether changing what it does makes the editor whom it runs as."""
    return existing.kind != ScheduleKind.PER_MEMBER.value


__all__ = [
    "PersonalScheduleEditRefused",
    "kind_implied_by_visibility",
    "moves_authority",
    "parse_kind",
    "refuse_personal_edit_by_others",
    "require_shared_kind",
    "resolve_create_kind",
    "resolve_update_kind",
    "validate_kind_shape",
]
