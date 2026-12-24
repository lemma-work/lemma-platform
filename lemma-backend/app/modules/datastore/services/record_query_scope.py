"""Decide whose rows an ad-hoc query may see.

Split out of ``RecordService.execute_readonly_query`` so the method reads as
what it is — parse, authorize, run — and so the rule that decides row scope
sits in one place rather than interleaved with the loop that authorizes.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from uuid import UUID

from app.core.authorization.context import Context, ResourceRef
from app.core.authorization.permissions import Permissions
from app.modules.datastore.domain.datastore_entities import DatastoreTableEntity
from app.modules.datastore.domain.errors import DatastoreAccessDeniedError
from app.modules.datastore.domain.row_rules import RowAccess, table_rules
from app.modules.datastore.services.authorization import DatastoreAuthorization
from app.modules.datastore.services.table_context import TableHydration
from app.modules.datastore.services.table_access import viewer_of
from app.modules.datastore.services.table_service import TableService


@dataclass(frozen=True, slots=True)
class QueryScope:
    """Whether a query reads as admin, and the tables it names."""

    is_pod_admin: bool = False
    tables: dict[str, DatastoreTableEntity] = field(default_factory=dict)


async def _reads_every_row(
    table: DatastoreTableEntity,
    *,
    pod_id: UUID,
    authz: DatastoreAuthorization | None,
    ctx: Context,
) -> bool:
    if authz is None or not table_rules(table).sees_all(viewer_of(ctx, table)):
        return False
    return await authz.may_read_widely(
        pod_id=pod_id,
        table_id=table.id,
        ctx=ctx,
        hydration=TableHydration.of(table),
    )


async def resolve_query_row_scope(
    *,
    pod_id: UUID,
    table_names: set[str],
    table_service: TableService,
    authz: DatastoreAuthorization | None,
    ctx: Context,
    admin_mode: bool | RowAccess,
    ensure_index: Callable[[DatastoreTableEntity], Awaitable[None]] | None = None,
) -> QueryScope:
    """Authorize every referenced table and say whether to read as admin.

    ``DATASTORE_TABLE_READ`` is enforced per table, through the same
    ``ctx.require`` as a single-table read — what is batched is the lookup, in
    one statement rather than one per name.

    ``ensure_index`` is given the chance to back-fill each table's listing
    index before the query is planned. That matters more here than on the
    listing path: ``guard_query_plan`` refuses a query whose planned
    cost exceeds the ceiling, so an unindexed table does not merely make an
    ad-hoc query slow, it makes it fail.

    ``admin_mode`` is honored only when the caller administers *every*
    RLS-enabled table in the query: one session-wide flag governs all of them,
    so a partial answer would silently widen the tables the caller does not
    administer. Not administering all of them is an error rather than a quiet
    downgrade to scoped rows. A query touching no RLS table ignores the flag.
    """
    if not table_names:
        # A query naming no registered table (e.g. a set-returning function).
        # The caller has already fallen back to a pod-level read check, and
        # there is nothing here to look up, index or scope.
        return QueryScope()
    tables = await table_service.get_tables(pod_id, sorted(table_names), ctx=ctx)
    # Reading a table's schema is not reading its rows. A query returns rows,
    # so it needs what the records API needs: a grant of ``table.update`` alone
    # (which implies ``table.read``) let an agent read every row by SQL.
    for table in tables.values():
        hydration = TableHydration.of(table)
        await ctx.require(
            Permissions.DATASTORE_RECORD_READ,
            ResourceRef.hydrated_table(
                pod_id,
                table.id,
                visibility=hydration.visibility,
                owner_user_id=hydration.owner_user_id,
            ),
        )
    if ensure_index is not None:
        for table in tables.values():
            await ensure_index(table)

    # A table with stored rules decides by its policies, per role, once the
    # session reads as VISIBLE; only the tables without rules ride on the one
    # session-wide "sees every row" flag, so only they are asked about here.
    saw_rls = False
    admin_on_all_rls = True
    for table_name in sorted(table_names):
        table = tables[table_name]
        if not table.enable_rls or table.access is not None:
            continue
        saw_rls = True
        if not admin_mode:
            continue
        if admin_mode == RowAccess.RULES or not await _reads_every_row(
            table, pod_id=pod_id, authz=authz, ctx=ctx
        ):
            admin_on_all_rls = False

    if not (admin_mode and saw_rls):
        return QueryScope(tables=tables)
    if not admin_on_all_rls:
        if admin_mode in (RowAccess.VISIBLE, RowAccess.RULES):
            return QueryScope(tables=tables)  # each shows the caller their own
        raise DatastoreAccessDeniedError(
            "Admin mode requires seeing every row of every RLS-enabled "
            "table referenced by the query."
        )
    return QueryScope(is_pod_admin=True, tables=tables)
