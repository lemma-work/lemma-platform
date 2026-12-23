"""A person's rows and tables, handed to another member of the pod.

Done with the access of whoever asked for the handover, never the platform's:
a table's rules may keep rows from an administrator, and handing somebody
else's work over must not be a way to read or take it. So a table's rows move
only if the person who asked sees, changes and may reassign every one of them,
and its ownership -- which means seeing every row -- only if they already do.
What is left alone is counted and logged.

Rows are the ones that are the person's (``user_id``) and the ones a people
column names them in. A shared table's ``user_id`` says who wrote a row, not
whose it is, and stays.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.core.authorization.context import (
    Context,
    ResourceRef,
    ResourceVisibility,
)
from app.core.authorization.factory import create_authorization_data_service
from app.core.authorization.permissions import Permissions
from app.core.infrastructure.db.uow_factory import UnitOfWorkFactory
from app.core.log.log import get_logger
from app.modules.datastore.changes.capture import ChangeCapture
from app.modules.datastore.domain.datastore_entities import DatastoreTableEntity
from app.modules.datastore.domain.row_rules import (
    ReadMode,
    RowScope,
    table_rules,
)
from app.modules.datastore.domain.row_security import RowPrincipal
from app.modules.datastore.domain.write_intent import WriteIntent
from app.modules.datastore.infrastructure.handover_write import move_rows
from app.modules.datastore.infrastructure.repositories import DatastoreTableRepository
from app.modules.datastore.infrastructure.schema_manager import SchemaManager
from app.modules.datastore.services.table_access import viewer_of
from app.modules.datastore.services.table_context import TableContext

logger = get_logger(__name__)

_PAGE = 100


@dataclass(frozen=True, slots=True)
class Handover:
    pod_id: UUID
    from_user_id: UUID
    to_user_id: UUID
    include_personal: bool = False


@dataclass(slots=True)
class Moved:
    rows: int = 0
    tables: int = 0
    #: Tables whose rows, or whose ownership, the person asking may not move.
    left_alone: int = 0


def may_move_rows(table: DatastoreTableEntity, ctx: Context) -> tuple[str, ...] | None:
    """The columns of ``table`` that say whose a row is and that ``ctx`` may
    rewrite on every row; ``None`` if it may not move this table's rows."""
    rules = table_rules(table)
    rule = rules.rule_for(viewer_of(ctx, table))
    if not (
        rule.see is RowScope.ALL and rule.change is RowScope.ALL and rule.reassign
    ):
        return None
    people = [c for c in rules.people_columns if c not in rule.unwritable_columns]
    return ("user_id", *people)


def may_move_table(table: DatastoreTableEntity, ctx: Context) -> bool:
    """Whether ``ctx`` may give this table to somebody: full control of any
    table, and nothing in this one kept from them."""
    rules = table_rules(table)
    viewer = viewer_of(ctx, table)
    return (
        ctx.has_permission(Permissions.DATASTORE_TABLE_UPDATE)
        and ctx.has_permission(Permissions.DATASTORE_TABLE_DELETE)
        and rules.sees_all(viewer)
        and not rules.column_rule(viewer).hidden_columns
    )


async def hand_over_tables(
    uow_factory: UnitOfWorkFactory,
    schema: SchemaManager,
    handover: Handover,
    ctx: Context,
) -> Moved:
    """``ctx`` is the person who asked, as they stand now."""
    moved = Moved()
    async for table in _tables(uow_factory, handover.pod_id):
        owned = table.user_id == handover.from_user_id
        private = table.visibility == ResourceVisibility.PERSONAL.value
        if private and not (owned and handover.include_personal):
            continue
        if table.enable_rls and not await _move_rows_of(
            uow_factory, schema, table, handover, ctx, private=private, moved=moved
        ):
            moved.left_alone += 1
        if not owned:
            continue
        if not may_move_table(table, ctx):
            moved.left_alone += 1
            continue
        await _move_table(uow_factory, schema, table, handover)
        moved.tables += 1
    logger.info(
        "datastore.work_handed_over",
        pod_id=str(handover.pod_id),
        count=moved.rows,
        tables=moved.tables,
        left_alone=moved.left_alone,
    )
    return moved


async def _tables(
    uow_factory: UnitOfWorkFactory, pod_id: UUID
) -> AsyncIterator[DatastoreTableEntity]:
    cursor: str | None = None
    while True:
        async with uow_factory() as uow:
            page, cursor = await DatastoreTableRepository(uow).list_by_datastore(
                pod_id, limit=_PAGE, cursor=cursor
            )
        for table in page:
            yield table
        if cursor is None:
            return


async def _may_write(
    uow_factory: UnitOfWorkFactory, table: DatastoreTableEntity, ctx: Context
) -> bool:
    """Asked in a transaction of its own: a RESTRICTED table's answer is read
    from its grants, and the one ``ctx`` was built in is over."""
    assert ctx.user_id is not None
    async with uow_factory() as uow:
        asker = await create_authorization_data_service(uow).build_user_context(
            user_id=ctx.user_id, pod_id=table.pod_id
        )
        return await asker.can(
            Permissions.DATASTORE_RECORD_WRITE,
            ResourceRef.hydrated_table(
                table.pod_id,
                table.id,
                visibility=table.visibility,
                owner_user_id=table.user_id,
            ),
        )


async def _move_rows_of(
    uow_factory: UnitOfWorkFactory,
    schema: SchemaManager,
    table: DatastoreTableEntity,
    handover: Handover,
    ctx: Context,
    *,
    private: bool,
    moved: Moved,
) -> bool:
    columns = may_move_rows(table, ctx)
    if columns is None:
        return False
    # Nobody may write a departed person's private table; it is being given
    # away whole, which ``may_move_table`` decides.
    allowed = (
        may_move_table(table, ctx)
        if private
        else await _may_write(uow_factory, table, ctx)
    )
    if not allowed:
        return False
    context = TableContext.from_table_entity(
        table, schema.get_schema_name(table.pod_id)
    )
    principal = RowPrincipal.of(ctx, is_pod_admin=True, read_mode=ReadMode.VISIBLE)
    changes = ChangeCapture(context, intent=WriteIntent.BULK)
    try:
        for column in columns:
            moved.rows += await move_rows(
                schema,
                context,
                column,
                from_user_id=handover.from_user_id,
                to_user_id=handover.to_user_id,
                principal=principal,
                changes=changes,
            )
    except IntegrityError:
        # One row per person, and the new person has theirs: which of the two
        # to keep is not ours to choose.
        logger.info(
            "datastore.work_handed_over.rows_conflict",
            table_id=str(table.id),
            exc_info=True,
        )
        return False
    finally:
        changes.publish_wake()
    return True


async def _move_table(
    uow_factory: UnitOfWorkFactory,
    schema: SchemaManager,
    table: DatastoreTableEntity,
    handover: Handover,
) -> None:
    """The policies first: they name the owner. Failing between the two leaves
    the table where it was, and running again finishes."""
    if table.access is not None:
        await schema.apply_row_rules(
            table.pod_id, table.table_name, table_rules(table), handover.to_user_id
        )
    async with uow_factory() as uow:
        await DatastoreTableRepository(uow).set_owner(
            table.id,
            from_user_id=handover.from_user_id,
            to_user_id=handover.to_user_id,
        )


__all__ = [
    "Handover",
    "Moved",
    "hand_over_tables",
    "may_move_rows",
    "may_move_table",
]
