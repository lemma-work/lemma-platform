"""Numbers a record write hands out or must step past, in the write's transaction.

Two jobs, both run by ``record_logged_writes`` inside the session that inserts
the rows, so a rolled-back insert takes its numbers back with it:

* **Numbered columns** (``domain.numbered_columns``): every new row without a
  value gets the next number for its scope from ``reserved_sequences``, one
  ``INSERT ... ON CONFLICT DO UPDATE ... RETURNING`` per scope; a value written
  by hand moves the counter past itself. The counter row stays locked until the
  insert commits, so concurrent inserts in a scope queue rather than collide.
* **SERIAL columns**: a value written by hand into a column a database
  sequence fills (an explicit primary key, an imported id) left the sequence
  behind it, and the next insert without a value collided with it. After such
  a write the sequence is moved to the largest value written, if it is behind.

``reserved_sequences`` lives in the pod's own schema, beside the change log,
and is created the first time a table with a numbered column is written to --
not by a pod schema version, since most pods never number anything. The pod's
query role is denied it, as it is the change log.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.bounded import BoundedSet
from app.modules.datastore.domain.data_types import DatastoreDataType
from app.modules.datastore.domain.datastore_entities import ColumnSchema
from app.modules.datastore.domain.numbered_columns import (
    format_number,
    numbered_columns,
    parse_number,
)
from app.modules.datastore.infrastructure.query_role import (
    POD_SCHEMA_RE,
    withhold_statement,
)
from app.modules.datastore.services.record_validator import sequence_backed
from app.modules.datastore.services.table_context import TableContext

SEQUENCES_TABLE = "reserved_sequences"

type RecordValues = dict[str, object]

#: Pod schemas this process has seen carry ``reserved_sequences``. Not a data
#: cache: the table is only ever dropped with its schema, and an evicted entry
#: costs one ``CREATE TABLE IF NOT EXISTS``.
_ready: BoundedSet[str] = BoundedSet(8192, name="datastore.pod_sequences_table")


def sequences_table(schema: str) -> str:
    return f'"{schema}".{SEQUENCES_TABLE}'


def has_numbered_columns(ctx: TableContext) -> bool:
    return any(column.sequence is not None for column in ctx.columns)


async def ensure_sequences_table(engine: AsyncEngine, schema: str) -> None:
    """Create the pod's counter table if this process has not seen it."""
    if schema in _ready:
        return
    if not POD_SCHEMA_RE.fullmatch(schema):
        raise ValueError(f"not a pod schema: {schema!r}")
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {sequences_table(schema)} ("
                    # By id, not name, so a renamed table keeps counting.
                    "table_id uuid NOT NULL, "
                    "column_name text NOT NULL, "
                    # The scope column's value as text; '' when unscoped.
                    "scope text NOT NULL, "
                    "value bigint NOT NULL, "
                    "PRIMARY KEY (table_id, column_name, scope))"
                )
            )
            # The schema's default privilege grants the pod's query role
            # SELECT on every new table; scope values are row data it may not
            # be allowed to see, and the counter has no row policy.
            await conn.execute(text(withhold_statement(schema)))
    except IntegrityError, ProgrammingError:
        # Two first writers raced on the catalog; the table exists either way,
        # which the next statement proves or disproves.
        async with engine.connect() as conn:
            exists = await conn.scalar(
                text("SELECT to_regclass(:name) IS NOT NULL"),
                {"name": sequences_table(schema)},
            )
        if not exists:
            raise
    _ready.add(schema)


def _scope_of(row: RecordValues, column: ColumnSchema) -> str:
    scope_column = column.sequence.scope_column if column.sequence else None
    if scope_column is None:
        return ""
    value = row.get(scope_column)
    return "" if value is None else str(value)


async def number_rows(
    session: AsyncSession, ctx: TableContext, rows: Sequence[RecordValues]
) -> None:
    """Fill every numbered column the rows left empty; step past the ones given.

    Mutates ``rows``. Scopes are visited in sorted order so two transactions
    numbering the same scopes lock their counter rows in the same order.
    """
    counters = sequences_table(ctx.schema_name)
    for column in numbered_columns(ctx.columns):
        numbering = column.sequence
        assert numbering is not None
        as_text = column.type == DatastoreDataType.TEXT
        given: dict[str, int] = {}
        missing: dict[str, list[RecordValues]] = {}
        for row in rows:
            scope = _scope_of(row, column)
            value = row.get(column.name)
            if value is None:
                missing.setdefault(scope, []).append(row)
                continue
            number = parse_number(numbering, value, column_name=column.name)
            given[scope] = max(given.get(scope, 0), number)
        for scope in sorted(set(given) | set(missing)):
            key = {
                "table_id": str(ctx.table_id),
                "column": column.name,
                "scope": scope,
            }
            if scope in given:
                await session.execute(
                    text(
                        f"INSERT INTO {counters} AS s "
                        "(table_id, column_name, scope, value) "
                        "VALUES (CAST(:table_id AS uuid), :column, :scope, :n) "
                        "ON CONFLICT (table_id, column_name, scope) DO UPDATE "
                        "SET value = GREATEST(s.value, EXCLUDED.value)"
                    ),
                    {**key, "n": given[scope]},
                )
            waiting = missing.get(scope, [])
            if not waiting:
                continue
            last = await session.scalar(
                text(
                    f"INSERT INTO {counters} AS s "
                    "(table_id, column_name, scope, value) "
                    "VALUES (CAST(:table_id AS uuid), :column, :scope, :n) "
                    "ON CONFLICT (table_id, column_name, scope) DO UPDATE "
                    "SET value = s.value + EXCLUDED.value RETURNING value"
                ),
                {**key, "n": len(waiting)},
            )
            first = int(last) - len(waiting) + 1
            for offset, row in enumerate(waiting):
                row[column.name] = format_number(
                    numbering, first + offset, text=as_text
                )


async def advance_serials(
    session: AsyncSession, ctx: TableContext, rows: Sequence[RecordValues]
) -> None:
    """Move each SERIAL column's sequence past the largest value written by hand.

    Only ever forward. ``setval`` is not transactional and has no "only if
    greater" form, so a ``nextval`` landing between the check and the set
    could be stepped back over; that needs a hand-written value and a
    generated one racing in the same table, and is far narrower than the
    collision every later insert met before.
    """
    qualified = f'"{ctx.schema_name}"."{ctx.table_name}"'
    for column in ctx.columns:
        if not sequence_backed(column):
            continue
        written = [
            int(value)
            for row in rows
            if isinstance(value := row.get(column.name), int)
            and not isinstance(value, bool)
        ]
        if not written:
            continue
        await session.execute(
            text(
                "SELECT setval(s.seq, :n) FROM "
                "(SELECT CAST(pg_get_serial_sequence(:tbl, :col) AS regclass) "
                "AS seq) s WHERE s.seq IS NOT NULL "
                "AND :n > COALESCE(pg_sequence_last_value(s.seq), 0)"
            ),
            {"tbl": qualified, "col": column.name, "n": max(written)},
        )


__all__ = [
    "SEQUENCES_TABLE",
    "advance_serials",
    "ensure_sequences_table",
    "has_numbered_columns",
    "number_rows",
    "sequences_table",
]
