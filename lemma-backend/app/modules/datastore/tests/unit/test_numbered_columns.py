"""Numbered columns: scopes, the unique index, and the scope column's removal."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from app.modules.datastore.domain.datastore_entities import (
    ColumnSchema,
    DatastoreDataType,
    DatastoreTableEntity,
)
from app.modules.datastore.domain.errors import DatastoreValidationError
from app.modules.datastore.domain.numbered_columns import (
    NumberingOptions,
    numbered_index_name,
    numbered_index_sql,
    scope_key,
)
from app.modules.datastore.infrastructure.db_error_parser import parse_db_error

pytestmark = pytest.mark.unit


def _line(scope: str | None = "project") -> ColumnSchema:
    return ColumnSchema(
        name="line",
        type=DatastoreDataType.INTEGER,
        sequence=NumberingOptions(scope_column=scope),
    )


def _table() -> DatastoreTableEntity:
    return DatastoreTableEntity(
        pod_id=uuid4(),
        table_name="tickets",
        primary_key_column="id",
        columns=[
            ColumnSchema(name="project", type=DatastoreDataType.TEXT),
            ColumnSchema(name="title", type=DatastoreDataType.TEXT),
            _line(),
        ],
    )


def test_a_null_scope_and_an_empty_scope_count_apart():
    column = _line()
    assert scope_key(column, {"project": None}) != scope_key(column, {"project": ""})
    assert scope_key(column, {}) == scope_key(column, {"project": None})
    assert scope_key(column, {"project": "a"}) != scope_key(column, {"project": "b"})


def test_one_uuid_is_one_scope_however_it_is_spelled():
    column = _line()
    value = uuid4()
    assert scope_key(column, {"project": value}) == scope_key(
        column, {"project": str(value).upper()}
    )
    assert scope_key(column, {"project": value.hex}) == scope_key(
        column, {"project": UUID(str(value))}
    )


def test_the_scope_column_cannot_be_removed_while_numbered_per():
    table = _table()
    with pytest.raises(DatastoreValidationError, match="numbered per it"):
        table.remove_column("project", actor_id=uuid4())
    assert [c.name for c in table.columns] == ["project", "title", "line"]

    table.remove_column("line", actor_id=uuid4())
    table.remove_column("project", actor_id=uuid4())
    assert [c.name for c in table.columns] == ["title"]


def test_a_scope_must_have_one_text_form_per_value():
    with pytest.raises(DatastoreValidationError, match="a scope must be one of"):
        DatastoreTableEntity(
            pod_id=uuid4(),
            table_name="tickets",
            primary_key_column="id",
            columns=[
                ColumnSchema(name="project", type=DatastoreDataType.FLOAT),
                _line(),
            ],
        ).validate_structure()


def test_a_scoped_numbered_column_cannot_also_be_unique_across_the_table():
    with pytest.raises(ValidationError, match="unique per scope already"):
        ColumnSchema(
            name="line",
            type=DatastoreDataType.INTEGER,
            unique=True,
            sequence=NumberingOptions(scope_column="project"),
        )


def test_the_unique_index_is_per_scope_and_treats_null_as_one_scope():
    sql = numbered_index_sql("pod_x", "tickets", _line())
    assert sql.startswith(
        f'CREATE UNIQUE INDEX "{numbered_index_name("tickets", "line")}"'
    )
    assert '("project", "line") NULLS NOT DISTINCT WHERE "line" IS NOT NULL' in sql
    unscoped = numbered_index_sql("pod_x", "tickets", _line(scope=None))
    assert '("line") NULLS NOT DISTINCT' in unscoped


def test_index_names_fit_postgres_and_stay_apart_for_long_names():
    long = "t" * 80
    first = numbered_index_name(long + "a", "n")
    second = numbered_index_name(long + "b", "n")
    assert len(first.encode()) <= 63
    assert first != second


def test_a_duplicate_number_is_a_validation_error_naming_the_column():
    index = numbered_index_name("tickets", "line")
    error = Exception(
        "<class 'asyncpg.exceptions.UniqueViolationError'>: duplicate key value "
        f'violates unique constraint "{index}"\n'
        "DETAIL:  Key (project, line)=(acme, 7) already exists."
    )
    message, details, kind = parse_db_error(
        error, table_name="tickets", columns=_table().columns
    )
    assert kind is DatastoreValidationError
    assert "'line'" in message
    assert "acme" not in message
    assert details == {"errors": [{"field": "line", "reason": "sequence_duplicate"}]}
