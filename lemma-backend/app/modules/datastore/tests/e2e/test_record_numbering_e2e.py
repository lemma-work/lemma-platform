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
