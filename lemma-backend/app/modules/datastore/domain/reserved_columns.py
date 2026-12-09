"""Column names the platform keeps for itself, and the one refusal that says so.

Every table has ``created_at`` and ``updated_at``; a table with row-level
security also has ``user_id``, the row owner its policy reads. Those are the
reserved names. On a table *without* row-level security ``user_id`` is not
reserved: nothing of the platform's lives there, so a declared ``user_id`` is an
ordinary column like any other.

A declared column that collides with a reserved name is refused, never dropped:
dropping it left a table without the column its author declared, and every write
that named it failed later, far from the cause. ``lemma_pod_bundle`` mirrors this
rule and this wording for bundles (``normalize.reserved_column_refusal``), so a
bundle is refused at plan time with the sentence the table create would give.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.modules.datastore.domain.errors import DatastoreValidationError

#: The row owner of a table with row-level security.
ROW_OWNER_COLUMN = "user_id"
#: On every table, whatever its row policy.
TIMESTAMP_COLUMNS = frozenset({"created_at", "updated_at"})

#: What each reserved name is for, and a name to use instead.
_RESERVED_FOR = {
    "created_at": ("the time a row was created", "source_created_at"),
    "updated_at": ("the time a row last changed", "source_updated_at"),
    "user_id": (
        "the row owner on tables with row-level security",
        "member_user_id",
    ),
}


def reserved_column_names(*, enable_rls: bool) -> frozenset[str]:
    """The names a table's own columns may not take."""
    if enable_rls:
        return TIMESTAMP_COLUMNS | {ROW_OWNER_COLUMN}
    return TIMESTAMP_COLUMNS


def reserved_column_message(table_name: str, column_name: str) -> str:
    purpose, instead = _RESERVED_FOR[column_name]
    return (
        f"Column '{column_name}' on table '{table_name}' is reserved for "
        f"{purpose}; rename it, e.g. '{instead}'."
    )


def refuse_reserved_columns(
    table_name: str, column_names: Iterable[str], *, enable_rls: bool
) -> None:
    """Raise when any of ``column_names`` is reserved on this table."""
    reserved = reserved_column_names(enable_rls=enable_rls)
    clashes = sorted({name for name in column_names if name in reserved})
    if clashes:
        raise DatastoreValidationError(
            " ".join(reserved_column_message(table_name, name) for name in clashes),
            details={
                "table": table_name,
                "columns": clashes,
                "reason": "reserved_column",
            },
        )


def is_platform_column(name: str, *, enable_rls: bool) -> bool:
    """Whether the platform, not the writer, owns this column's value."""
    return name in reserved_column_names(enable_rls=enable_rls)


__all__ = [
    "ROW_OWNER_COLUMN",
    "TIMESTAMP_COLUMNS",
    "is_platform_column",
    "refuse_reserved_columns",
    "reserved_column_message",
    "reserved_column_names",
]
