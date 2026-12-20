"""Setting which rows of a table each role sees and changes.

Who may: whoever may change the table (``datastore.table.update``) **and**
sees every one of its rows themselves under the rules it has now. Nobody
hands out sight of rows they cannot see -- the conferral rule grants already
follow -- and only someone who sees all of a table can say who sees which.

What is refused, rather than guessed at:

- a role the pod does not have (a typo would leave the people it meant with
  only ``everyone``'s rows);
- a people column that is not one of the table's USER columns;
- a contact-owned table, whose rows already follow the contact they name;
- a hidden or read-only column the table lacks, or one no rule may keep from
  anyone (the key, ``user_id``, the timestamps, a hidden people column).

Column rules follow the same conferral: only someone who sees every column
may set them.

The rules are stored with the table and compiled to its policies in the pod
database (``row_rules_apply``), which turns row security on if it was off.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING
from uuid import UUID

from app.core.authorization.context import Context
from app.modules.datastore.domain.datastore_entities import (
    DatastoreTableEntity,
    materialize_table_columns,
)
from app.modules.datastore.domain.data_types import DatastoreDataType
from app.modules.datastore.domain.errors import (
    DatastoreAccessDeniedError,
    DatastoreTableNotFoundError,
    DatastoreValidationError,
)
from app.modules.datastore.domain.row_rules import RowRuleSet, Viewer, table_rules
from app.modules.datastore.domain.row_security import row_role_keys
from app.modules.datastore.services.column_rules import validate_column_rules


if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.modules.datastore.services.table_service import TableService


def viewer_of(ctx: Context, table: DatastoreTableEntity) -> Viewer:
    """Who is reading this table, as its rules ask."""
    user_id = ctx.delegating_user_id if ctx.is_delegated else ctx.user_id
    return Viewer(
        user_id=user_id,
        role_keys=frozenset(row_role_keys(ctx)),
        owns_table=user_id is not None and user_id == table.user_id,
    )


async def set_table_access(
    table_service: TableService,
    session: AsyncSession,
    *,
    pod_id: UUID,
    table_name: str,
    access: Mapping[str, object],
    ctx: Context,
) -> DatastoreTableEntity:
    from app.modules.pod.contracts.grantees import pod_role_names

    repository = table_service.table_repository
    table = await repository.get_by_datastore_and_name(pod_id, table_name, ctx=ctx)
    if table is None:
        raise DatastoreTableNotFoundError(f"Table '{table_name}' not found")
    await table_service.authz.require_table_update(
        user_id=ctx.user_id,
        pod_id=pod_id,
        table_id=table.id,
        table_name=table.table_name,
        ctx=ctx,
    )
    current = table_rules(table)
    viewer = viewer_of(ctx, table)
    if not current.sees_all(viewer):
        raise DatastoreAccessDeniedError(
            "Only someone who sees every row of this table can say who sees which"
        )
    if current.column_rule(viewer).hidden_columns:
        raise DatastoreAccessDeniedError(
            "Only someone who sees every column of this table can say who sees which"
        )
    if table.contact_owned:
        raise DatastoreValidationError(
            "A contact-owned table's rows follow the contact they name; "
            "it takes no row rules"
        )
    rules = RowRuleSet.from_json(access)
    known = await pod_role_names(session, pod_id=pod_id)
    unknown = sorted(set(rules.roles) - known)
    if unknown:
        raise DatastoreValidationError(
            f"This space has no role named {', '.join(map(repr, unknown))}"
        )
    users = {
        column.name
        for column in table.columns
        if column.type == DatastoreDataType.USER and not column.system
    }
    wrong = [name for name in rules.people_columns if name not in users]
    if wrong:
        raise DatastoreValidationError(
            f"People columns must be USER columns of this table: {', '.join(wrong)}"
        )

    validate_column_rules(
        rules,
        columns=[column.name for column in table.columns],
        primary_key=table.primary_key_column,
    )

    await table_service.schema_manager.apply_row_rules(
        pod_id, table.table_name, rules, table.user_id
    )
    if not table.enable_rls:
        table.enable_rls = True
        table.columns = materialize_table_columns(
            table.primary_key_column,
            [column for column in table.columns if not column.system],
            enable_rls=True,
            table_name=table.table_name,
        )
    table.access = rules.as_json()
    await repository.update(table)
    return (
        await repository.get_by_datastore_and_name(pod_id, table_name, ctx=ctx) or table
    )


__all__ = ["set_table_access", "viewer_of"]
