"""E2E: an agent working for an admin, on a table of each member's own rows.

The admin may read everybody's. The agent was only let read the table, so it
reads the admin's own rows until it is granted the table's administration.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from fastapi import status

from app.modules.datastore.tests.e2e.harness import DatastoreApi
from app.modules.pod.tests.e2e.workload_permissions.harness import (
    AGENT,
    create_workload,
    mint_workload_client,
    replace_workload_grants,
)

pytestmark = pytest.mark.e2e


async def test_an_agent_needs_its_own_grant_to_read_everybodys_rows(
    test_app,
    authenticated_client,
    fixed_test_user,
    pod_api: DatastoreApi,
    async_client,
    member_users,
):
    editor = DatastoreApi(async_client, pod_api.pod_id, member_users["editor"])
    table = f"notes_{uuid4().hex[:8]}"
    await pod_api.create_table(
        {
            "name": table,
            "enable_rls": True,
            "columns": [{"name": "title", "type": "TEXT"}],
        }
    )
    await pod_api.create_record(table, {"title": "admin's"})
    await editor.create_record(table, {"title": "editor's"})
    # The person, by contrast, just asks.
    assert (await pod_api.list_records(table, mode="ADMIN"))["total"] == 2

    name = f"reader_{uuid4().hex[:8]}"
    agent = await create_workload(authenticated_client, pod_api.pod_id, AGENT, name)

    async def grant(*permissions: str) -> None:
        await replace_workload_grants(
            authenticated_client,
            pod_api.pod_id,
            AGENT,
            name,
            [
                {
                    "resource_type": "datastore_table",
                    "resource_name": table,
                    "permission_ids": list(permissions),
                }
            ],
        )

    read = ("datastore.table.read", "datastore.record.read")
    await grant(*read)
    client = await mint_workload_client(
        test_app,
        user_id=fixed_test_user["id"],
        workload_type=AGENT,
        workload_id=agent["id"],
        pod_id=pod_api.pod_id,
        workload_name=name,
    )

    async def ask(mode: str):
        listed = await client.get(
            f"/pods/{pod_api.pod_id}/datastore/tables/{table}/records",
            params={"mode": mode},
        )
        queried = await client.post(
            f"/pods/{pod_api.pod_id}/datastore/query",
            params={"mode": mode},
            json={"query": f"SELECT title FROM {table}"},
        )
        return listed, queried

    try:
        for response in await ask("VISIBLE"):
            assert response.status_code == status.HTTP_200_OK, response.text
            assert [r["title"] for r in response.json()["items"]] == ["admin's"]
        for response in await ask("ADMIN"):
            assert response.status_code == status.HTTP_403_FORBIDDEN, response.text

        await grant(*read, "datastore.table.delete")
        for mode in ("VISIBLE", "ADMIN"):
            for response in await ask(mode):
                assert response.status_code == status.HTTP_200_OK, response.text
                assert len(response.json()["items"]) == 2
    finally:
        await client.aclose()
