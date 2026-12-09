"""A declared ``user_id`` is kept or refused, never dropped; an unknown column is
named as one, never as a missing table.

Found on dev: a bundle declared ``{"name": "user_id", "type": "USER"}`` on a
team table (RLS off). The live table had no such column and the install said
nothing; then every write naming ``user_id`` -- single create, bulk create,
bulk upsert, null or a real user -- failed with "Table or relation
'fac_member' does not exist", while ``author_user_id`` worked.
"""

from __future__ import annotations

import pytest
from fastapi import status
from sqlalchemy import text

from app.modules.datastore.infrastructure.session import get_datastore_engine
from app.modules.datastore.tests.e2e.harness import DatastoreApi
from app.modules.test_support.e2e import fixtures as e2e_fixtures

pytestmark = pytest.mark.e2e

module_identity = e2e_fixtures.module_identity
fixed_test_user = e2e_fixtures.module_test_user
fixed_test_org = e2e_fixtures.module_test_org

_COLUMNS = [
    {"name": "display_name", "type": "TEXT"},
    {"name": "author_user_id", "type": "USER"},
]
_USER_ID = {"name": "user_id", "type": "USER"}


def _schema(pod_api: DatastoreApi) -> str:
    return f"pod_{pod_api.pod_id.replace('-', '_')}"


async def _physical_columns(pod_api: DatastoreApi, table: str) -> set[str]:
    async with get_datastore_engine().connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = :schema AND table_name = :table"
            ),
            {"schema": _schema(pod_api), "table": table},
        )
    return {row[0] for row in rows}


async def _write(pod_api: DatastoreApi, table: str, how: str, row: dict):
    base = f"/pods/{pod_api.pod_id}/datastore/tables/{table}/records"
    if how == "create":
        return await pod_api.request("POST", base, json={"data": row})
    return await pod_api.request(
        "POST",
        f"{base}/bulk/create",
        json={"records": [row], "upsert": how == "upsert"},
    )


WRITES = ["create", "bulk_create", "upsert"]


async def test_a_declared_user_id_is_a_real_column_without_rls(
    pod_api: DatastoreApi, fixed_test_user
):
    created = await pod_api.create_table(
        {"name": "fac_member", "enable_rls": False, "columns": [*_COLUMNS, _USER_ID]}
    )
    stored = next(c for c in created["columns"] if c["name"] == "user_id")
    assert stored["type"] == "USER"
    assert not stored.get("system")
    assert "user_id" in await _physical_columns(pod_api, "fac_member")

    member = fixed_test_user["id"]
    for how, value in [("create", None), ("bulk_create", member), ("upsert", member)]:
        response = await _write(
            pod_api, "fac_member", how, {"display_name": how, "user_id": value}
        )
        expected = status.HTTP_201_CREATED if how == "create" else status.HTTP_200_OK
        assert response.status_code == expected, (how, response.text)

    rows = (await pod_api.list_records("fac_member", limit=10))["items"]
    by_name = {row["display_name"]: row["user_id"] for row in rows}
    assert by_name == {"create": None, "bulk_create": member, "upsert": member}


async def test_a_declared_user_id_is_refused_with_rls_naming_the_table(
    pod_api: DatastoreApi,
):
    refused = await pod_api.create_table(
        {"name": "fac_member", "enable_rls": True, "columns": [*_COLUMNS, _USER_ID]},
        expected_status=status.HTTP_400_BAD_REQUEST,
    )
    assert refused["message"] == (
        "Column 'user_id' on table 'fac_member' is reserved for the row owner on "
        "tables with row-level security; rename it, e.g. 'member_user_id'."
    )
    await pod_api.get_table("fac_member", expected_status=status.HTTP_404_NOT_FOUND)


async def test_turning_rls_on_refuses_a_declared_user_id_before_any_change(
    pod_api: DatastoreApi,
):
    await pod_api.create_table(
        {"name": "fac_member", "enable_rls": False, "columns": [*_COLUMNS, _USER_ID]}
    )
    refused = await pod_api.update_table(
        "fac_member",
        {"enable_rls": True},
        expected_status=status.HTTP_400_BAD_REQUEST,
    )
    assert "reserved for the row owner" in refused["message"]
    assert (await pod_api.get_table("fac_member"))["enable_rls"] is False


@pytest.mark.parametrize("how", WRITES)
async def test_a_write_naming_no_column_says_so(pod_api: DatastoreApi, how: str):
    await pod_api.create_table(
        {"name": "fac_member", "enable_rls": False, "columns": _COLUMNS}
    )
    response = await _write(
        pod_api, "fac_member", how, {"display_name": "Ada", "user_id": None}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text
    body = response.json()
    assert body["code"] == "DATASTORE_VALIDATION_ERROR"
    assert "No column 'user_id' on table 'fac_member'" in body["message"]
    assert "author_user_id, display_name" in body["message"]
    assert "does not exist" not in body["message"]


@pytest.mark.parametrize("how", WRITES)
async def test_a_column_missing_from_the_database_is_not_a_missing_table(
    pod_api: DatastoreApi, how: str
):
    """The metadata has the column and the table does not: Postgres's own
    ``column "user_id" of relation "fac_member" does not exist`` comes back."""
    await pod_api.create_table(
        {"name": "fac_member", "enable_rls": False, "columns": [*_COLUMNS, _USER_ID]}
    )
    async with get_datastore_engine().begin() as conn:
        await conn.execute(
            text(f'ALTER TABLE "{_schema(pod_api)}"."fac_member" DROP COLUMN user_id')
        )

    response = await _write(
        pod_api, "fac_member", how, {"display_name": "Ada", "user_id": None}
    )

    assert response.status_code == status.HTTP_400_BAD_REQUEST, response.text
    message = response.json()["message"]
    assert "Table 'fac_member' has no column 'user_id'" in message
    assert "Table or relation" not in message
