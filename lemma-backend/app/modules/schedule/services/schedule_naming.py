"""What a schedule may be called.

A pod's schedules are addressed by name, like its agents, functions, tables and
workflows: the name is the last part of ``/pods/{pod_id}/schedules/{name}``, the
key a bundle imports by, and unique in the pod. The same path takes an id, which
is how an internal schedule -- it has no name -- and older clients address one,
so a name that reads as an id could never be reached.
"""

from __future__ import annotations

from uuid import UUID

from app.core.helpers.slug import normalize_resource_name
from app.modules.schedule.domain.errors import ScheduleValidationError
from app.modules.schedule.domain.schedule import ScheduleCreateEntity


def schedule_id_in(value: str) -> UUID | None:
    """The id ``value`` spells, or ``None`` when it is a name."""
    try:
        return UUID(value)
    except ValueError:
        return None


def addressable_name(name: str) -> str:
    """``name`` as it is stored, refused if a path could not carry it."""
    normalized = normalize_resource_name(name)
    if not normalized or normalized in {".", ".."}:
        raise ScheduleValidationError("Give the schedule a name")
    if "/" in normalized:
        raise ScheduleValidationError("A schedule's name cannot contain '/'")
    if schedule_id_in(normalized) is not None:
        raise ScheduleValidationError("A schedule's name cannot look like an id")
    return normalized


def schedule_name_for(schedule_create: ScheduleCreateEntity) -> str | None:
    """The name a new schedule is stored under.

    Required of a pod's own. An internal or pod-less schedule is not addressed
    by name and keeps whatever it was given, including nothing.
    """
    if schedule_create.is_internal or schedule_create.pod_id is None:
        return (
            normalize_resource_name(schedule_create.name)
            if schedule_create.name
            else None
        )
    return addressable_name(schedule_create.name or "")


__all__ = ["addressable_name", "schedule_id_in", "schedule_name_for"]
