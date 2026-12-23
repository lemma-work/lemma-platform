"""Putting a table's row rules into force in the pod database.

One transaction: the table gets an owner column if it had none, row security
on and forced on its owner, every policy rules wrote before -- and the
per-user policy tables had before rules -- dropped, the new ones created, and
an index per people column. Unlike toggling ``enable_rls``, this needs no
empty table: rules change who passes, not what a row is. A formerly shared
table's rows keep the ``user_id`` they were stamped with, or stay unowned.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.modules.datastore.domain.errors import DatastoreRowRulesUnavailableError
from app.modules.datastore.domain.row_rules import RowRuleSet
from app.modules.datastore.infrastructure.row_policies import (
    LEGACY_SUFFIX,
    PREFIX,
    quote_ident,
    policy_statements,
)
from app.modules.datastore.infrastructure.row_role import ensure_row_role

_EXISTING = text(
    "SELECT policyname FROM pg_policies "
    "WHERE schemaname = :schema AND tablename = :table "
    "AND (policyname LIKE :prefix OR policyname = :legacy)"
)


async def apply_row_rules(
    engine: AsyncEngine,
    schema: str,
    table: str,
    rules: RowRuleSet,
    *,
    owner: UUID | None,
) -> None:
    relation = f"{quote_ident(schema)}.{quote_ident(table)}"
    async with engine.begin() as conn:
        if not await ensure_row_role(conn):
            raise DatastoreRowRulesUnavailableError()
        await conn.execute(
            text(f'ALTER TABLE {relation} ADD COLUMN IF NOT EXISTS "user_id" UUID')
        )
        await conn.execute(text(f"ALTER TABLE {relation} ENABLE ROW LEVEL SECURITY"))
        await conn.execute(text(f"ALTER TABLE {relation} FORCE ROW LEVEL SECURITY"))
        existing = await conn.execute(
            _EXISTING,
            {
                "schema": schema,
                "table": table,
                "prefix": PREFIX.replace("_", r"\_") + "%",
                "legacy": table + LEGACY_SUFFIX,
            },
        )
        for (name,) in existing.all():
            await conn.execute(text(f"DROP POLICY {quote_ident(name)} ON {relation}"))
        for statement in policy_statements(schema, table, rules, owner_user_id=owner):
            await conn.execute(text(statement))
        for column in rules.people_columns:
            index = quote_ident(f"ix_{table}_{column}_people"[:63])
            await conn.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS {index} ON {relation} ({quote_ident(column)})"
                )
            )


__all__ = ["apply_row_rules"]
