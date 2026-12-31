"""Which columns of a table a person reads and writes.

A table's rules may keep columns from a role: ``hidden_columns`` are never
read, filtered, sorted on or written; ``read_only_columns`` are read but not
written (``domain/row_rules``). Postgres cannot hide a column per person when
every member reads through one query role, so this is enforced where rows
leave the platform, from the same rules the row policies are compiled from:

- the record service projects every record it returns and refuses a write,
  filter or sort that names a column out of reach (this module);
- an ad-hoc query is checked and its ``*`` expanded (``query_columns``);
- the live feed and table triggers project per person.

A call with no person behind it -- a platform reader, a trusted in-process
caller -- reads every column, as it reads every row.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from app.modules.datastore.domain.errors import (
    DatastoreAccessDeniedError,
    DatastoreValidationError,
)
from app.modules.datastore.domain.row_rules import RowRuleSet, Viewer
from app.modules.datastore.domain.row_security import row_role_keys

if TYPE_CHECKING:
    from app.core.authorization.context import Context
    from app.modules.datastore.domain.datastore_entities import DatastoreTableEntity
    from app.modules.datastore.domain.record_entities import RecordEntity
    from app.modules.datastore.services.table_context import TableContext

#: Columns every row carries that no rule may hide or freeze: the row's
#: identity and the bookkeeping the platform itself writes.
SYSTEM_COLUMNS = frozenset({"id", "user_id", "created_at", "updated_at"})


@dataclass(frozen=True, slots=True)
class ColumnView:
    """The columns of one table out of one person's reach."""

    table_name: str
    hidden: frozenset[str]
    read_only: frozenset[str]

    @property
    def is_open(self) -> bool:
        return not self.hidden and not self.read_only

    def project(self, data: Mapping[str, object]) -> dict[str, object]:
        """``data`` without the columns this person may not read."""
        if not self.hidden:
            return dict(data)
        return {key: value for key, value in data.items() if key not in self.hidden}

    def project_record[R: RecordEntity | None](self, record: R) -> R:
        if record is None or not self.hidden:
            return record
        return record.model_copy(update={"data": self.project(record.data)})

    def refuse_write(self, data: Mapping[str, object]) -> None:
        """Refuse a write naming a column this person may not write."""
        hidden = sorted(set(data) & self.hidden)
        if hidden:
            # Named as missing, not as hidden: the person does not know the
            # column is there.
            raise DatastoreValidationError(
                f"Table '{self.table_name}' has no column "
                + ", ".join(map(repr, hidden))
            )
        frozen = sorted(set(data) & self.read_only)
        if frozen:
            raise DatastoreAccessDeniedError(
                f"Your role cannot change {', '.join(map(repr, frozen))} "
                f"in '{self.table_name}'"
            )

    def refuse_reference(self, names: Iterable[str]) -> None:
        """Refuse a filter or sort on a column this person may not read."""
        hidden = sorted(set(names) & self.hidden)
        if hidden:
            raise DatastoreValidationError(
                f"Table '{self.table_name}' has no column "
                + ", ".join(map(repr, hidden))
            )


OPEN = ColumnView(table_name="", hidden=frozenset(), read_only=frozenset())


def viewer_in(
    ctx: Context, *, owner_user_id: UUID | None, user_id: UUID | None = None
) -> Viewer:
    """Who ``ctx`` reads a table as. A delegated agent reads as its person."""
    person = user_id
    if person is None:
        person = ctx.delegating_user_id if ctx.is_delegated else ctx.user_id
    if ctx.is_outsider:
        person = None
    return Viewer(
        user_id=person,
        role_keys=frozenset(row_role_keys(ctx)),
        owns_table=person is not None and person == owner_user_id,
    )


def column_view_for(
    rules: RowRuleSet, viewer: Viewer, *, table_name: str
) -> ColumnView:
    if not rules.named_columns():
        return OPEN
    rule = rules.column_rule(viewer)
    if not rule.hidden_columns and not rule.read_only_columns:
        return OPEN
    return ColumnView(
        table_name=table_name,
        hidden=rule.hidden_columns,
        read_only=rule.read_only_columns,
    )


def column_view(table: TableContext, user_id: UUID | None = None) -> ColumnView:
    """The columns of ``table`` out of reach of whoever the ambient context
    names. Open when nobody is named: a platform caller reads every column."""
    rules = table.row_rules
    if not rules.named_columns():
        return OPEN
    from app.core.authorization.current import get_current_context

    ctx = get_current_context()
    if ctx is None:
        return OPEN
    viewer = viewer_in(ctx, owner_user_id=table.owner_user_id, user_id=user_id)
    return column_view_for(rules, viewer, table_name=table.table_name)


def table_as_seen(table: DatastoreTableEntity) -> DatastoreTableEntity:
    """``table`` as the ambient context's person sees it: without the columns
    they may not read, here or in the rules that name them."""
    from app.core.authorization.current import get_current_context
    from app.modules.datastore.domain.row_rules import table_rules

    ctx = get_current_context()
    rules = table_rules(table)
    if ctx is None or not rules.named_columns():
        return table
    hidden = column_view_for(
        rules,
        viewer_in(ctx, owner_user_id=table.user_id),
        table_name=table.table_name,
    ).hidden
    if not hidden:
        return table

    def unnamed(rule: object) -> object:
        if not isinstance(rule, dict):
            return rule
        out = dict(rule)
        for key in ("hidden_columns", "read_only_columns"):
            if isinstance(out.get(key), list):
                out[key] = [c for c in out[key] if c not in hidden]
        return out

    access = dict(table.access or {})
    if isinstance(access.get("roles"), dict):
        access["roles"] = {k: unnamed(v) for k, v in access["roles"].items()}
    if "everyone" in access:
        access["everyone"] = unnamed(access["everyone"])
    return table.model_copy(
        update={
            "columns": [c for c in table.columns if c.name not in hidden],
            "access": access if table.access is not None else None,
        }
    )


def validate_column_rules(
    rules: RowRuleSet, *, columns: Iterable[str], primary_key: str
) -> None:
    """Refuse rules naming a column the table lacks, or one no rule may keep
    from anyone: the row's key and the platform's own bookkeeping."""
    known = set(columns)
    named = rules.named_columns()
    missing = sorted(named - known)
    if missing:
        raise DatastoreValidationError(
            f"Column rules name columns this table lacks: {', '.join(missing)}"
        )
    fixed = sorted(named & (SYSTEM_COLUMNS | {primary_key}))
    if fixed:
        raise DatastoreValidationError(
            f"These columns cannot be hidden or read-only: {', '.join(fixed)}"
        )
    people = sorted(
        set(rules.people_columns)
        & frozenset().union(
            *(r.hidden_columns for r in (rules.everyone, *rules.roles.values()))
        )
    )
    if people:
        raise DatastoreValidationError(
            f"A people column decides who sees a row and cannot be hidden: "
            f"{', '.join(people)}"
        )


__all__ = [
    "OPEN",
    "SYSTEM_COLUMNS",
    "ColumnView",
    "column_view",
    "column_view_for",
    "table_as_seen",
    "validate_column_rules",
    "viewer_in",
]
