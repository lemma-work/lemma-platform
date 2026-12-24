"""Keep an ad-hoc query off the columns its caller may not read.

Postgres cannot hide a column from one member when every member reads
through the pod's one query role, so a query is checked before it runs, and
only when the caller has hidden columns on a table it names -- otherwise it
runs as written, at no cost:

- a reference to a hidden column is refused, as a column the table lacks;
- a whole-row reference to such a table (``to_jsonb(t)``, ``t::text``,
  ``row_to_json(t)``) is refused, since it would carry every column;
- ``*`` and ``t.*`` over such a table are rewritten to its visible columns,
  so ``SELECT *`` keeps working.

The check resolves every column with ``sqlglot``'s qualifier against a schema
that leaves the hidden columns out, so a hidden column is simply one that does
not resolve. A query the qualifier cannot follow is refused rather than run
unchecked.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from app.modules.datastore.domain.errors import DatastoreQueryError
from app.modules.datastore.domain.row_rules import table_rules
from app.modules.datastore.services.column_rules import column_view_for, viewer_in
from app.modules.datastore.services.sql_introspection import effective_name

if TYPE_CHECKING:
    from sqlglot import exp

    from app.core.authorization.context import Context
    from app.modules.datastore.domain.datastore_entities import DatastoreTableEntity


def hidden_columns_by_table(
    tables: Mapping[str, DatastoreTableEntity], ctx: Context
) -> dict[str, frozenset[str]]:
    """Per referenced table, the columns ``ctx``'s person may not read."""
    hidden: dict[str, frozenset[str]] = {}
    for name, table in tables.items():
        view = column_view_for(
            table_rules(table),
            viewer_in(ctx, owner_user_id=table.user_id),
            table_name=name,
        )
        if view.hidden:
            hidden[name] = view.hidden
    return hidden


def guard_query_columns(
    sql: str,
    tables: Mapping[str, DatastoreTableEntity],
    hidden: Mapping[str, frozenset[str]],
) -> str:
    """``sql`` as it may run for someone who may not read ``hidden``."""
    if not hidden:
        return sql
    import sqlglot
    from sqlglot.errors import SqlglotError
    from sqlglot.optimizer.qualify import qualify
    from sqlglot.schema import MappingSchema

    visible = {
        name: [c.name for c in table.columns if c.name not in hidden.get(name, ())]
        for name, table in tables.items()
    }
    statement = sqlglot.parse_one(sql, dialect="postgres")
    schema = MappingSchema(
        {name: dict.fromkeys(cols, "text") for name, cols in visible.items()},
        dialect="postgres",
        normalize=False,
    )
    try:
        qualified = qualify(
            statement.copy(), schema=schema, dialect="postgres", identify=True
        )
    except SqlglotError as exc:
        raise DatastoreQueryError(_refusal(str(exc), visible, hidden)) from exc
    _refuse_whole_rows(qualified, hidden, visible)
    _expand_stars(statement, visible, hidden)
    return statement.sql(dialect="postgres")


def _refusal(
    reason: str,
    visible: Mapping[str, list[str]],
    hidden: Mapping[str, frozenset[str]],
) -> str:
    listing = "; ".join(f"{name}: {', '.join(visible[name])}" for name in hidden)
    return f"{reason.split('. Line')[0]}. Columns you can read: {listing}"


def _refuse_whole_rows(
    qualified: exp.Expression,
    hidden: Mapping[str, frozenset[str]],
    visible: Mapping[str, list[str]],
) -> None:
    from sqlglot import exp

    aliases = {
        table.alias_or_name
        for table in qualified.find_all(exp.Table)
        if table.name in hidden
    }
    # The qualifier marks a whole-row reference as a ``TableColumn``; a bare
    # column it could not place is checked too, in case it did not.
    for column in qualified.find_all(exp.TableColumn, exp.Column):
        if (
            isinstance(column, exp.TableColumn) or not column.table
        ) and column.name in aliases:
            raise DatastoreQueryError(
                _refusal(
                    f"A whole-row reference to {column.name!r} is not allowed",
                    visible,
                    hidden,
                )
            )


#: A select's sources, in order: alias, and the table with hidden columns it
#: reads (``None`` for anything else).
Sources = list[tuple[str, str | None]]


def _expand_stars(
    statement: exp.Expression,
    visible: Mapping[str, list[str]],
    hidden: Mapping[str, frozenset[str]],
) -> None:
    """Rewrite ``*`` and ``t.*`` over a table with hidden columns in place."""
    from sqlglot import exp

    ctes = {
        effective_name(cte.args["alias"], cte.alias)
        for cte in statement.find_all(exp.CTE)
        if cte.alias
    }
    for select in list(statement.find_all(exp.Select)):
        sources = _sources(select, ctes, hidden)
        if not any(table for _, table in sources):
            continue
        projections: list[exp.Expression] = []
        for projection in select.expressions:
            projections.extend(_expanded(projection, sources, visible))
        select.set("expressions", projections)


def _sources(
    select: exp.Expression, ctes: set[str], hidden: Mapping[str, frozenset[str]]
) -> Sources:
    from sqlglot import exp

    from_ = select.args.get("from_")
    nodes = ([from_.this] if from_ else []) + [
        join.this for join in select.args.get("joins") or []
    ]
    sources: Sources = []
    for node in nodes:
        table = None
        if isinstance(node, exp.Table) and node.name:
            name = effective_name(node, node.name)
            table = name if name not in ctes and name in hidden else None
        sources.append((node.alias_or_name, table))
    return sources


def _expanded(
    projection: exp.Expression, sources: Sources, visible: Mapping[str, list[str]]
) -> list[exp.Expression]:
    """``projection``, with a star over a table with hidden columns spelled out."""
    from sqlglot import exp

    def columns_of(alias: str, table: str) -> list[exp.Expression]:
        return [exp.column(c, table=alias, quoted=True) for c in visible[table]]

    if isinstance(projection, exp.Star):
        out: list[exp.Expression] = []
        for alias, table in sources:
            if table is not None:
                out.extend(columns_of(alias, table))
            elif alias:
                out.append(exp.Column(this=exp.Star(), table=exp.to_identifier(alias)))
            else:
                raise DatastoreQueryError(
                    "Name every source with an alias to select * here"
                )
        return out
    if isinstance(projection, exp.Column) and isinstance(projection.this, exp.Star):
        for alias, table in sources:
            if table and alias.lower() == projection.table.lower():
                return columns_of(projection.table, table)
    return [projection]


__all__ = ["guard_query_columns", "hidden_columns_by_table"]
