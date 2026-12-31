"""A SERIAL column numbers rows whatever else its definition says.

PostgreSQL makes ``SERIAL`` NOT NULL with a DEFAULT of its own sequence. A
definition that left ``auto`` out used to become ``SERIAL NULL``, which the
database refuses, or -- with ``required`` -- a column every create had to fill
by hand. So SERIAL is always ``auto``, on every parse (a column stored before
the rule reads the same way), and its DDL is bare ``SERIAL``.

The matrix walks every combination of type, ``auto``, ``required``,
``sequence`` and ``default`` a definition can send, and checks the three places
that must agree on it: what the column parses to, the DDL it becomes, and
whether a create has to carry a value for it.
"""

from __future__ import annotations

import itertools
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.modules.datastore.domain.datastore_entities import (
    ColumnSchema,
    DatastoreDataType,
    DatastoreTableEntity,
)
from app.modules.datastore.domain.errors import DatastoreValidationError
from app.modules.datastore.infrastructure.schema_manager import SchemaManager
from app.modules.datastore.services.record_validator import RecordValidator
from app.modules.datastore.services.table_context import TableContext

pytestmark = pytest.mark.unit

SERIAL = DatastoreDataType.SERIAL
INTEGER = DatastoreDataType.INTEGER
TEXT = DatastoreDataType.TEXT

_DEFAULTS = {SERIAL: 5, INTEGER: 5, TEXT: "x"}
_DEFAULT_SQL = {INTEGER: "5", TEXT: "'x'"}
_SEQUENCES = {INTEGER: {}, TEXT: {"prefix": "INV-", "pad": 4}, SERIAL: {}}


def _definition(
    type_: DatastoreDataType, auto: bool, required: bool, sequence: bool, default: bool
) -> dict[str, Any]:
    body: dict[str, Any] = {"name": "n", "type": type_.value}
    if auto:
        body["auto"] = True
    if required:
        body["required"] = True
    if sequence:
        body["sequence"] = _SEQUENCES[type_]
    if default:
        body["default"] = _DEFAULTS[type_]
    return body


def _column_refusal(
    type_: DatastoreDataType, auto: bool, sequence: bool, default: bool
) -> str | None:
    """What the column alone refuses, as the spec says it; ``None`` if nothing."""
    if sequence and type_ == SERIAL:
        return "Only TEXT and INTEGER"
    if sequence and (auto or default):
        return "filled by its sequence"
    if auto and type_ == TEXT:
        return "Auto columns must be"
    return None


_MATRIX = list(
    itertools.product(
        [SERIAL, INTEGER, TEXT],
        [False, True],
        [False, True],
        [False, True],
        [False, True],
    )
)


def _case_id(case: tuple) -> str:
    type_, auto, required, sequence, default = case
    flags = [
        name
        for name, on in (
            ("auto", auto),
            ("required", required),
            ("sequence", sequence),
            ("default", default),
        )
        if on
    ]
    return "-".join([type_.value, *flags]) if flags else type_.value


def _table(columns: list[ColumnSchema], *, primary_key: str = "id") -> TableContext:
    return TableContext(
        pod_id=uuid4(),
        table_id=uuid4(),
        table_name="things",
        schema_name="pod_test",
        columns=columns,
        primary_key_column=primary_key,
        enable_rls=False,
    )


def _ddl(column: ColumnSchema) -> str:
    return SchemaManager.__new__(SchemaManager)._column_definition("pod_test", column)


