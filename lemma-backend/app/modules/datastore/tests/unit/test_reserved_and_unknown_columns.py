"""A declared column never vanishes, and a write naming no column says so.

The bug these pin: a bundle declared ``user_id`` on a table without row-level
security, the importer dropped it as the platform's row owner, and every write
naming it then failed with "Table or relation 'fac_member' does not exist" --
Postgres's ``column "user_id" of relation "fac_member" does not exist`` read as
a missing table.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.modules.datastore.domain.datastore_entities import (
    ColumnSchema,
    DatastoreDataType,
    DatastoreTableEntity,
    materialize_table_columns,
)
from app.modules.datastore.domain.errors import (
    DatastoreReservedResourceError,
    DatastoreValidationError,
)
from app.modules.datastore.domain.reserved_columns import (
    is_platform_column,
    refuse_reserved_columns,
    reserved_column_names,
)
from app.modules.datastore.infrastructure.db_error_parser import parse_db_error
from app.modules.datastore.services.record_validator import RecordValidator
from app.modules.datastore.services.table_context import TableContext

_MEMBER_COLUMNS = [
    ColumnSchema(name="display_name", type=DatastoreDataType.TEXT),
    ColumnSchema(name="author_user_id", type=DatastoreDataType.USER),
]


def _ctx(*, enable_rls: bool, columns: list[ColumnSchema]) -> TableContext:
    return TableContext(
        pod_id=uuid4(),
        table_id=uuid4(),
        table_name="fac_member",
        schema_name="pod_test",
        columns=materialize_table_columns(
            "id", columns, enable_rls=enable_rls, table_name="fac_member"
        ),
        primary_key_column="id",
        enable_rls=enable_rls,
    )


class TestReservedNames:
    def test_user_id_is_reserved_only_with_row_level_security(self):
        assert reserved_column_names(enable_rls=False) == {"created_at", "updated_at"}
        assert reserved_column_names(enable_rls=True) == {
            "created_at",
            "updated_at",
            "user_id",
        }
        assert is_platform_column("user_id", enable_rls=True)
        assert not is_platform_column("user_id", enable_rls=False)

    def test_a_declared_user_id_is_kept_on_a_table_without_rls(self):
        user = ColumnSchema(name="user_id", type=DatastoreDataType.USER)
        columns = materialize_table_columns(
            "id", [*_MEMBER_COLUMNS, user], enable_rls=False, table_name="fac_member"
        )
        kept = next(c for c in columns if c.name == "user_id")
        assert kept.type is DatastoreDataType.USER
        assert not kept.system

    def test_a_declared_user_id_is_refused_with_rls_naming_the_table(self):
        user = ColumnSchema(name="user_id", type=DatastoreDataType.USER)
        with pytest.raises(DatastoreValidationError) as raised:
            materialize_table_columns(
                "id", [user], enable_rls=True, table_name="fac_member"
            )
        assert raised.value.message == (
            "Column 'user_id' on table 'fac_member' is reserved for the row owner "
            "on tables with row-level security; rename it, e.g. 'member_user_id'."
        )
        assert raised.value.details["reason"] == "reserved_column"

    @pytest.mark.parametrize("enable_rls", [True, False])
    @pytest.mark.parametrize("name", ["created_at", "updated_at"])
    def test_timestamps_are_reserved_on_every_table(self, name, enable_rls):
        with pytest.raises(DatastoreValidationError, match=f"'{name}' on table 't'"):
            refuse_reserved_columns("t", [name], enable_rls=enable_rls)

    def test_every_clash_is_named_at_once(self):
        with pytest.raises(DatastoreValidationError) as raised:
            refuse_reserved_columns(
                "t", ["user_id", "created_at", "title"], enable_rls=True
            )
        assert raised.value.details["columns"] == ["created_at", "user_id"]

    def test_adding_a_reserved_column_is_refused_with_the_same_message(self):
        table = DatastoreTableEntity(
            pod_id=uuid4(),
            table_name="fac_member",
            columns=list(_MEMBER_COLUMNS),
            enable_rls=True,
        )
        user = ColumnSchema(name="user_id", type=DatastoreDataType.USER)
        with pytest.raises(DatastoreValidationError, match="reserved for the row"):
            table.add_column(user, actor_id=uuid4())

    def test_a_declared_user_id_can_be_removed_without_rls(self):
        user = ColumnSchema(name="user_id", type=DatastoreDataType.USER)
        table = DatastoreTableEntity(
            pod_id=uuid4(),
            table_name="fac_member",
            columns=[*_MEMBER_COLUMNS, user],
            enable_rls=False,
        )
        table.remove_column("user_id", actor_id=uuid4())
        assert "user_id" not in {c.name for c in table.columns}

        rls = DatastoreTableEntity(
            pod_id=uuid4(), table_name="t", columns=list(_MEMBER_COLUMNS)
        )
        with pytest.raises(DatastoreReservedResourceError):
            rls.remove_column("user_id", actor_id=uuid4())


class TestUnknownColumns:
    def test_a_write_naming_no_column_is_refused_before_the_database(self):
        validator = RecordValidator(_ctx(enable_rls=False, columns=_MEMBER_COLUMNS))
        ok, errors, details = validator.validate(
            {"display_name": "Ada", "user_id": None}, is_creation=True
        )
        assert not ok
        assert errors == [
            (
                "No column 'user_id' on table 'fac_member'; its columns are: "
                "author_user_id, display_name, id"
            )
        ]
        assert details[0]["reason"] == "unknown_column"

    def test_an_update_naming_no_column_is_refused(self):
        validator = RecordValidator(_ctx(enable_rls=False, columns=_MEMBER_COLUMNS))
        with pytest.raises(DatastoreValidationError, match="No column 'nope'"):
            validator.validate_update({"nope": 1})

    def test_platform_columns_are_known(self):
        rls = RecordValidator(_ctx(enable_rls=True, columns=_MEMBER_COLUMNS))
        errors, _ = rls.unknown_columns({"user_id": "x", "created_at": "y", "id": 1})
        assert errors == []
        plain = RecordValidator(_ctx(enable_rls=False, columns=_MEMBER_COLUMNS))
        errors, _ = plain.unknown_columns({"created_at": "y", "updated_at": "z"})
        assert errors == []

    def test_a_declared_user_id_is_a_known_column_without_rls(self):
        user = ColumnSchema(name="user_id", type=DatastoreDataType.USER)
        validator = RecordValidator(
            _ctx(enable_rls=False, columns=[*_MEMBER_COLUMNS, user])
        )
        ok, errors, _ = validator.validate({"user_id": None}, is_creation=True)
        assert ok, errors


class _Driver(Exception):
    def __init__(self, message: str, sqlstate: str | None) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate


class TestUndefinedIdentifierMapping:
    _INSERT = 'column "user_id" of relation "fac_member" does not exist'

    @pytest.mark.parametrize("sqlstate", ["42703", None])
    def test_an_unknown_column_in_an_insert_is_not_a_missing_table(self, sqlstate):
        msg, details, cls = parse_db_error(
            _Driver(self._INSERT, sqlstate),
            table_name="fac_member",
            columns=_MEMBER_COLUMNS,
        )
        assert cls is DatastoreValidationError
        assert msg == (
            "Table 'fac_member' has no column 'user_id'; its columns are: "
            "author_user_id, display_name."
        )
        assert "does not exist" not in msg
        assert details == {
            "field": "user_id",
            "reason": "unknown_column",
            "known_columns": ["author_user_id", "display_name"],
        }

    def test_the_relation_in_the_message_names_the_table_when_none_is_given(self):
        msg, _details, _cls = parse_db_error(_Driver(self._INSERT, None))
        assert msg == "Table 'fac_member' has no column 'user_id'."

    @pytest.mark.parametrize("sqlstate", ["42P01", None])
    def test_a_missing_table_is_still_a_missing_table(self, sqlstate):
        msg, details, _cls = parse_db_error(
            _Driver('relation "pod_x.ghost" does not exist', sqlstate)
        )
        assert msg == "Table or relation 'pod_x.ghost' does not exist."
        assert details == {"relation": "pod_x.ghost"}

    def test_the_sqlstate_decides_over_the_wording(self):
        msg, _details, _cls = parse_db_error(
            _Driver("undefined column", "42703"), table_name="fac_member"
        )
        assert msg == "Table 'fac_member' has no column '?'."
