"""``user_id`` is the platform's only on a table with row-level security.

On a table without it a declared ``user_id`` is the author's own column: kept
on import, diffed like any other, and kept in seeded rows. A reserved name an
author declares is refused, naming the table, in the backend's own words.
"""

from __future__ import annotations

from lemma_pod_bundle.diff import _is_system_table_column, diff_table_columns
from lemma_pod_bundle.normalize import (
    _sanitize_table_payload_for_import,
    reserved_column_refusal,
    seed_strip_columns,
)


def _member(*, enable_rls: bool) -> dict:
    return {
        "name": "fac_member",
        "enable_rls": enable_rls,
        "columns": [
            {"name": "display_name", "type": "TEXT"},
            {"name": "user_id", "type": "USER"},
            {"name": "author_user_id", "type": "USER"},
        ],
    }


def test_user_id_is_a_system_column_only_with_rls():
    column = {"name": "user_id", "type": "USER"}
    assert _is_system_table_column(column, enable_rls=True)
    assert not _is_system_table_column(column, enable_rls=False)
    assert _is_system_table_column({"name": "created_at"}, enable_rls=False)
    assert _is_system_table_column({"name": "x", "system": True}, enable_rls=False)


def test_a_declared_user_id_survives_import_sanitizing_without_rls():
    sanitized = _sanitize_table_payload_for_import(_member(enable_rls=False))
    assert [c["name"] for c in sanitized["columns"]] == [
        "display_name",
        "user_id",
        "author_user_id",
    ]


def test_a_declared_user_id_is_refused_with_rls_naming_the_table():
    assert reserved_column_refusal("fac_member", _member(enable_rls=True)) == (
        "Column 'user_id' on table 'fac_member' is reserved for the row owner "
        "on tables with row-level security; rename it, e.g. 'member_user_id'."
    )
    assert reserved_column_refusal("fac_member", _member(enable_rls=False)) is None


def test_an_exported_system_user_id_is_not_refused():
    payload = _member(enable_rls=True)
    payload["columns"][1]["system"] = True
    assert reserved_column_refusal("fac_member", payload) is None


def test_a_table_missing_its_user_id_gains_it_on_upgrade():
    """The dev pod's table: made without the column the bundle declared."""
    existing = _member(enable_rls=False)
    existing["columns"] = [c for c in existing["columns"] if c["name"] != "user_id"]
    diff = diff_table_columns(existing, _member(enable_rls=False))
    assert [c["name"] for c in diff.to_add] == ["user_id"]


def test_seeded_rows_keep_a_user_id_the_table_declares():
    assert "user_id" not in seed_strip_columns(_member(enable_rls=False)["columns"])
    rls = [{"name": "user_id", "type": "UUID", "system": True}]
    assert "user_id" in seed_strip_columns(rls)
    assert seed_strip_columns(None) == {"created_at", "updated_at", "user_id"}
