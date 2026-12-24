"""E2E: column rules, through the record API, ad-hoc SQL and the table schema.

Editors see and change every deal but never ``margin``, and may not move a
deal's ``stage``. The pod's admin owns the table and reads everything.
"""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from fastapi import status

from app.modules.datastore.tests.e2e.harness import DatastoreApi

pytestmark = pytest.mark.e2e

RULES = {
    "roles": {
        "POD_EDITOR": {
            "see": "ALL",
            "change": "ALL",
            "hidden_columns": ["margin"],
            "read_only_columns": ["stage"],
        },
    },
    "everyone": {"see": "OWN", "change": "OWN", "hidden_columns": ["margin"]},
}


async def _deals(pod_api: DatastoreApi) -> str:
    name = f"deals_{uuid4().hex[:8]}"
    await pod_api.create_table(
        {
            "name": name,
            "enable_rls": False,
            "columns": [
                {"name": "title", "type": "TEXT"},
                {"name": "stage", "type": "TEXT"},
                {"name": "margin", "type": "INTEGER"},
            ],
        }
    )
    response = await pod_api.request(
        "PUT",
        f"/pods/{pod_api.pod_id}/datastore/tables/{name}/access",
        json=RULES,
    )
    assert response.status_code == status.HTTP_200_OK, response.text
    return name


@pytest.fixture
async def editor_api(pod_api: DatastoreApi, async_client, member_users) -> DatastoreApi:
    return DatastoreApi(async_client, pod_api.pod_id, member_users["editor"])


async def test_records_come_back_without_the_hidden_column(
    pod_api: DatastoreApi, editor_api: DatastoreApi
):
    table = await _deals(pod_api)
    row = await pod_api.create_record(
        table, {"title": "big", "stage": "open", "margin": 40}
    )
    assert row["margin"] == 40  # the owner reads everything

    got = await editor_api.get_record(table, row["id"], mode="VISIBLE")
    assert "margin" not in got and got["title"] == "big"
    listed = await editor_api.list_records(table, mode="VISIBLE")
    assert listed["items"] and all("margin" not in r for r in listed["items"])

    # Writing it: as if it did not exist. Moving the stage: refused.
    await editor_api.update_record(
        table,
        row["id"],
        {"margin": 1},
        mode="VISIBLE",
        expected_status=status.HTTP_400_BAD_REQUEST,
    )
    await editor_api.update_record(
        table,
        row["id"],
        {"stage": "won"},
        mode="VISIBLE",
        expected_status=status.HTTP_403_FORBIDDEN,
    )
    updated = await editor_api.update_record(
        table, row["id"], {"title": "bigger"}, mode="VISIBLE"
    )
    assert "margin" not in updated and updated["title"] == "bigger"

    # Nor can it be filtered or sorted on, which would read it a bit at a time.
    probe = await editor_api.request(
        "GET",
        f"/pods/{pod_api.pod_id}/datastore/tables/{table}/records",
        params={
            "mode": "VISIBLE",
            "sort": json.dumps({"field": "margin", "direction": "desc"}),
        },
    )
    assert probe.status_code == status.HTTP_400_BAD_REQUEST, probe.text


async def test_a_query_reads_only_the_visible_columns(
    pod_api: DatastoreApi, editor_api: DatastoreApi
):
    table = await _deals(pod_api)
    await pod_api.create_record(table, {"title": "a", "stage": "open", "margin": 7})

    rows = (await editor_api.query(f"select * from {table}", mode="VISIBLE"))["items"]
    assert rows and "margin" not in rows[0] and rows[0]["title"] == "a"
    for sql in (
        f"select margin from {table}",
        f"select title from {table} where margin > 3",
        f"select to_jsonb(t) from {table} t",
    ):
        await editor_api.query(
            sql, mode="VISIBLE", expected_status=status.HTTP_400_BAD_REQUEST
        )
    # The owner's queries are untouched.
    owner = (await pod_api.query(f"select margin from {table}"))["items"]
    assert owner == [{"margin": 7}]


async def test_the_schema_leaves_the_hidden_column_out(
    pod_api: DatastoreApi, editor_api: DatastoreApi
):
    table = await _deals(pod_api)
    seen = await editor_api.get_table(table)
    assert "margin" not in {column["name"] for column in seen["columns"]}
    assert "margin" not in json.dumps(seen["access"])
    owner = await pod_api.get_table(table)
    assert "margin" in {column["name"] for column in owner["columns"]}


async def test_rules_must_name_columns_the_table_has(pod_api: DatastoreApi):
    table = await _deals(pod_api)
    for rules in (
        {"everyone": {"hidden_columns": ["nope"]}},
        {"everyone": {"read_only_columns": ["user_id"]}},
    ):
        response = await pod_api.request(
            "PUT",
            f"/pods/{pod_api.pod_id}/datastore/tables/{table}/access",
            json=rules,
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text
