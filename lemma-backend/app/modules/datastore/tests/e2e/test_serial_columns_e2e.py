"""Every way a definition can ask for numbered rows, against real Postgres.

A SERIAL column sent without ``"auto": true`` could not be created at all
(``SERIAL NULL``), and with ``"required": true`` it was created and then
demanded a value on every insert. These walk each shape a column can number
rows with -- SERIAL bare, required and auto; an auto INTEGER; an INTEGER or
TEXT ``sequence`` -- next to the two plain INTEGER shapes that do not, as a
primary key and as an ordinary column, through everything a table goes
through: create, insert with and without a value, bulk create, adding the
column to a table that has rows, widening another column, removing one, and a
table whose stored metadata predates the rule.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID

import pytest
from fastapi import status
from sqlalchemy import text

from app.core.infrastructure.db.session import async_session_maker
from app.modules.datastore.tests.e2e.harness import DatastoreApi
from app.modules.test_support.e2e import fixtures as e2e_fixtures

pytestmark = pytest.mark.e2e

module_identity = e2e_fixtures.module_identity
fixed_test_user = e2e_fixtures.module_test_user
fixed_test_org = e2e_fixtures.module_test_org

#: A create the API must refuse, for want of a value for ``n``.
REFUSED = object()


@dataclass(frozen=True)
class Shape:
    name: str
    column: dict[str, object]
    #: What the first row created without ``n`` gets (or ``REFUSED``).
    first: object
    #: A value written by hand, and what the next row without one gets.
    by_hand: object
    after_hand: object
    #: Whether rows without a value are numbered at all.
    numbered: bool = True

    def number(self, n: int) -> object:
        """The ``n``-th value this shape hands out."""
        if self.column.get("type") == "TEXT":
            return f"T-{n:03d}"
        return n


def _numbered(name: str, column: dict[str, object]) -> Shape:
    is_text = column.get("type") == "TEXT"
    return Shape(
        name=name,
        column=column,
        first="T-001" if is_text else 1,
        by_hand="T-010" if is_text else 10,
        after_hand="T-011" if is_text else 11,
    )


SHAPES = [
    _numbered("serial", {"type": "SERIAL"}),
    _numbered("serial_required", {"type": "SERIAL", "required": True}),
    _numbered("serial_auto", {"type": "SERIAL", "auto": True}),
    _numbered("integer_auto", {"type": "INTEGER", "auto": True}),
    _numbered("integer_sequence", {"type": "INTEGER", "sequence": {}}),
    _numbered(
        "text_sequence", {"type": "TEXT", "sequence": {"prefix": "T-", "pad": 3}}
    ),
    Shape("integer", {"type": "INTEGER"}, None, 10, None, numbered=False),
    Shape(
        "integer_required",
        {"type": "INTEGER", "required": True},
        REFUSED,
        10,
        REFUSED,
        numbered=False,
    ),
]
NUMBERED = [shape for shape in SHAPES if shape.numbered]
SERIAL_SHAPES = [shape for shape in SHAPES if shape.name.startswith("serial")]


def _ids(shapes: list[Shape]) -> list[str]:
    return [shape.name for shape in shapes]


def _without_value(shape: Shape, *, as_key: bool) -> object:
    """What a create without ``n`` gives, for ``shape`` as key or column."""
    if as_key and shape.first is None:
        return REFUSED  # a plain INTEGER key has nothing to fill it
    return shape.first


async def _create(
    pod_api: DatastoreApi, shape: Shape, *, as_key: bool, extra: list | None = None
) -> str:
    table = f"t_{shape.name}"
    columns = [{"name": "n", **shape.column}, {"name": "label", "type": "TEXT"}]
    payload: dict[str, object] = {
        "name": table,
        "enable_rls": False,
        "columns": [*columns, *(extra or [])],
    }
    if as_key:
        payload["primary_key_column"] = "n"
    created = await pod_api.create_table(payload)
    stored = next(c for c in created["columns"] if c["name"] == "n")
    # SERIAL is auto however it was sent; nothing else gains or loses it.
    is_serial = shape.column["type"] == "SERIAL"
    assert stored["auto"] is (is_serial or bool(shape.column.get("auto")))
    assert stored["required"] is bool(shape.column.get("required"))
    return table


async def _insert(pod_api: DatastoreApi, table: str, data: dict, expect: object):
    """Create a row; return its ``n``, or check it was refused naming ``n``."""
    response = await pod_api.request(
        "POST",
        f"/pods/{pod_api.pod_id}/datastore/tables/{table}/records",
        json={"data": data},
    )
    if expect is REFUSED:
        assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text
        assert "'n'" in response.text, response.text
        return REFUSED
    assert response.status_code == status.HTTP_201_CREATED, response.text
    return response.json()["n"]


async def _values(pod_api: DatastoreApi, table: str) -> list[object]:
    rows = (await pod_api.list_records(table, limit=100))["items"]
    return [row["n"] for row in rows]


def _as_int(value: object) -> int:
    return int(str(value).removeprefix("T-"))


def _assert_distinct(values: list[object]) -> None:
    present = [v for v in values if v is not None]
    assert len(present) == len(set(present)), values


@pytest.mark.parametrize("as_key", [False, True], ids=["column", "key"])
@pytest.mark.parametrize("shape", SHAPES, ids=_ids(SHAPES))
async def test_insert_with_and_without_a_value(
    pod_api: DatastoreApi, shape: Shape, as_key: bool
):
    table = await _create(pod_api, shape, as_key=as_key)
    without = _without_value(shape, as_key=as_key)

    assert await _insert(pod_api, table, {"label": "a"}, without) == without
    by_hand = await _insert(pod_api, table, {"label": "b", "n": shape.by_hand}, None)
    assert by_hand == shape.by_hand
    # The next number steps past the one written by hand: no collision.
    after = REFUSED if without is REFUSED else shape.after_hand
    assert await _insert(pod_api, table, {"label": "c"}, after) == after

    _assert_distinct(await _values(pod_api, table))


@pytest.mark.parametrize("as_key", [False, True], ids=["column", "key"])
@pytest.mark.parametrize("shape", SHAPES, ids=_ids(SHAPES))
async def test_bulk_create_mixes_numbered_and_hand_written_rows(
    pod_api: DatastoreApi, shape: Shape, as_key: bool
):
    table = await _create(pod_api, shape, as_key=as_key)
    hand = shape.number(20) if shape.numbered else 20
    records = [{"label": "a"}, {"label": "b", "n": hand}, {"label": "c"}]

    response = await pod_api.request(
        "POST",
        f"/pods/{pod_api.pod_id}/datastore/tables/{table}/records/bulk/create",
        json={"records": records},
    )

    if _without_value(shape, as_key=as_key) is REFUSED:
        assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text
        assert await _values(pod_api, table) == []
        return
    assert response.status_code == status.HTTP_200_OK, response.text
    values = await _values(pod_api, table)
    assert len(values) == 3
    assert hand in values
    _assert_distinct(values)
    if not shape.numbered:
        assert sorted(values, key=str) == sorted([None, 20, None], key=str)
        return
    assert None not in values
    # A row created after the batch never repeats one of its numbers.
    nxt = await _insert(pod_api, table, {"label": "d"}, None)
    assert _as_int(nxt) > max(_as_int(v) for v in values)


@pytest.mark.parametrize("shape", SHAPES, ids=_ids(SHAPES))
async def test_adding_the_column_to_a_table_that_has_rows(
    pod_api: DatastoreApi, shape: Shape
):
    await pod_api.create_table(
        {
            "name": "grown",
            "enable_rls": False,
            "columns": [{"name": "label", "type": "TEXT"}],
        }
    )
    await pod_api.bulk_create("grown", [{"label": "old 1"}, {"label": "old 2"}])

    response = await pod_api.request(
        "POST",
        f"/pods/{pod_api.pod_id}/datastore/tables/grown/columns",
        json={"column": {"name": "n", **shape.column}},
    )

    if shape.first is REFUSED:
        # NOT NULL with no default: the rows already there would break it.
        assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text
        columns = (await pod_api.get_table("grown"))["columns"]
        assert "n" not in {c["name"] for c in columns}
        return
    assert response.status_code == status.HTTP_200_OK, response.text
    added = next(c for c in response.json()["columns"] if c["name"] == "n")
    assert added["auto"] is (
        shape.column["type"] == "SERIAL" or bool(shape.column.get("auto"))
    )

    old = await _values(pod_api, "grown")
    new = await _insert(pod_api, "grown", {"label": "new"}, None)
    if shape in SERIAL_SHAPES or shape.name == "integer_auto":
        # PostgreSQL numbers the rows already there as it adds a SERIAL.
        assert sorted(old) == [1, 2]
        assert new == 3
    elif shape.numbered:
        # A numbered column leaves old rows empty and counts from the first.
        assert old == [None, None]
        assert new == shape.first
    else:
        assert (old, new) == ([None, None], None)
    _assert_distinct(await _values(pod_api, "grown"))


@pytest.mark.parametrize("as_key", [False, True], ids=["column", "key"])
@pytest.mark.parametrize("shape", NUMBERED, ids=_ids(NUMBERED))
async def test_numbering_survives_widening_and_removing_other_columns(
    pod_api: DatastoreApi, shape: Shape, as_key: bool
):
    stage = {"name": "stage", "type": "ENUM", "options": ["open", "closed"]}
    table = await _create(pod_api, shape, as_key=as_key, extra=[stage])
    assert await _insert(pod_api, table, {"stage": "open"}, None) == shape.number(1)

    widened = await pod_api.request(
        "PATCH",
        f"/pods/{pod_api.pod_id}/datastore/tables/{table}/columns/stage",
        json={"options": ["open", "closed", "waiting"]},
    )
    assert widened.status_code == status.HTTP_200_OK, widened.text
    n_after_widen = next(c for c in widened.json()["columns"] if c["name"] == "n")
    assert n_after_widen["auto"] is (
        shape.column["type"] == "SERIAL" or bool(shape.column.get("auto"))
    )
    assert await _insert(pod_api, table, {"stage": "waiting"}, None) == shape.number(2)

    await pod_api.remove_column(table, "label")
    assert await _insert(pod_api, table, {"stage": "closed"}, None) == shape.number(3)
    values = sorted(await _values(pod_api, table), key=_as_int)
    assert values == [shape.number(i) for i in (1, 2, 3)]


async def _rewrite_stored_column(table_id: str, column: str, stored: dict) -> None:
    """Write column metadata as an older server stored it, past the API."""
    async with async_session_maker() as session:
        columns = await session.scalar(
            text("SELECT columns FROM datastore_tables WHERE id = :id"),
            {"id": table_id},
        )
        rewritten = [
            {**c, **stored} if c["name"] == column else c for c in columns or []
        ]
        await session.execute(
            text(
                "UPDATE datastore_tables SET columns = CAST(:cols AS jsonb) "
                "WHERE id = :id"
            ),
            {"cols": json.dumps(rewritten), "id": table_id},
        )
        await session.commit()


@pytest.mark.parametrize("as_key", [False, True], ids=["column", "key"])
@pytest.mark.parametrize(
    "stored",
    [
        {"auto": False, "required": True},
        {"auto": False, "required": False},
    ],
    ids=["required", "optional"],
)
async def test_a_serial_column_stored_without_auto_numbers_rows(
    pod_api: DatastoreApi, as_key: bool, stored: dict
):
    """Metadata from before the rule reads as auto: no migration is needed."""
    shape = SERIAL_SHAPES[2]  # created the way that always worked
    table = await _create(pod_api, shape, as_key=as_key)
    assert await _insert(pod_api, table, {"label": "a"}, None) == 1
    table_id = (await pod_api.get_table(table))["id"]

    await _rewrite_stored_column(table_id, "n", stored)
    async with async_session_maker() as session:
        raw = await session.scalar(
            text("SELECT columns FROM datastore_tables WHERE id = :id"),
            {"id": UUID(table_id)},
        )
    assert next(c for c in raw if c["name"] == "n")["auto"] is False

    read = next(
        c for c in (await pod_api.get_table(table))["columns"] if c["name"] == "n"
    )
    assert read["auto"] is True
    assert read["required"] is stored["required"]
    assert await _insert(pod_api, table, {"label": "b"}, None) == 2
    assert await _insert(pod_api, table, {"label": "c", "n": 40}, None) == 40
    assert await _insert(pod_api, table, {"label": "d"}, None) == 41
    response = await pod_api.request(
        "POST",
        f"/pods/{pod_api.pod_id}/datastore/tables/{table}/records/bulk/create",
        json={"records": [{"label": "e"}, {"label": "f"}]},
    )
    assert response.status_code == status.HTTP_200_OK, response.text
    assert sorted(await _values(pod_api, table)) == [1, 2, 40, 41, 42, 43]


async def test_a_serial_column_with_a_default_is_refused(pod_api: DatastoreApi):
    payload = {
        "name": "defaulted",
        "enable_rls": False,
        "columns": [
            {"name": "label", "type": "TEXT"},
            {"name": "n", "type": "SERIAL", "default": 5},
        ],
    }
    response = await pod_api.request(
        "POST", f"/pods/{pod_api.pod_id}/datastore/tables", json=payload
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text
    assert "cannot have a default" in response.text

    await pod_api.create_table({**payload, "columns": payload["columns"][:1]})
    added = await pod_api.request(
        "POST",
        f"/pods/{pod_api.pod_id}/datastore/tables/defaulted/columns",
        json={"column": {"name": "n", "type": "SERIAL", "default": 5}},
    )
    assert added.status_code == status.HTTP_400_BAD_REQUEST, added.text
    assert "cannot have a default" in added.text
