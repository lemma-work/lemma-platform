"""The optional WHERE clauses for a schedule listing.

Separated from the repository because ``list`` already does authorization,
pagination and hydration, and a run of nine ``if``s in the middle of that made
one method carry four unrelated jobs. The next filter should be a line here
rather than another branch there.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Select, select

from app.core.helpers.slug import normalize_resource_name
from app.modules.schedule.infrastructure.models.schedule import Schedule


def list_filters(
    *,
    schedule_type,
    is_active,
    pod_id,
    user_id,
    agent_id,
    workflow_id,
    name,
    cursor,
) -> list:
    """The optional WHERE clauses for a schedule listing.

    A flat list of "supplied → filter" pairs rather than a run of ``if``s in
    the query builder: every one of them is the same decision, and the next
    filter should be a line here rather than another branch inside a method
    that also does authorization, pagination and hydration.

    Falsy-vs-None matters and differs by column. ``is_active`` is a boolean
    where ``False`` is a real filter, so it tests ``is not None``; the rest are
    ids and names where the empty value means "not asked for".
    """
    clauses = []
    if schedule_type:
        clauses.append(Schedule.schedule_type == schedule_type)
    if is_active is not None:
        clauses.append(Schedule.is_active == is_active)
    if pod_id:
        clauses.append(Schedule.pod_id == pod_id)
    if user_id:
        clauses.append(Schedule.user_id == user_id)
    if agent_id:
        clauses.append(Schedule.agent_id == agent_id)
    if workflow_id:
        clauses.append(Schedule.workflow_id == workflow_id)
    if name:
        clauses.append(Schedule.name == name)
    if cursor is not None:
        clauses.append(Schedule.id > cursor)
    return clauses


def own_schedule_named(pod_id: UUID, name: str) -> Select[tuple[UUID]]:
    """The id of a pod's own schedule by name, spelled as its author might."""
    return select(Schedule.id).where(
        Schedule.pod_id == pod_id,
        Schedule.name == normalize_resource_name(name),
        Schedule.is_internal.is_(False),
    )
