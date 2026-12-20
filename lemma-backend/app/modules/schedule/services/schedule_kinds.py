"""What a schedule's kind allows, decided once for create and for update.

The kinds are in ``domain/kinds.py``. This module holds the rules that tie a
kind to the rest of the schedule:

- **Default.** A caller who names no kind gets what the schedule already was
  before kinds existed: ``PERSONAL`` when nobody else can see it, ``TEAM``
  otherwise. Nothing is ever made ``PER_MEMBER`` without being asked.
- **Shape.** ``TEAM`` and ``PER_MEMBER`` are for the pod, so they cannot be
  PERSONAL-visible. ``PER_MEMBER`` is TIME only (``PER_MEMBER_TYPES``), and
  never listens through a connector: its fires are per member, its
  subscription would not be.
- **Changes.** ``PERSONAL`` and ``TEAM`` may become each other. ``PER_MEMBER``
  is fixed for life: its enrolments are people's own state, and turning it
  into one schedule would pick one of them to run as.
- **Editing.** Only its owner changes what a ``PERSONAL`` schedule does. A
  ``TEAM`` schedule's editor becomes its steward (``schedule_ownership``).
  A ``PER_MEMBER`` definition runs as each enrolled member, never as its
  editor, so editing it moves no authority.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.core.authorization.context import Context, ResourceVisibility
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


def resolve_create_kind(schedule: ScheduleCreateEntity) -> str:
    """The kind a new schedule is stored with; visibility is already resolved."""
    kind = parse_kind(schedule.kind)
    if kind is None:
        kind = (
            ScheduleKind.PERSONAL
            if schedule.is_internal
            or schedule.visibility == ResourceVisibility.PERSONAL.value
            else ScheduleKind.TEAM
        )
    validate_kind_shape(
        kind,
        schedule_type=str(schedule.schedule_type),
        visibility=schedule.visibility,
        listens_through_connector=bool(schedule.pod_connector_slug),
    )
    return kind.value


def resolve_update_kind(
    existing: ScheduleEntity, update_data: Mapping[str, object]
) -> None:
    """Refuse a kind change, or a visibility change, the kind does not allow."""
    if "kind" not in update_data and "visibility" not in update_data:
        return
    current = ScheduleKind(existing.kind)
    kind = parse_kind(update_data.get("kind")) or current  # type: ignore[arg-type]
    if (current == ScheduleKind.PER_MEMBER) != (kind == ScheduleKind.PER_MEMBER):
        raise ScheduleValidationError(
            "A schedule that runs for each member stays one; make a new schedule instead"
        )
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
            "Only a TIME schedule can run for each member. A table trigger already "
            "runs as the row's owner (run_as: ROW_OWNER)"
        )
    if listens_through_connector:
        raise ScheduleValidationError(
            "A schedule that runs for each member cannot listen through a connector"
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
    "moves_authority",
    "parse_kind",
    "refuse_personal_edit_by_others",
    "resolve_create_kind",
    "resolve_update_kind",
    "validate_kind_shape",
]
