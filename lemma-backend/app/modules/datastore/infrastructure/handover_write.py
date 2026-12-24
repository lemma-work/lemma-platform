"""Moving the rows that name one person to another, a table at a time.

Batches, each its own transaction and logged like any update, so live views
and table triggers see the rows move and a long table never holds one lock.
Safe to run again: what moved no longer names the person before.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.datastore.changes.capture import ChangeCapture
from app.modules.datastore.domain.row_security import RowPrincipal
from app.modules.datastore.infrastructure.row_policies import quote_ident
from app.modules.datastore.infrastructure.schema_manager import SchemaManager
from app.modules.datastore.services.table_context import TableContext

BATCH = 500


async def move_rows(
    schema: SchemaManager,
    table: TableContext,
    column: str,
    *,
    from_user_id: UUID,
    to_user_id: UUID,
    principal: RowPrincipal,
    changes: ChangeCapture,
) -> int:
    """Rows whose ``column`` names ``from_user_id`` name ``to_user_id`` now,
    as far as ``principal`` may change them. How many."""
    relation = f"{quote_ident(table.schema_name)}.{quote_ident(table.table_name)}"
    key, name = quote_ident(table.primary_key_column), quote_ident(column)
    sql = (
        f"UPDATE {relation} SET {name} = CAST(:to_user AS uuid), "
        f'"updated_at" = CURRENT_TIMESTAMP WHERE {key} IN ('
        f"SELECT {key} FROM {relation} WHERE {name} = CAST(:from_user AS uuid) "
        f"LIMIT {BATCH}) RETURNING *"
    )
    params: dict[str, object] = {
        "from_user": str(from_user_id),
        "to_user": str(to_user_id),
    }
    await changes.prepare()
    moved = 0
    while True:
        async with schema.session_factory() as session:
            count = await _one_batch(
                schema, session, sql, params, column, principal, changes
            )
            await session.commit()
        moved += count
        if count < BATCH:
            return moved


async def _one_batch(
    schema: SchemaManager,
    session: AsyncSession,
    sql: str,
    params: dict[str, object],
    column: str,
    principal: RowPrincipal,
    changes: ChangeCapture,
) -> int:
    await schema.set_rls_context(session, principal)
    await changes.begin(session)
    statement, bound = changes.wrap(
        sql, params, op="U", changed=[column], returning="count"
    )
    count = changes.count(await session.execute(text(statement), bound))
    await changes.wake_handoff(session)
    return count


__all__ = ["BATCH", "move_rows"]
