"""Numbered columns: human numbers a table hands out itself (``INV-00042``).

A SERIAL column numbers rows, but its numbers are the database's: shared by the
whole table, refusing a value written by hand, and with no shape a person would
put on an invoice. A *numbered* column is a TEXT or INTEGER column declared with
``sequence``: each new row gets the next number for its scope, formatted with
the column's ``prefix`` and zero-padded to ``pad`` digits.

* ``scope_column`` numbers each value of another column separately -- tickets
  per project, ``1, 2, 3`` in each. Rows with no value in it (NULL) are one
  more scope of their own, apart from rows whose value is the empty string.
  The scope column cannot be removed while a column is numbered per it.
* A number is unique within its scope: a unique index (``numbered_index_sql``)
  backs the counter, so a value written by hand that repeats one already
  stored is refused rather than kept twice.
* A value written by hand is kept, and the counter moves past it, so the next
  number handed out never repeats it. It must have the column's shape:
  ``prefix`` followed by digits.
* The number is fixed when the row is created. An update may not change it,
  and an upsert that finds the row already there leaves it alone.

The counter lives in the pod's own schema (``reserved_sequences``,
``infrastructure.record_sequences``) and is advanced in the insert's own
transaction, so a rolled-back insert hands its number back with it and two
concurrent inserts never get the same one.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from hashlib import blake2b
from typing import TYPE_CHECKING
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.datastore.domain.data_types import DatastoreDataType
from app.modules.datastore.domain.errors import DatastoreValidationError

if TYPE_CHECKING:
    from app.modules.datastore.domain.datastore_entities import ColumnSchema

#: Widest zero-padding: a counter is a 64-bit integer, at most 19 digits.
MAX_PAD = 19
MAX_PREFIX_LENGTH = 32


class NumberingOptions(BaseModel):
    """How a numbered column formats and scopes the numbers it hands out."""

    model_config = ConfigDict(extra="forbid")

    prefix: str = Field(
        "",
        max_length=MAX_PREFIX_LENGTH,
        description="Text put before every number, e.g. 'INV-'. TEXT columns only.",
    )
    pad: int = Field(
        0,
        ge=0,
        le=MAX_PAD,
        description=(
            "Zero-pad the number to at least this many digits: 5 gives "
            "'00042'. Zero pads nothing. TEXT columns only."
        ),
    )
    scope_column: str | None = Field(
        None,
        description=(
            "Number each value of this other column separately (tickets per "
            "project). Rows with no value in it share one sequence of their "
            "own. A TEXT, ENUM, FILE_PATH, INTEGER, BOOLEAN, UUID or USER column."
        ),
    )


def check_numbered_column(column: ColumnSchema) -> None:
    """Refuse a ``sequence`` the column cannot carry. Raises ``ValueError``."""
    numbering = column.sequence
    if numbering is None:
        return
    if column.type not in {DatastoreDataType.TEXT, DatastoreDataType.INTEGER}:
        raise ValueError("Only TEXT and INTEGER columns can be numbered (sequence)")
    if column.type == DatastoreDataType.INTEGER and (numbering.prefix or numbering.pad):
        raise ValueError(
            "An INTEGER numbered column stores the bare number: prefix and pad "
            "need a TEXT column"
        )
    if column.computed or column.auto or column.default is not None:
        raise ValueError(
            "A numbered column is filled by its sequence: it cannot also be "
            "computed, auto or have a default"
        )
    if numbering.scope_column == column.name:
        raise ValueError("A numbered column cannot be its own scope_column")
    if numbering.scope_column is not None and column.unique:
        # Every scope starts at 1: unique across the table would refuse the
        # second scope's first number. Unique per scope is built in.
        raise ValueError(
            "A numbered column with a scope_column cannot also be unique: its "
            "numbers are unique per scope already"
        )


def sequence_backed(column: ColumnSchema) -> bool:
    """Whether the column is a database sequence (``SERIAL``) underneath.

    A SERIAL column, or an auto INTEGER, which the schema manager also creates
    as SERIAL. A value written into one by hand is kept, and the sequence is
    moved past it before the write (``record_sequences.advance_serials``).
    """
    return column.type == DatastoreDataType.SERIAL or (
        column.type == DatastoreDataType.INTEGER and column.auto
    )


def settle_serial(column: ColumnSchema) -> None:
    """Mark a SERIAL column ``auto``: its sequence fills every row.

    A SERIAL column is ``NOT NULL DEFAULT nextval(...)`` in the database
    whatever the definition says, so ``auto`` is the only thing it can be.
    Without it the column was declared ``SERIAL NULL``, which PostgreSQL
    refuses, or -- with ``required`` -- every create had to carry a value the
    sequence was there to provide. Set on every parse, so a SERIAL column
    stored before this rule reads as auto too, with no migration. ``required``
    is left as sent: a bundle's columns are compared with what was stored.
    """
    if column.type == DatastoreDataType.SERIAL and not column.computed:
        column.auto = True


def check_serial_defaults(columns: Sequence[ColumnSchema]) -> None:
    """Refuse a default on a SERIAL column being defined.

    Checked when a table or column is defined rather than on every parse: a
    SERIAL column stored with a default (which the DDL dropped) must still
    read back.
    """
    for column in columns:
        if column.type == DatastoreDataType.SERIAL and column.default is not None:
            raise DatastoreValidationError(
                f"Column '{column.name}' is SERIAL: its sequence numbers every "
                "row, so it cannot have a default. Remove the default, or make "
                "it an INTEGER column if it should start from a fixed value.",
                details={"errors": [{"field": column.name, "reason": "default"}]},
            )


#: Column types a scope can be. Each has one text form per value, so the
#: counter's scope key and the unique index agree on what one scope is: a
#: NUMERIC ``1`` and ``1.0``, or two spellings of one timestamp, would be two
#: counters but one scope to the index.
SCOPE_TYPES = frozenset(
    {
        DatastoreDataType.TEXT,
        DatastoreDataType.ENUM,
        DatastoreDataType.FILE_PATH,
        DatastoreDataType.INTEGER,
        DatastoreDataType.BOOLEAN,
        DatastoreDataType.UUID,
        DatastoreDataType.USER,
    }
)


def check_numbered_scopes(columns: Sequence[ColumnSchema]) -> None:
    """Every ``scope_column`` names another, stored column of the same table."""
    by_name = {column.name: column for column in columns}
    for column in columns:
        scope = column.sequence.scope_column if column.sequence else None
        if scope is None:
            continue
        target = by_name.get(scope)
        if target is None or target.computed:
            raise DatastoreValidationError(
                f"Column '{column.name}' is numbered per '{scope}', which is not "
                "a stored column of this table"
            )
        if target.type not in SCOPE_TYPES:
            raise DatastoreValidationError(
                f"Column '{column.name}' is numbered per '{scope}', a "
                f"{target.type.value} column; a scope must be one of "
                + ", ".join(sorted(kind.value for kind in SCOPE_TYPES))
            )


def check_scope_removal(columns: Sequence[ColumnSchema], removed: str) -> None:
    """Refuse removing a column another is numbered per.

    Without it the counter would carry on under the empty scope and restart
    every scope's numbering at 1 -- the numbers already stored would repeat.
    """
    for column in columns:
        if column.sequence is not None and column.sequence.scope_column == removed:
            raise DatastoreValidationError(
                f"Column '{removed}' cannot be removed: column '{column.name}' is "
                f"numbered per it. Remove '{column.name}' first.",
                details={"errors": [{"field": removed, "reason": "numbered_scope"}]},
            )


#: The counter key of the one sequence an unscoped column has, which is also
#: the one rows with no scope value (NULL) share. A scope value's key is
#: ``SCOPE_VALUE_MARK`` followed by its text, so the empty string is a scope
#: of its own rather than the same one as NULL.
NO_SCOPE = ""
SCOPE_VALUE_MARK = "="


def scope_key(column: ColumnSchema, row: Mapping[str, object]) -> str:
    """The counter a new row of ``column`` takes its number from."""
    scope_column = column.sequence.scope_column if column.sequence else None
    if scope_column is None:
        return NO_SCOPE
    value = row.get(scope_column)
    if value is None:
        return NO_SCOPE
    return SCOPE_VALUE_MARK + _scope_text(value)


def _scope_text(value: object) -> str:
    """One text per scope value, as the database would compare them."""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    if isinstance(value, UUID) or len(text) < 32:
        return text
    # A UUID written as text has more than one spelling; the database stores
    # one. Two scopes that only look alike here share a counter, which costs
    # gaps, never a repeated number.
    try:
        return str(UUID(text))
    except ValueError:
        return text


_INDEX_PREFIX = "uq_"
_INDEX_SUFFIX = "_numbered"
_INDEX_STEM_BUDGET = 63 - len(_INDEX_PREFIX) - len(_INDEX_SUFFIX) - 8 - 1


def numbered_index_name(table_name: str, column_name: str) -> str:
    """The unique index backing ``column_name``'s numbers, length-safe.

    PostgreSQL truncates identifiers at 63 bytes silently; the digest of the
    full pair keeps two long names from sharing one index name.
    """
    digest = blake2b(f"{table_name}.{column_name}".encode(), digest_size=4).hexdigest()
    stem = table_name.encode()[:_INDEX_STEM_BUDGET].decode("utf-8", "ignore")
    return f"{_INDEX_PREFIX}{stem}_{digest}{_INDEX_SUFFIX}"


def is_numbered_index(name: str) -> bool:
    return name.startswith(_INDEX_PREFIX) and name.endswith(_INDEX_SUFFIX)


def numbered_index_sql(schema_name: str, table_name: str, column: ColumnSchema) -> str:
    """``CREATE UNIQUE INDEX`` making ``column``'s numbers unique per scope.

    Partial on the number being set: rows that were there before the column
    was added have none, and are not duplicates of each other. ``NULLS NOT
    DISTINCT`` makes the NULL scope one scope, as the counter treats it.
    """
    numbering = column.sequence
    assert numbering is not None
    keys = [f'"{column.name}"']
    if numbering.scope_column is not None:
        keys.insert(0, f'"{numbering.scope_column}"')
    return (
        f'CREATE UNIQUE INDEX "{numbered_index_name(table_name, column.name)}" '
        f'ON "{schema_name}"."{table_name}" ({", ".join(keys)}) '
        f'NULLS NOT DISTINCT WHERE "{column.name}" IS NOT NULL'
    )


def numbered_columns(columns: Sequence[ColumnSchema]) -> list[ColumnSchema]:
    return [column for column in columns if column.sequence is not None]


def format_number(numbering: NumberingOptions, number: int, *, text: bool) -> object:
    """The value stored for ``number``: the bare int, or prefixed and padded text."""
    if not text:
        return number
    return f"{numbering.prefix}{number:0{numbering.pad}d}"


def parse_number(
    numbering: NumberingOptions, value: object, *, column_name: str
) -> int:
    """The number in a value written by hand, so the counter can move past it.

    Raises ``DatastoreValidationError`` for a value without the column's shape:
    a number the counter cannot read is one it could hand out again.
    """
    if isinstance(value, bool):
        raise _shape_error(numbering, column_name, value)
    if isinstance(value, int):
        number = value
    else:
        text = str(value)
        digits = text.removeprefix(numbering.prefix) if numbering.prefix else text
        if (numbering.prefix and not text.startswith(numbering.prefix)) or not (
            digits.isascii() and digits.isdigit()
        ):
            raise _shape_error(numbering, column_name, value)
        number = int(digits)
    if number < 1:
        raise _shape_error(numbering, column_name, value)
    return number


def _shape_error(
    numbering: NumberingOptions, column_name: str, value: object
) -> DatastoreValidationError:
    shape = f"'{numbering.prefix}' followed by digits" if numbering.prefix else "digits"
    return DatastoreValidationError(
        f"Column '{column_name}' is numbered: a value written by hand must be "
        f"{shape} (a number from 1), got {value!r}",
        details={"errors": [{"field": column_name, "reason": "sequence_shape"}]},
    )


__all__ = [
    "MAX_PAD",
    "NO_SCOPE",
    "SCOPE_TYPES",
    "SCOPE_VALUE_MARK",
    "NumberingOptions",
    "check_numbered_column",
    "check_numbered_scopes",
    "check_scope_removal",
    "check_serial_defaults",
    "format_number",
    "is_numbered_index",
    "numbered_columns",
    "numbered_index_name",
    "numbered_index_sql",
    "parse_number",
    "scope_key",
    "sequence_backed",
    "settle_serial",
]
