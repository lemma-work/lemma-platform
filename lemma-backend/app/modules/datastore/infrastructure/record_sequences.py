"""Numbers a record write hands out or must step past, in the write's transaction.

Two jobs, both run by ``record_logged_writes`` around the write:

* **Numbered columns** (``domain.numbered_columns``): every new row without a
  value gets the next number for its scope from ``reserved_sequences``, one
  ``INSERT ... ON CONFLICT DO UPDATE ... RETURNING`` per scope -- a bulk write
  takes a whole block of numbers in that one statement; a value written by
  hand moves the counter past itself. Concurrent writers in a scope queue on
  its counter row rather than collide, and the unique index the column carries
  refuses a number written by hand that is already taken.

  *How long the counter row is held* is the trade-off. A single-row create
  numbers inside its own transaction (``number_rows``), as late as it can --
  the statement before its insert -- so a rolled-back create hands its number
  back and numbers stay gapless; the row is held only for that short
  transaction's insert and commit. A bulk write (``reserve_numbers``) takes its
  block in a transaction of its own and commits it at once, so a long import
  never holds the counter and every other writer waits a statement, not the
  import; the price is that a failed import leaves a gap in the numbers.
* **SERIAL columns** (``advance_serials``): a value written by hand into a
  column a database sequence fills (an explicit primary key, an imported id)
  left the sequence behind it, and the next insert without a value collided
  with it. Before such a write the sequence is moved to the largest value
  written, if it is behind -- only ever forward, see there.

``reserved_sequences`` lives in the pod's own schema, beside the change log,
and is created the first time a table with a numbered column is written to --
not by a pod schema version, since most pods never number anything. The pod's
query role is denied it, as it is the change log.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from app.core.bounded import BoundedSet
from app.modules.datastore.domain.data_types import DatastoreDataType
from app.modules.datastore.domain.numbered_columns import (
    format_number,
    numbered_columns,
    parse_number,
    scope_key,
    sequence_backed,
)
from app.modules.datastore.infrastructure.query_role import (
    POD_SCHEMA_RE,
    grants_lock_statement,
    withhold_statement,
)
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
            # Concurrent first writers would otherwise each revoke on the new
            # table at once, and all but one fail "tuple concurrently updated".
            await conn.execute(text(grants_lock_statement(schema)))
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


#: How long moving a SERIAL sequence forward waits for the table's in-flight
#: writers before giving up. The wait is for transactions that are already
#: inserting; one that cannot finish in this long is not worth queueing behind.
SERIAL_LOCK_TIMEOUT = "10s"


async def reserve_numbers(
    engine: AsyncEngine, ctx: TableContext, rows: Sequence[RecordValues]
) -> None:
    """``number_rows`` in a transaction of its own, committed before the write.

    For bulk writes: the counter rows are held for the few statements that
    advance them, not for the whole import. Numbers a failed write took are
    not handed back.
    """
    async with engine.begin() as conn:
        await number_rows(conn, ctx, rows)


async def number_rows(
    session: AsyncSession | AsyncConnection,
    ctx: TableContext,
    rows: Sequence[RecordValues],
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
            scope = scope_key(column, row)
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
    engine: AsyncEngine, ctx: TableContext, rows: Sequence[RecordValues]
) -> None:
    """Move each SERIAL column's sequence past the largest value written by hand.

    Run before the write, in a transaction of its own. Only ever forward, and
    atomic against the table's own inserts: ``setval`` has no "only if greater"
    form, so a ``nextval`` landing between reading the sequence and setting it
    would be stepped back over, and later inserts would collide with the rows
    it numbered. The table is locked against inserts (``SHARE ROW EXCLUSIVE``
    conflicts with the ``ROW EXCLUSIVE`` every insert takes before it calls
    ``nextval``) for the read and the set, and only when the sequence is
    behind: a sequence already past the value is never moved back, so that
    check needs no lock. The lock is released at once by the commit; holding
    it in the write's own transaction would block every insert until it ends.

    Moving the sequence before the write means a write that then fails leaves
    a gap, never a collision.

    Then the rows that leave the column empty in a write that names it get
    their numbers here too (``_serial_gaps``), drawn after the move so they
    land past every value written by hand.
    """
    targets: list[tuple[str, int]] = []
    for column in ctx.columns:
        if not sequence_backed(column):
            continue
        written = [
            int(value)
            for row in rows
            if isinstance(value := row.get(column.name), int)
            and not isinstance(value, bool)
        ]
        if written:
            targets.append((column.name, max(written)))
    gaps = _serial_gaps(ctx, rows)
    if not targets and not gaps:
        return
    qualified = f'"{ctx.schema_name}"."{ctx.table_name}"'
    async with engine.begin() as conn:
        locked = False
        for column_name, highest in targets:
            sequence = await conn.scalar(
                text("SELECT pg_get_serial_sequence(:tbl, :col)"),
                {"tbl": qualified, "col": column_name},
            )
            if sequence is None or not await _sequence_behind(conn, sequence, highest):
                continue
            if not locked:
                await conn.execute(
                    text(f"SET LOCAL lock_timeout = '{SERIAL_LOCK_TIMEOUT}'")
                )
                await conn.execute(
                    text(f"LOCK TABLE {qualified} IN SHARE ROW EXCLUSIVE MODE")
                )
                locked = True
            # Read again under the lock: another writer may have moved it.
            await conn.execute(
                text(
                    "SELECT setval(CAST(:seq AS regclass), :n) "
                    "WHERE :n > COALESCE("
                    "pg_sequence_last_value(CAST(:seq AS regclass)), 0)"
                ),
                {"seq": sequence, "n": highest},
            )
        for column_name, waiting in gaps:
            await _draw_serials(conn, qualified, column_name, waiting)


def _serial_gaps(
    ctx: TableContext, rows: Sequence[RecordValues]
) -> list[tuple[str, list[RecordValues]]]:
    """Rows that leave a SERIAL column empty in a write that names it.

    One insert names one column set for every row, so in a bulk write where
    some rows give the column a value, the rest would send NULL rather than
    fall to the sequence's DEFAULT -- and NULL is refused. Likewise a single
    row that sends the column as null.
    """
    gaps: list[tuple[str, list[RecordValues]]] = []
    for column in ctx.columns:
        if not sequence_backed(column):
            continue
        if not any(column.name in row for row in rows):
            continue
        waiting = [row for row in rows if row.get(column.name) is None]
        if waiting:
            gaps.append((column.name, waiting))
    return gaps


async def _draw_serials(
    conn: AsyncConnection,
    qualified: str,
    column_name: str,
    waiting: Sequence[RecordValues],
) -> None:
    """Fill ``waiting`` from the column's sequence, as its DEFAULT would."""
    sequence = await conn.scalar(
        text("SELECT pg_get_serial_sequence(:tbl, :col)"),
        {"tbl": qualified, "col": column_name},
    )
    if sequence is None:
        return
    drawn = await conn.scalars(
        text("SELECT nextval(CAST(:seq AS regclass)) FROM generate_series(1, :k)"),
        {"seq": sequence, "k": len(waiting)},
    )
    for row, value in zip(waiting, drawn.all(), strict=True):
        row[column_name] = int(value)


async def _sequence_behind(conn: AsyncConnection, sequence: str, value: int) -> bool:
    return bool(
        await conn.scalar(
            text(
                "SELECT :n > COALESCE("
                "pg_sequence_last_value(CAST(:seq AS regclass)), 0)"
            ),
            {"seq": sequence, "n": value},
        )
    )


__all__ = [
    "SEQUENCES_TABLE",
    "advance_serials",
    "ensure_sequences_table",
    "has_numbered_columns",
    "number_rows",
    "reserve_numbers",
    "sequences_table",
]
