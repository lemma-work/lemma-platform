"""E2E: someone's own SQL and column text reach PostgreSQL as they wrote them.

SQLAlchemy's ``text()`` looks for its placeholders inside string literals too.
It reads ``:word`` as one unless a word character comes first, so ``'x:main'``
worked and ``'x :main'`` was a 500: a statement short of a value nobody was
asked for. ``'%(word)s'`` failed the same way, and ``'\\:'`` lost its backslash,
which changed what a query meant without failing.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import status

from app.modules.datastore.tests.e2e.harness import DatastoreApi

pytestmark = pytest.mark.e2e

_AFTER_A_WORD = "build:main"
_AFTER_A_BRACKET = "Build (arm64):main"
_AFTER_A_SPACE = "Build :main"
_AFTER_PUNCTUATION = "Build!:main"
_AFTER_A_BACKSLASH = "Build\\:main"
_PERCENT_PLACEHOLDER = "Build %(arch)s"
_TITLES = [
    _AFTER_A_WORD,
    _AFTER_A_BRACKET,
    _AFTER_A_SPACE,
    _AFTER_PUNCTUATION,
    _AFTER_A_BACKSLASH,
    _PERCENT_PLACEHOLDER,
]


async def _builds(pod_api: DatastoreApi) -> str:
    """A table with one row per title; ``number`` is its place in ``_TITLES``."""
    table_name = f"builds_{uuid4().hex[:8]}"
    await pod_api.create_table(
        {
            "name": table_name,
            "enable_rls": False,
            "columns": [
                {"name": "number", "type": "INTEGER", "required": True},
                {"name": "title", "type": "TEXT", "required": True},
                {"name": "details", "type": "JSON"},
            ],
        }
    )
    for number, title in enumerate(_TITLES):
        await pod_api.create_record(
            table_name,
            {"number": number, "title": title, "details": {"attempt": number}},
        )
    return table_name


async def test_a_text_value_matches_whatever_looks_like_a_placeholder(
    pod_api: DatastoreApi,
):
    table = await _builds(pod_api)

    found = {
        title: (
            await pod_api.query(f"SELECT number FROM {table} WHERE title = '{title}'")
        )["items"]
        for title in _TITLES
    }

    assert found == {
        title: [{"number": number}] for number, title in enumerate(_TITLES)
    }


async def test_postgres_own_syntax_works_beside_a_colon_in_a_value(
    pod_api: DatastoreApi,
):
    """Casts, JSON literals and operators, slices, and a backslash of its own."""
    table = await _builds(pod_api)

    result = await pod_api.query(
        "SELECT number::text AS cast_number, "
        "(details ->> 'attempt')::int AS attempt, "
        "'{\"a\":1}'::jsonb -> 'a' AS json_literal, "
        "(ARRAY[1, 2, 3])[:2] AS slice, "
        "'10:30'::time::text AS clock, "
        "'C:\\new\\:tab' AS backslashes, "
        "E'tab\\t:end' AS escaped "
        f"FROM {table} "
        f"WHERE title = '{_AFTER_A_BRACKET}' "
        "AND details @> '{\"attempt\":1}'::jsonb AND details ? 'attempt'"
    )

    assert result["items"] == [
        {
            "cast_number": "1",
            "attempt": 1,
            "json_literal": 1,
            "slice": [1, 2],
            "clock": "10:30:00",
            "backslashes": "C:\\new\\:tab",
            "escaped": "tab\t:end",
        }
    ]


async def test_a_name_outside_a_value_is_still_the_callers_mistake(
    pod_api: DatastoreApi,
):
    """``:main`` as a bare parameter is bad SQL, so a 400 and not a 500."""
    table = await _builds(pod_api)

    await pod_api.query(
        f"SELECT number FROM {table} WHERE title = :main",
        expected_status=status.HTTP_400_BAD_REQUEST,
    )


#: Column text that reaches DDL, where nothing can be a bind parameter at all.
_COLUMNS: list[dict[str, object]] = [
    {"name": "branch", "type": "TEXT", "default": _AFTER_A_BRACKET},
    {
        "name": "state",
        "type": "ENUM",
        "options": [_AFTER_A_SPACE, _AFTER_A_BACKSLASH, _PERCENT_PLACEHOLDER],
        "default": _AFTER_A_BACKSLASH,
    },
    {
        "name": "label",
        "type": "TEXT",
        "computed": True,
        "expression": "title || ' :main %(arch)s'",
    },
]


async def _assert_columns_hold_their_text(pod_api: DatastoreApi, table: str) -> None:
    await pod_api.create_record(table, {"title": "first"})
    await pod_api.create_record(table, {"title": "second", "state": _AFTER_A_SPACE})

    rows = await pod_api.query(
        f"SELECT branch, state, label FROM {table} ORDER BY title"
    )

    assert rows["items"] == [
        {
            "branch": _AFTER_A_BRACKET,
            "state": _AFTER_A_BACKSLASH,
            "label": "first :main %(arch)s",
        },
        {
            "branch": _AFTER_A_BRACKET,
            "state": _AFTER_A_SPACE,
            "label": "second :main %(arch)s",
        },
    ]


async def test_a_new_table_keeps_its_columns_text(pod_api: DatastoreApi):
    table = f"labels_{uuid4().hex[:8]}"

    await pod_api.create_table(
        {
            "name": table,
            "enable_rls": False,
            "columns": [{"name": "title", "type": "TEXT"}, *_COLUMNS],
        }
    )

    await _assert_columns_hold_their_text(pod_api, table)


async def test_an_added_column_keeps_its_text(pod_api: DatastoreApi):
    table = f"labels_{uuid4().hex[:8]}"
    await pod_api.create_table(
        {
            "name": table,
            "enable_rls": False,
            "columns": [{"name": "title", "type": "TEXT"}],
        }
    )

    for column in _COLUMNS:
        await pod_api.add_column(table, column)

    await _assert_columns_hold_their_text(pod_api, table)


async def test_a_widened_column_takes_the_new_options_as_written(
    pod_api: DatastoreApi,
):
    table = f"labels_{uuid4().hex[:8]}"
    await pod_api.create_table(
        {
            "name": table,
            "enable_rls": False,
            "columns": [{"name": "state", "type": "ENUM", "options": ["open"]}],
        }
    )

    response = await pod_api.request(
        "PATCH",
        f"/pods/{pod_api.pod_id}/datastore/tables/{table}/columns/state",
        json={"options": ["open", *_TITLES]},
    )
    assert response.status_code == status.HTTP_200_OK, response.text

    for title in _TITLES:
        await pod_api.create_record(table, {"state": title})
