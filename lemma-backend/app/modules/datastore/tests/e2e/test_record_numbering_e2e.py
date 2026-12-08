"""Numbers a table hands out, against real Postgres through the API.

Two promises. A SERIAL column accepts a value written by hand, and the next
row without one does not collide with it. A numbered column (``sequence``)
gives every new row the next human number for its scope, keeps one written by
hand and moves past it, and never changes a row's number once it has one.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi import status

from app.modules.datastore.tests.e2e.harness import DatastoreApi
from app.modules.test_support.e2e import fixtures as e2e_fixtures

pytestmark = pytest.mark.e2e

module_identity = e2e_fixtures.module_identity
fixed_test_user = e2e_fixtures.module_test_user
fixed_test_org = e2e_fixtures.module_test_org


async def _rows(pod_api: DatastoreApi, table: str) -> list[dict]:
    return (await pod_api.list_records(table, limit=100))["items"]


async def test_explicit_serial_ids_do_not_collide_with_later_ones(
    pod_api: DatastoreApi,
):
    await pod_api.create_table(
        {
            "name": "legacy_orders",
            "enable_rls": False,
            "primary_key_column": "id",
            "columns": [
                {"name": "id", "type": "SERIAL", "auto": True},
                {"name": "ref", "type": "INTEGER", "auto": True},
                {"name": "label", "type": "TEXT"},
            ],
        }
    )
    imported = [{"id": 100 + n, "ref": 500 + n, "label": f"old {n}"} for n in range(3)]
    await pod_api.bulk_create("legacy_orders", imported)
    by_hand = await pod_api.create_record(
        "legacy_orders", {"id": 200, "label": "one by hand"}
    )
    # Its ``ref`` was left to the sequence, which had been moved past 502.
    assert by_hand["ref"] == 503

    fresh = await pod_api.create_record("legacy_orders", {"label": "new"})

    assert (fresh["id"], fresh["ref"]) == (201, 504)
    ids = sorted(row["id"] for row in await _rows(pod_api, "legacy_orders"))
    assert ids == [100, 101, 102, 200, 201]


async def test_a_numbered_column_counts_per_scope_and_steps_past_hand_values(
    pod_api: DatastoreApi,
):
    await pod_api.create_table(
        {
            "name": "invoices",
            "enable_rls": False,
            "columns": [
                {"name": "customer", "type": "TEXT", "required": True},
                {
                    "name": "number",
                    "type": "TEXT",
                    "required": True,
                    "sequence": {"prefix": "INV-", "pad": 5},
                },
                {
                    "name": "line",
                    "type": "INTEGER",
                    "sequence": {"scope_column": "customer"},
                },
            ],
        }
    )
    table = await pod_api.get_table("invoices")
    number_column = next(c for c in table["columns"] if c["name"] == "number")
    assert number_column["sequence"] == {
        "prefix": "INV-",
        "pad": 5,
        "scope_column": None,
    }

    first = await pod_api.create_record("invoices", {"customer": "acme"})
    assert (first["number"], first["line"]) == ("INV-00001", 1)

    await pod_api.bulk_create(
        "invoices",
        [{"customer": "acme"}, {"customer": "globex"}, {"customer": "acme"}],
    )
    by_hand = await pod_api.create_record(
        "invoices", {"customer": "globex", "number": "INV-00040", "line": 7}
    )
    assert by_hand["number"] == "INV-00040"
    after = await pod_api.create_record("invoices", {"customer": "globex"})
    assert (after["number"], after["line"]) == ("INV-00041", 8)

    rows = await _rows(pod_api, "invoices")
    numbers = sorted(row["number"] for row in rows)
    assert numbers == [
        "INV-00001",
        "INV-00002",
        "INV-00003",
        "INV-00004",
        "INV-00040",
        "INV-00041",
    ]
    acme_lines = sorted(row["line"] for row in rows if row["customer"] == "acme")
    assert acme_lines == [1, 2, 3]

    await pod_api.update_record(
        "invoices",
        first["id"],
        {"number": "INV-99999"},
        expected_status=status.HTTP_400_BAD_REQUEST,
    )
    await pod_api.create_record(
        "invoices",
        {"customer": "acme", "number": "not-a-number"},
        expected_status=status.HTTP_400_BAD_REQUEST,
    )


async def test_concurrent_creates_never_share_a_number(pod_api: DatastoreApi):
    await pod_api.create_table(
        {
            "name": "tickets",
            "enable_rls": False,
            "columns": [
                {"name": "title", "type": "TEXT"},
                {"name": "number", "type": "INTEGER", "sequence": {}},
            ],
        }
    )

    created = await asyncio.gather(
        *(pod_api.create_record("tickets", {"title": f"t{n}"}) for n in range(8))
    )

    assert sorted(row["number"] for row in created) == list(range(1, 9))


async def test_an_upsert_keeps_the_number_a_row_already_has(pod_api: DatastoreApi):
    await pod_api.create_table(
        {
            "name": "cases",
            "enable_rls": False,
            "primary_key_column": "slug",
            "columns": [
                {"name": "slug", "type": "TEXT"},
                {"name": "title", "type": "TEXT"},
                {"name": "number", "type": "TEXT", "sequence": {"prefix": "C"}},
            ],
        }
    )
    await pod_api.create_record("cases", {"slug": "a", "title": "first"})

    await pod_api.bulk_create(
        "cases", [{"slug": "a", "title": "renamed"}, {"slug": "b"}], upsert=True
    )

    rows = {row["slug"]: row for row in await _rows(pod_api, "cases")}
    assert rows["a"]["number"] == "C1"
    assert rows["a"]["title"] == "renamed"
    assert rows["b"]["number"].startswith("C")
    assert rows["b"]["number"] != "C1"


async def test_a_scope_column_must_exist(pod_api: DatastoreApi):
    await pod_api.create_table(
        {
            "name": "broken",
            "enable_rls": False,
            "columns": [
                {
                    "name": "number",
                    "type": "INTEGER",
                    "sequence": {"scope_column": "nowhere"},
                },
            ],
        },
        expected_status=status.HTTP_400_BAD_REQUEST,
    )


async def _invoices(pod_api: DatastoreApi) -> None:
    await pod_api.create_table(
        {
            "name": "scoped_invoices",
            "enable_rls": False,
            "columns": [
                {"name": "customer", "type": "TEXT"},
                {"name": "number", "type": "TEXT", "sequence": {"prefix": "INV-"}},
                {
                    "name": "line",
                    "type": "INTEGER",
                    "sequence": {"scope_column": "customer"},
                },
            ],
        }
    )


async def test_a_number_written_by_hand_that_is_taken_is_refused(
    pod_api: DatastoreApi,
):
    await _invoices(pod_api)
    first = await pod_api.create_record("scoped_invoices", {"customer": "acme"})
    assert (first["number"], first["line"]) == ("INV-1", 1)

    refused = await pod_api.request(
        "POST",
        f"/pods/{pod_api.pod_id}/datastore/tables/scoped_invoices/records",
        json={"data": {"customer": "globex", "number": "INV-1"}},
    )
    assert refused.status_code == status.HTTP_400_BAD_REQUEST, refused.text
    assert "sequence_duplicate" in refused.text
    # Per scope: line 1 is acme's, so globex may have its own line 1 ...
    globex = await pod_api.create_record(
        "scoped_invoices", {"customer": "globex", "line": 1}
    )
    assert globex["line"] == 1
    # ... but acme may not have a second.
    await pod_api.create_record(
        "scoped_invoices",
        {"customer": "acme", "line": 1},
        expected_status=status.HTTP_400_BAD_REQUEST,
    )

    # Two rows of one import asking for the same number: nothing is written.
    response = await pod_api.request(
        "POST",
        f"/pods/{pod_api.pod_id}/datastore/tables/scoped_invoices/records/bulk/create",
        json={
            "records": [
                {"customer": "initech", "number": "INV-50"},
                {"customer": "initech", "number": "INV-50"},
            ]
        },
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text
    assert "sequence_duplicate" in response.text
    assert len(await _rows(pod_api, "scoped_invoices")) == 2


async def test_no_scope_and_an_empty_scope_are_counted_apart(pod_api: DatastoreApi):
    await _invoices(pod_api)
    none_1 = await pod_api.create_record("scoped_invoices", {})
    empty_1 = await pod_api.create_record("scoped_invoices", {"customer": ""})
    none_2 = await pod_api.create_record("scoped_invoices", {"customer": None})

    assert (none_1["line"], none_2["line"]) == (1, 2)
    assert empty_1["line"] == 1
    # Rows with no scope are one scope to the unique index too.
    await pod_api.create_record(
        "scoped_invoices",
        {"line": 2},
        expected_status=status.HTTP_400_BAD_REQUEST,
    )


async def test_the_scope_column_cannot_be_removed_from_under_a_count(
    pod_api: DatastoreApi,
):
    await _invoices(pod_api)
    await pod_api.create_record("scoped_invoices", {"customer": "acme"})

    await pod_api.remove_column(
        "scoped_invoices",
        "customer",
        expected_status=status.HTTP_400_BAD_REQUEST,
    )
    columns = [
        c["name"] for c in (await pod_api.get_table("scoped_invoices"))["columns"]
    ]
    assert "customer" in columns

    await pod_api.remove_column("scoped_invoices", "line")
    await pod_api.remove_column("scoped_invoices", "customer")


async def test_an_added_numbered_column_is_unique_too(pod_api: DatastoreApi):
    await pod_api.create_table(
        {
            "name": "late_numbers",
            "enable_rls": False,
            "columns": [{"name": "title", "type": "TEXT"}],
        }
    )
    # Rows from before the column have no number, and are not duplicates.
    await pod_api.bulk_create("late_numbers", [{"title": "a"}, {"title": "b"}])
    await pod_api.add_column(
        "late_numbers", {"name": "ref", "type": "INTEGER", "sequence": {}}
    )

    await pod_api.create_record("late_numbers", {"title": "c", "ref": 4})
    await pod_api.create_record(
        "late_numbers",
        {"title": "d", "ref": 4},
        expected_status=status.HTTP_400_BAD_REQUEST,
    )


async def test_a_failed_import_leaves_a_gap_rather_than_holding_the_counter(
    pod_api: DatastoreApi,
):
    """A bulk write takes its block of numbers in a transaction of its own."""
    await _invoices(pod_api)
    await pod_api.create_record("scoped_invoices", {"customer": "acme"})
    await pod_api.create_record("scoped_invoices", {"customer": "acme", "line": 9})

    response = await pod_api.request(
        "POST",
        f"/pods/{pod_api.pod_id}/datastore/tables/scoped_invoices/records/bulk/create",
        # The second row repeats acme's line 9, so the import fails.
        json={"records": [{"customer": "acme"}, {"customer": "acme", "line": 9}]},
    )
    assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text

    after = await pod_api.create_record("scoped_invoices", {"customer": "acme"})
    assert after["number"] == "INV-5"
    assert after["line"] == 11


async def test_moving_a_serial_forward_waits_for_inserts_in_flight(
    pod_api: DatastoreApi,
):
    """A ``nextval`` racing the move can never be stepped back over.

    An insert that has taken a value from the sequence but not committed holds
    the table; the move waits for it, then sets the sequence only forward.
    """
    from uuid import UUID

    from sqlalchemy import text

    from app.modules.datastore.domain.datastore_entities import ColumnSchema
    from app.modules.datastore.infrastructure.pod_schema_migrations import (
        schema_name_for_pod,
    )
    from app.modules.datastore.infrastructure.record_sequences import (
        advance_serials,
    )
    from app.modules.datastore.infrastructure.session import get_datastore_engine
    from app.modules.datastore.services.table_context import TableContext

    table = await pod_api.create_table(
        {
            "name": "racing_serials",
            "enable_rls": False,
            "primary_key_column": "id",
            "columns": [
                {"name": "id", "type": "SERIAL", "auto": True},
                {"name": "label", "type": "TEXT"},
            ],
        }
    )
    schema = schema_name_for_pod(UUID(pod_api.pod_id))
    ctx = TableContext(
        pod_id=UUID(pod_api.pod_id),
        table_id=UUID(table["id"]),
        table_name="racing_serials",
        schema_name=schema,
        columns=[ColumnSchema.model_validate(c) for c in table["columns"]],
        primary_key_column="id",
        enable_rls=False,
    )
    relation = f'"{schema}"."racing_serials"'
    engine = get_datastore_engine()

    async with engine.connect() as writer:
        transaction = await writer.begin()
        for _ in range(30):
            await writer.execute(
                text(f"INSERT INTO {relation} (label) VALUES ('in flight')")
            )
        # 30 taken and not committed; a row written by hand as 50 must move
        # the sequence to 50 -- but not by reading 0 and racing those 30.
        move = asyncio.create_task(advance_serials(engine, ctx, [{"id": 50}]))
        await asyncio.sleep(0.5)
        assert not move.done(), "moved the sequence under an uncommitted nextval"
        await transaction.commit()
    await asyncio.wait_for(move, timeout=10)

    fresh = await pod_api.create_record("racing_serials", {"label": "next"})
    assert fresh["id"] == 51

    # A value behind the sequence never moves it back.
    await pod_api.create_record("racing_serials", {"id": 45, "label": "by hand"})
    fresh = await pod_api.create_record("racing_serials", {"label": "after"})
    assert fresh["id"] == 52


async def test_first_numbered_writes_racing_set_up_the_counter_table_once(
    pod_api: DatastoreApi,
):
    """Concurrent first writers to a pod's counter table all succeed.

    Each one creates the table if missing and withholds it from the pod's
    query role. Two revokes on one table at once fail "tuple concurrently
    updated" unless serialised, which is how
    ``test_concurrent_creates_never_share_a_number`` used to flake. The
    process-local "already made" cache is cleared between rounds so every
    writer takes the full path each time.
    """
    from uuid import UUID

    from sqlalchemy import text

    from app.modules.datastore.infrastructure import record_sequences
    from app.modules.datastore.infrastructure.pod_schema_migrations import (
        schema_name_for_pod,
    )
    from app.modules.datastore.infrastructure.session import get_datastore_engine

    # A pod's schema is made with its first table.
    await pod_api.create_table(
        {
            "name": "first",
            "enable_rls": False,
            "columns": [{"name": "t", "type": "TEXT"}],
        }
    )
    schema = schema_name_for_pod(UUID(pod_api.pod_id))
    engine = get_datastore_engine()
    # Eight at a time: under the engine's pool of ten, so a writer queues on
    # the lock under test, never on the pool (which times out on a busy run).
    for _ in range(8):
        record_sequences._ready.discard(schema)
        await asyncio.gather(
            *(record_sequences.ensure_sequences_table(engine, schema) for _ in range(8))
        )
    async with engine.connect() as conn:
        exists = await conn.scalar(
            text("SELECT to_regclass(:name) IS NOT NULL"),
            {"name": record_sequences.sequences_table(schema)},
        )
    assert exists
