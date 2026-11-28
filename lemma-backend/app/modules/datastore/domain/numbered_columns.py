"""Numbered columns: human numbers a table hands out itself (``INV-00042``).

A SERIAL column numbers rows, but its numbers are the database's: shared by the
whole table, refusing a value written by hand, and with no shape a person would
put on an invoice. A *numbered* column is a TEXT or INTEGER column declared with
``sequence``: each new row gets the next number for its scope, formatted with
the column's ``prefix`` and zero-padded to ``pad`` digits.

* ``scope_column`` numbers each value of another column separately -- tickets
  per project, ``1, 2, 3`` in each.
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

from collections.abc import Sequence
from typing import TYPE_CHECKING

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
            "project). Rows with no value in it share one sequence."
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
    "NumberingOptions",
    "check_numbered_column",
    "check_numbered_scopes",
    "format_number",
    "numbered_columns",
    "parse_number",
]