@pytest.mark.parametrize("case", _MATRIX, ids=[_case_id(c) for c in _MATRIX])
def test_every_definition_parses_builds_and_validates_consistently(case):
    type_, auto, required, sequence, default = case
    body = _definition(type_, auto, required, sequence, default)
    refusal = _column_refusal(type_, auto, sequence, default)

    if refusal is not None:
        with pytest.raises(ValidationError, match=refusal):
            ColumnSchema.model_validate(body)
        return

    column = ColumnSchema.model_validate(body)
    is_serial = type_ == SERIAL
    sequence_backed = is_serial or (type_ == INTEGER and auto)

    # Parsed: SERIAL is always auto; nothing else changes what was sent.
    assert column.auto is (auto or is_serial)
    assert column.required is required

    # Defined as part of a table: SERIAL refuses a default it could never use.
    entity = DatastoreTableEntity(
        pod_id=uuid4(), table_name="things", columns=[column], enable_rls=False
    )
    if is_serial and default:
        with pytest.raises(DatastoreValidationError, match="cannot have a default"):
            entity.validate_structure()
        return
    entity.validate_structure()

    # The DDL: a sequence-backed column is bare SERIAL, never NULL or DEFAULT.
    ddl = _ddl(column)
    if sequence_backed:
        assert ddl == '"n" SERIAL'
    else:
        expected = f'"n" {type_.value} {"NOT NULL" if required else "NULL"}'
        if default:
            expected += f" DEFAULT {_DEFAULT_SQL[type_]}"
        assert ddl == expected

    # A create without a value: only a plain required column demands one.
    must_give = required and not column.auto and not sequence and not default
    validator = RecordValidator(_table([column]))
    assert validator._must_be_given(column) is must_give
    valid, errors, _ = validator.validate({}, is_creation=True)
    assert valid is not must_give, errors


@pytest.mark.parametrize(
    "stored",
    [
        {"name": "n", "type": "SERIAL", "auto": False, "required": True},
        {"name": "n", "type": "SERIAL", "auto": False},
        {"name": "n", "type": "SERIAL", "required": True},
        {"name": "n", "type": "SERIAL"},
    ],
)
def test_a_serial_column_stored_without_auto_reads_as_auto(stored):
    """Metadata written before the rule is normalised on read: no migration."""
    column = ColumnSchema.model_validate(stored)

    assert column.auto is True
    assert column.required is stored.get("required", False)
    validator = RecordValidator(_table([column]))
    assert validator._must_be_given(column) is False
    valid, errors, _ = validator.validate({"n": 7}, is_creation=True)
    assert valid, errors
    assert _ddl(column) == '"n" SERIAL'


def test_a_normalised_serial_column_round_trips_unchanged():
    """A bundle compares a stored table with itself: a second parse moves nothing."""
    once = ColumnSchema.model_validate(
        {"name": "n", "type": "SERIAL", "required": True}
    )
    twice = ColumnSchema.model_validate(once.model_dump(mode="json"))

    assert twice == once
    assert twice.model_dump(mode="json") == once.model_dump(mode="json")


def test_a_serial_column_stored_with_a_default_still_reads():
    """The old DDL dropped such a default; refusing it on read would lose the table."""
    column = ColumnSchema.model_validate(
        {"name": "n", "type": "SERIAL", "auto": True, "default": 5}
    )

    assert column.auto is True
    assert _ddl(column) == '"n" SERIAL'


def test_adding_a_serial_column_with_a_default_is_refused():
    entity = DatastoreTableEntity(
        pod_id=uuid4(),
        table_name="things",
        columns=[ColumnSchema(name="title", type=TEXT)],
        enable_rls=False,
    )
    column = ColumnSchema(name="n", type=SERIAL, default=1)

    with pytest.raises(DatastoreValidationError, match="'n' is SERIAL"):
        entity.add_column(column, actor_id=uuid4())
    assert [c.name for c in entity.columns] == ["title"]


def test_a_computed_column_typed_serial_is_not_made_auto():
    """``auto`` and ``computed`` exclude each other; the expression wins."""
    column = ColumnSchema(
        name="n", type=SERIAL, computed=True, expression="price * qty"
    )

    assert column.auto is False


def test_a_unique_serial_column_keeps_its_unique_clause():
    column = ColumnSchema(name="n", type=SERIAL, unique=True)

    assert _ddl(column) == '"n" SERIAL UNIQUE'


