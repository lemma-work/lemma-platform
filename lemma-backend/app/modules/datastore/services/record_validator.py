"""Validation rules for datastore records against a table schema.

Extracted from ``TableContext`` (which is now a pure schema/operation data
holder) so record validation lives in one focused, unit-testable place.
"""

from __future__ import annotations

from typing import Any

from app.modules.datastore.domain.datastore_entities import (
    ColumnSchema,
    DatastoreDataType,
)
from app.modules.datastore.domain.errors import DatastoreValidationError
from app.modules.datastore.domain.numbered_columns import sequence_backed
from app.modules.datastore.domain.reserved_columns import reserved_column_names
from app.modules.datastore.domain.row_security import CONTACT_COLUMN
from app.modules.datastore.services.record_size_policy import configured_size_errors
from app.modules.datastore.services.table_context import TableContext
from app.modules.datastore.services.value_converter import ValueConverter


def convert_record(
    columns: list[ColumnSchema],
    data: dict[str, Any],
    *,
    skip_computed: bool = True,
    skip_auto: bool = True,
) -> dict[str, Any]:
    """Type-convert a record against its columns, raising a domain error."""
    try:
        return ValueConverter.convert_record(
            data, columns, skip_computed=skip_computed, skip_auto=skip_auto
        )
    except ValueError as exc:
        raise DatastoreValidationError(str(exc)) from exc


_PK_AUTO_TYPES = {
    DatastoreDataType.UUID,
    DatastoreDataType.USER,
    DatastoreDataType.SERIAL,
}
_SYSTEM_OVERRIDABLE_COLUMNS = {"created_at", "updated_at"}


