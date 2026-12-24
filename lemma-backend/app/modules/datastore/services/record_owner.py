"""Handing a row to another member, or claiming one nobody owns."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from app.modules.datastore.domain.errors import (
    DatastoreAccessDeniedError,
    DatastoreValidationError,
)
from app.modules.datastore.domain.row_rules import RowAccess, Viewer
from app.modules.datastore.domain.write_intent import WriteIntent
from app.modules.datastore.infrastructure.record_owner_write import set_owner_logged
from app.modules.datastore.services.column_rules import column_view
from app.modules.datastore.services.table_context import (
    TableContext,
    ambient_role_keys,
)

if TYPE_CHECKING:
    from app.modules.datastore.domain.record_entities import RecordEntity
    from app.modules.datastore.services.record_service import RecordService


async def set_record_owner(
    service: RecordService,
    ctx: TableContext,
    record_id: str,
    user_id: UUID,
    new_owner: UUID,
    *,
    intent: WriteIntent = WriteIntent.NORMAL,
) -> RecordEntity:
    """Hand a row to ``new_owner``, or claim it (``new_owner`` is you).

    Read as VISIBLE, so a role that may reassign or claim reaches the rows
    its rules allow; the table's policy decides the rest. The caller checks
    that ``new_owner`` belongs to the pod.
    """
    await service._require_record_write(user_id=user_id, ctx=ctx, creates=False)
    if not ctx.enable_rls:
        raise DatastoreValidationError(
            "This table's rows have no owner; give it row rules first"
        )
    # The policies cannot tell a row's owner before from after, so someone
    # a people column names could hand it on; the rules say who may.
    rule = ctx.row_rules.rule_for(
        Viewer(
            user_id=user_id,
            role_keys=frozenset(ambient_role_keys()),
            owns_table=user_id == ctx.owner_user_id,
        )
    )
    if not (
        rule.reassign if new_owner != user_id else rule.unassigned or rule.reassign
    ):
        raise DatastoreAccessDeniedError(
            "Your role cannot hand rows on"
            if new_owner != user_id
            else "Your role cannot claim rows"
        )
    enforce_user_scope = await service._should_enforce_user_scope(
        user_id=user_id, ctx=ctx, admin_mode=RowAccess.VISIBLE
    )
    changes = await service.change_log.capture(ctx, intent)
    entity = await set_owner_logged(
        service.record_repository,
        ctx,
        record_id,
        user_id,
        new_owner,
        changes,
        enforce_user_scope=enforce_user_scope,
    )
    await service.change_log.after_commit(changes)
    return column_view(ctx, user_id).project_record(entity)