# --- The DDL the schema manager actually sends ---------------------------------


class _Catalog:
    def scalar(self) -> bool:
        return True


@asynccontextmanager
async def _savepoint():
    yield


def _recording_manager() -> tuple[SchemaManager, SimpleNamespace]:
    execute = AsyncMock(return_value=_Catalog())
    connection = SimpleNamespace(
        execute=execute,
        exec_driver_sql=execute,
        scalar=AsyncMock(return_value=True),
        begin_nested=_savepoint,
    )

    @asynccontextmanager
    async def begin():
        yield connection

    manager = SchemaManager(
        engine=SimpleNamespace(begin=begin), session_factory=object()
    )
    return manager, connection


def _sent(connection: SimpleNamespace, keyword: str) -> str:
    return next(
        str(call.args[0])
        for call in connection.execute.await_args_list
        if keyword in str(call.args[0])
    )


_SERIAL_SHAPES = [
    {"type": "SERIAL"},
    {"type": "SERIAL", "required": True},
    {"type": "SERIAL", "auto": True},
    {"type": "SERIAL", "auto": False, "required": True},
    {"type": "INTEGER", "auto": True},
    {"type": "INTEGER", "auto": True, "required": True},
]


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", _SERIAL_SHAPES, ids=str)
async def test_create_table_sends_bare_serial(shape):
    manager, connection = _recording_manager()
    columns = [
        ColumnSchema(name="title", type=TEXT),
        ColumnSchema.model_validate({"name": "n", **shape}),
    ]

    await manager.create_table(uuid4(), "things", "id", columns, enable_rls=False)

    ddl = _sent(connection, "CREATE TABLE")
    assert '"n" SERIAL,' in ddl or ddl.endswith('"n" SERIAL)')
    assert '"n" SERIAL NULL' not in ddl
    assert '"n" SERIAL NOT NULL' not in ddl
    assert '"title" TEXT NULL' in ddl


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", _SERIAL_SHAPES, ids=str)
async def test_create_table_with_a_serial_primary_key(shape):
    manager, connection = _recording_manager()
    columns = [ColumnSchema.model_validate({"name": "n", **shape})]

    await manager.create_table(uuid4(), "things", "n", columns, enable_rls=False)

    ddl = _sent(connection, "CREATE TABLE")
    assert '"n" SERIAL PRIMARY KEY' in ddl
    assert "NULL" not in ddl.split('"n" SERIAL PRIMARY KEY')[1].split(",")[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", _SERIAL_SHAPES, ids=str)
async def test_add_column_sends_bare_serial(shape):
    manager, connection = _recording_manager()
    column = ColumnSchema.model_validate({"name": "n", **shape})

    await manager.add_column(uuid4(), "things", column, known_columns={"title"})

    ddl = _sent(connection, "ADD COLUMN")
    assert ddl.endswith('ADD COLUMN "n" SERIAL')


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("shape", "clause"),
    [
        ({"type": "INTEGER"}, '"n" INTEGER NULL'),
        ({"type": "INTEGER", "required": True}, '"n" INTEGER NOT NULL'),
        ({"type": "INTEGER", "default": 3}, '"n" INTEGER NULL DEFAULT 3'),
        ({"type": "UUID", "auto": True}, '"n" UUID NOT NULL DEFAULT gen_random_uuid()'),
    ],
    ids=str,
)
async def test_create_table_and_add_column_agree_on_other_columns(shape, clause):
    """One helper builds both: a column is the same new or added."""
    column = ColumnSchema.model_validate({"name": "n", **shape})
    created, create_conn = _recording_manager()
    added, add_conn = _recording_manager()

    await created.create_table(uuid4(), "t", "id", [column], enable_rls=False)
    await added.add_column(uuid4(), "t", column, known_columns=set())

    assert clause in _sent(create_conn, "CREATE TABLE")
    assert _sent(add_conn, "ADD COLUMN").endswith(f"ADD COLUMN {clause}")