class RecordValidator:
    """Validates record payloads against a table's column schema."""

    def __init__(self, ctx: TableContext) -> None:
        self.ctx = ctx

    @staticmethod
    def allows_creation_override(column: ColumnSchema) -> bool:
        """System timestamp columns whose values a creator may explicitly set."""
        return column.system and column.name in _SYSTEM_OVERRIDABLE_COLUMNS

    def strip_system_write_overrides(self, data: dict[str, Any]) -> dict[str, Any]:
        """Drop creator-supplied values for system-managed timestamp columns."""
        return {
            key: value
            for key, value in data.items()
            if not (
                (column := self.ctx.get_column(key)) is not None
                and self.allows_creation_override(column)
            )
        }

    def unknown_columns(
        self, data: dict[str, Any]
    ) -> tuple[list[str], list[dict[str, object]]]:
        """A finding for every key the table has no column for.

        Checked before the database sees the row: Postgres names an unknown
        column in an INSERT as ``column "x" of relation "t" does not exist``,
        which used to come back as the table not existing.
        """
        ctx = self.ctx
        known = {column.name for column in ctx.columns} | {ctx.primary_key_column}
        known |= reserved_column_names(enable_rls=ctx.enable_rls)
        if ctx.contact_owned:
            known.add(CONTACT_COLUMN)
        unknown = [key for key in data if key not in known]
        if not unknown:
            return [], []
        columns = sorted(column.name for column in ctx.columns if not column.system)
        listed = ", ".join(columns) or "none"
        return (
            [
                f"No column '{key}' on table '{ctx.table_name}'; "
                f"its columns are: {listed}"
                for key in unknown
            ],
            [
                {"field": key, "reason": "unknown_column", "known_columns": columns}
                for key in unknown
            ],
        )

    @staticmethod
    def _can_auto_generate_primary_key(pk_col: ColumnSchema) -> bool:
        return (
            pk_col.auto
            or pk_col.default is not None
            or pk_col.type in _PK_AUTO_TYPES
            or pk_col.sequence is not None
        )

    def _refused_auto_value(self, col: ColumnSchema) -> str | None:
        """Why a value given for ``col`` on create is refused.

        ``""`` when it is allowed and the column's other checks still apply;
        ``None`` when it is allowed and the column needs no further checks (an
        override of a system column, or a hand-written number for a sequence,
        which the write moves the sequence past); otherwise the column's kind.
        """
        if not col.auto or col.name == self.ctx.primary_key_column:
            return ""
        if self.allows_creation_override(col):
            return None
        if not col.system and sequence_backed(col):
            return None
        return "system-managed" if col.system else "auto-generated"

    def _must_be_given(self, col: ColumnSchema) -> bool:
        """Whether a create must carry a value for ``col``."""
        return (
            col.required
            and col.name != self.ctx.primary_key_column
            and not col.auto
            and not col.computed
            and col.default is None
            and col.sequence is None
        )

    def validate_update(self, data: dict[str, Any]) -> None:
        """Refuse an update payload, or return.

        The create-side rules live in :meth:`validate`, which reports rather
        than raises because a creator wants every problem at once. An update is
        checked column by column against what was actually submitted, so it
        raises on the first set of findings. Both go through
        :func:`configured_size_errors`, so "too large" cannot mean two
        different things depending on which way a row is written.
        """
        ctx = self.ctx
        errors, error_details = self.unknown_columns(data)

        for key, value in data.items():
            column = ctx.get_column(key)
            if column is None:
                continue
            if key == ctx.primary_key_column:
                errors.append(f"Cannot modify primary key column '{key}'")
                error_details.append({"field": key, "reason": "primary_key"})
            elif column.computed:
                errors.append(f"Cannot provide value for computed column '{key}'")
                error_details.append({"field": key, "reason": "computed"})
            elif column.system and not self.allows_creation_override(column):
                errors.append(f"Cannot provide value for system-managed column '{key}'")
                error_details.append({"field": key, "reason": "system_managed"})
            elif column.sequence is not None:
                # Fixed when the row was made: a changed number is one the
                # counter has no record of, and could hand out again.
                errors.append(f"Cannot change numbered column '{key}'")
                error_details.append({"field": key, "reason": "numbered"})
            else:
                for message, detail in value_problems(key, column, value):
                    errors.append(message)
                    error_details.append(detail)

        size_messages, size_details = configured_size_errors(data)
        errors.extend(size_messages)
        error_details.extend(size_details)

        if errors:
            raise DatastoreValidationError(
                f"Invalid record data: {'; '.join(errors)}",
                details={"errors": error_details},
            )

    def validate(
        self,
        data: dict[str, Any],
        *,
        is_creation: bool = False,
    ) -> tuple[bool, list[str], list[dict[str, Any]]]:
        """Validate ``data`` against the table schema.

        Returns ``(is_valid, error_messages, error_details)`` where
        ``error_messages`` are human-readable strings and ``error_details``
        is a list of structured dicts suitable for the ``details`` field of
        :class:`DatastoreValidationError`.
        """
        ctx = self.ctx
        errors, details = self.unknown_columns(data)
        column_map = {col.name: col for col in ctx.columns}
        pk_col = ctx.get_primary_key_schema() if is_creation else None
        pk_auto_capable = (
            self._can_auto_generate_primary_key(pk_col) if pk_col else False
        )

        for col in ctx.columns:
            if col.computed and col.name in data:
                errors.append(f"Cannot provide value for computed column '{col.name}'")
                details.append({"field": col.name, "reason": "computed"})
            if is_creation and col.name in data:
                refused = self._refused_auto_value(col)
                if refused is None:
                    continue
                if refused:
                    errors.append(
                        f"Cannot provide value for {refused} column '{col.name}'"
                    )
                    details.append({"field": col.name, "reason": refused})
            if col.name not in data and self._must_be_given(col):
                errors.append(f"Missing required column '{col.name}'")
                details.append({"field": col.name, "reason": "required"})

        if is_creation and ctx.primary_key_column not in data and not pk_auto_capable:
            errors.append(f"Missing primary key column '{ctx.primary_key_column}'")
            details.append({"field": ctx.primary_key_column, "reason": "primary_key"})

        for key, value in data.items():
            col = column_map.get(key)
            if (
                col is not None
                and value is None
                and col.required
                and col.default is None
            ):
                errors.append(f"Column '{key}' cannot be null")
                details.append({"field": key, "reason": "not_null"})

            if col is not None:
                for message, detail in value_problems(key, col, value):
                    errors.append(message)
                    details.append(detail)

        size_messages, size_details = configured_size_errors(data)
        errors.extend(size_messages)
        details.extend(size_details)

        return (len(errors) == 0, errors, details)


def value_problems(
    key: str, column: ColumnSchema, value: object
) -> list[tuple[str, dict[str, Any]]]:
    """What is wrong with one value for one column, named by the column.

    The length is checked here, not left to the database: `VARCHAR(n)` refuses
    a longer value with an error that names no column, so the writer was told
    "value too long" and had to guess which field.
    """
    if value is None:
        return []
    if (
        column.type == DatastoreDataType.ENUM
        and column.options
        and value not in column.options
    ):
        allowed = ", ".join(column.options)
        return [
            (
                (
                    f"Value '{value}' is not allowed for column '{key}'. "
                    f"Allowed values: {allowed}"
                ),
                {
                    "field": key,
                    "reason": "enum",
                    "value": value,
                    "allowed_values": column.options,
                },
            )
        ]
    if column.max_length and isinstance(value, str) and len(value) > column.max_length:
        return [
            (
                (
                    f"Value for column '{key}' is {len(value)} characters; the "
                    f"column holds at most {column.max_length}. Shorten it."
                ),
                {
                    "field": key,
                    "reason": "max_length",
                    "max_length": column.max_length,
                    "length": len(value),
                },
            )
        ]
    return []
