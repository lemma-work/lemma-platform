"""The table a datastore schedule watches, resolved for authorization.

One operation, not `DatastoreTableRepository`.
`app/composition/schedule_datastore_policy.py` built the repository itself and
then read two fields off the row: the table's id, to name it to `ctx`, and
`enable_rls`, to decide whether reading another member's runs needs a delete
grant. Both are datastore's answers; the repository's constructor -- and the
fact that a table is looked up by *datastore* and name rather than by pod and
name -- were never schedule's to know.

Returning a `ResourceRef` rather than the id keeps it that way. The caller
authorizes against what datastore says the resource is, and never assembles a
reference to another module's row out of parts.

A submodule rather than `contracts/__init__`, which is a leaf: this reaches the
repository layer, and everything importing any datastore contract would
otherwise pay for it.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from uuid import UUID

from app.core.authorization.context import Context, ResourceRef
from app.modules.datastore.infrastructure.repositories import DatastoreTableRepository


@dataclass(frozen=True, slots=True)
class ScheduleTableTarget:
    """A named table as a schedule needs it: what to authorize, and whether RLS.

    The two travel together because the second only means anything about the
    first: ``enable_rls`` says whether rows in *this* table are partitioned by
    owner, which is the question that decides whether one member may read
    another's schedule runs against it.
    """

    ref: ResourceRef
    enable_rls: bool


async def schedule_table_target(
    uow, *, pod_id: UUID, table_name: str, ctx: Context
) -> ScheduleTableTarget | None:
    """The named table in this pod, or ``None`` when it does not have one."""
    table = await DatastoreTableRepository(uow).get_by_datastore_and_name(
        pod_id, table_name, ctx=ctx
    )
    if table is None:
        return None
    return ScheduleTableTarget(
        ref=ResourceRef.table(pod_id, table.id),
        enable_rls=table.enable_rls,
    )


async def trigger_row_view(
    uow, *, pod_id: UUID, table_name: str, user_id: UUID
) -> Callable[[UUID | None, Mapping[str, object]], bool] | None:
    """Which changed rows a trigger owned by ``user_id`` may be handed, on a
    table with row rules: those the owner's rules let them read, as the
    policies decide. ``None`` for a table without rules, which keeps the rule
    every table had (a row reaches its owner; an unowned row, every reader).
    """
    from app.core.authorization.service import AuthorizationDataService
    from app.modules.datastore.domain.row_rules import ReadMode, Viewer, table_rules
    from app.modules.datastore.domain.row_security import row_role_keys

    table = await DatastoreTableRepository(uow).get_by_datastore_and_name(
        pod_id, table_name
    )
    if table is None or table.access is None:
        return None
    ctx = await AuthorizationDataService(uow.session).build_user_context(
        user_id=user_id, pod_id=pod_id
    )
    rules = table_rules(table)
    viewer = Viewer(
        user_id=user_id,
        role_keys=frozenset(row_role_keys(ctx)),
        owns_table=table.user_id == user_id,
    )

    def sees(owner_id: UUID | None, row: Mapping[str, object]) -> bool:
        people = [_as_uuid(row.get(name)) for name in rules.people_columns]
        return rules.sees(
            viewer, owner_id=owner_id, people=people, mode=ReadMode.VISIBLE
        )

    return sees


async def trigger_hidden_columns(
    uow, *, pod_id: UUID, table_name: str, user_id: UUID
) -> frozenset[str]:
    """The columns of a table that ``user_id``'s roles may not read, so that
    neither their triggers nor the runs made as them are handed one. Empty for
    most tables."""
    from app.core.authorization.service import AuthorizationDataService
    from app.modules.datastore.domain.row_rules import table_rules
    from app.modules.datastore.services.column_rules import (
        column_view_for,
        viewer_in,
    )

    table = await DatastoreTableRepository(uow).get_by_datastore_and_name(
        pod_id, table_name
    )
    if table is None or table.access is None:
        return frozenset()
    rules = table_rules(table)
    if not rules.named_columns():
        return frozenset()
    ctx = await AuthorizationDataService(uow.session).build_user_context(
        user_id=user_id, pod_id=pod_id
    )
    viewer = viewer_in(ctx, owner_user_id=table.user_id, user_id=user_id)
    return column_view_for(rules, viewer, table_name=table_name).hidden


def _as_uuid(value: object) -> UUID | None:
    try:
        return UUID(str(value)) if value is not None else None
    except ValueError:
        return None


__all__ = [
    "ScheduleTableTarget",
    "schedule_table_target",
    "trigger_hidden_columns",
    "trigger_row_view",
]
