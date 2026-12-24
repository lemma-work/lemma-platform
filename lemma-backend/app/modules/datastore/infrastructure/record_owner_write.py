"""Handing a row to another member, or claiming one nobody owns.

The one write that sets ``user_id``; every other path drops it
(``record_update_sql.build_assignments``). Who may is the table's policy's to
say, before and after: a role that may change the row and may ``reassign`` it
hands it to anyone, one that may see ``unassigned`` rows claims one for
itself, and anyone else changes nothing -- which reads as "not found", as for
any row they may not change. Logged like any update, so live views and table
triggers see the row move.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import text

from app.modules.datastore.changes.capture import ChangeCapture
from app.modules.datastore.domain.errors import DatastoreRecordNotFoundError
from app.modules.datastore.domain.record_entities import RecordEntity
from app.modules.datastore.services.table_context import TableContext

if TYPE_CHECKING:
    from app.modules.datastore.infrastructure.record_repository import (
        DatastoreRecordRepository,
    )


async def set_owner_logged(
    repo: DatastoreRecordRepository,
    ctx: TableContext,
    record_id: object,
    user_id: UUID,
    new_owner: UUID,
    changes: ChangeCapture,
    *,
    enforce_user_scope: bool,
) -> RecordEntity:
    where = [f'"{ctx.primary_key_column}" = :id']
    params: dict[str, object] = {
        "id": ctx.parse_primary_key(record_id),
        "new_owner": str(new_owner),
    }
    if enforce_user_scope:
        # Not widened: their own row, or an unowned one they claim.
        where.append(f'({ctx.own_rows_sql()} OR "user_id" IS NULL)')
        params["current_user_id"] = str(user_id)
    sql = (
        f'UPDATE "{ctx.schema_name}"."{ctx.table_name}" '
        'SET "user_id" = CAST(:new_owner AS uuid), "updated_at" = CURRENT_TIMESTAMP '
        f"WHERE {' AND '.join(where)} RETURNING *"
    )
    await changes.prepare()
    async with repo.schema_manager.session_factory() as session:
        principal = ctx.row_principal(user_id, is_pod_admin=not enforce_user_scope)
        if principal is not None:
            await repo.schema_manager.set_rls_context(session, principal)
        await changes.begin(session)
        statement, bound = changes.wrap(sql, params, op="U", changed=["user_id"])
        row = (await session.execute(text(statement), bound)).fetchone()
        if row is None:
            raise DatastoreRecordNotFoundError()
        entity = repo._row_to_entity(changes.row(row), ctx)
        await changes.wake_handoff(session)
        await session.commit()
        return entity


__all__ = ["set_owner_logged"]
