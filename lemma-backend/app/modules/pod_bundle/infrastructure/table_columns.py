"""What an import does to the columns of a table the pod already has.

It gains the bundle's columns it lacks, and its ENUM columns gain the options
the bundle adds. Nothing is dropped, retyped or narrowed: an option only the
table has stays, since rows may hold it. Widening goes through the datastore's
own column change, the one the column PATCH route makes, which refuses to
narrow.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID

from lemma_pod_bundle import load_resource_payload
from lemma_pod_bundle.normalize import reserved_column_refusal

from app.core.authorization.context import Context
from app.core.infrastructure.db.uow import SqlAlchemyUnitOfWork
from app.modules.pod_bundle.domain.errors import BundleInvalidError

if TYPE_CHECKING:
    from app.modules.datastore.contracts import ColumnSchema


def planned_table_payload(table_dir: Path, name: str) -> dict[str, object]:
    """A bundled table's manifest, refused when a column takes a reserved name.

    Refused at plan time, before anything is applied. The applier used to drop
    such a column instead -- ``user_id`` even on a table without row-level
    security, where it is the author's own -- so the table was made without
    it, the install said nothing, and every write naming it failed later."""
    payload = load_resource_payload(table_dir, name, resource_type="tables")
    refusal = reserved_column_refusal(name, payload)
    if refusal is not None:
        raise BundleInvalidError(
            refusal, details={"table": name, "reason": "reserved_column"}
        )
    return payload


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


__all__ = ["planned_table_payload", "sync_existing_columns", "widened_options"]
