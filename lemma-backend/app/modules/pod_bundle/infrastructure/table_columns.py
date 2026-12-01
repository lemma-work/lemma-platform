"""What an import does to the columns of a table the pod already has.

It gains the bundle's columns it lacks, and its ENUM columns gain the options
the bundle adds. Nothing is dropped, retyped or narrowed: an option only the
table has stays, since rows may hold it. Widening goes through the datastore's
own column change, the one the column PATCH route makes, which refuses to
narrow.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from app.core.authorization.context import Context
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork

if TYPE_CHECKING:
    from app.modules.datastore.contracts import ColumnSchema


def widened_options(
    current: Sequence[str] | None, desired: Sequence[str] | None
) -> list[str] | None:
    """The options an ENUM column has, then the ones the bundle adds; ``None``
    when it adds none or either side has no options."""
    if not current or not desired:
        return None
    added = [option for option in desired if option not in current]
    return [*current, *added] if added else None


async def sync_existing_columns(
    uow: SqlAlchemyUnitOfWork,
    *,
    ctx: Context,
    pod_id: UUID,
    table_name: str,
    current: Sequence[ColumnSchema],
    desired: Sequence[ColumnSchema],
) -> None:
    """Add the missing columns and widen the ENUM options of ``table_name``."""
    from app.modules.datastore.contracts import provisioning as tables

    by_name = {column.name: column for column in current}
    for column in desired:
        have = by_name.get(column.name)
        if have is None:
            await tables.add_table_column(
                uow, pod_id=pod_id, table_name=table_name, column=column, ctx=ctx
            )
            continue
        widened = widened_options(have.options, column.options)
        if widened is not None and have.type == column.type:
            await tables.widen_enum_column(
                uow,
                pod_id=pod_id,
                table_name=table_name,
                column_name=column.name,
                options=widened,
                ctx=ctx,
            )


__all__ = ["sync_existing_columns", "widened_options"]
