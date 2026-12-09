"""A bundled table's ``user_id`` is installed or refused at plan -- never dropped.

Found on dev: a bundle declared ``{"name": "user_id", "type": "USER"}`` on a
table without row-level security. The applier dropped it as the platform's row
owner, the install said nothing, and every write naming it failed afterwards.
On a table without RLS ``user_id`` is the author's own column, so it is made;
on one with RLS it is the row owner's, so the plan refuses the bundle, naming
the table.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import status

from app.modules.pod_bundle.tests.e2e.bundle_e2e_helpers import (
    import_and_apply,
    wait_import,
)
from lemma_pod_bundle import pack_bundle

pytestmark = [pytest.mark.e2e, pytest.mark.worker]


def _bundle(tmp_path: Path, *, enable_rls: bool, seed: str | None = None) -> bytes:
    root = tmp_path / f"bundle-{uuid4().hex[:8]}"
    table_dir = root / "tables" / "fac_member"
    table_dir.mkdir(parents=True)
    (root / "pod.json").write_text(
        json.dumps({"name": "Faculty", "format_version": 2, "variables": {}})
    )
    (table_dir / "fac_member.json").write_text(
        json.dumps(
            {
                "name": "fac_member",
                "primary_key_column": "id",
                "enable_rls": enable_rls,
                "columns": [
                    {"name": "id", "type": "UUID", "required": True},
                    {"name": "display_name", "type": "TEXT"},
                    {"name": "user_id", "type": "USER"},
                    {"name": "author_user_id", "type": "USER"},
                ],
            }
        )
    )
    if seed is not None:
        (table_dir / "data.csv").write_text(seed)
    return pack_bundle(root)


async def test_a_user_id_on_a_table_without_rls_is_installed_and_writable(
    authenticated_client, test_pod, fixed_test_user, worker, tmp_path
):
    client = authenticated_client
    pod_id = test_pod["id"]
    member = fixed_test_user["id"]
    row_id = str(uuid4())
    seed = f"id,display_name,user_id\n{row_id},Seeded,{member}\n"

    await import_and_apply(
        client, pod_id, _bundle(tmp_path, enable_rls=False, seed=seed)
    )

    table = await client.get(f"/pods/{pod_id}/datastore/tables/fac_member")
    assert table.status_code == status.HTTP_200_OK, table.text
    column = next(c for c in table.json()["columns"] if c["name"] == "user_id")
    assert column["type"] == "USER"

    records = f"/pods/{pod_id}/datastore/tables/fac_member/records"
    created = await client.post(
        records, json={"data": {"display_name": "Ada", "user_id": member}}
    )
    assert created.status_code == status.HTTP_201_CREATED, created.text
    bulk = await client.post(
        f"{records}/bulk/create",
        json={"records": [{"display_name": "Bo", "user_id": None}], "upsert": True},
    )
    assert bulk.status_code == status.HTTP_200_OK, bulk.text

    listed = await client.get(records, params={"limit": 10})
    by_name = {r["display_name"]: r["user_id"] for r in listed.json()["items"]}
    # The seeded row keeps its own user_id: it is data, not the row owner.
    assert by_name == {"Seeded": member, "Ada": member, "Bo": None}


async def test_a_user_id_on_a_table_with_rls_is_refused_at_plan(
    authenticated_client, test_pod, worker, tmp_path
):
    client = authenticated_client
    pod_id = test_pod["id"]
    up = await client.post(
        f"/pods/{pod_id}/bundle/uploads",
        files={
            "data": (
                "bundle.zip",
                _bundle(tmp_path, enable_rls=True),
                "application/zip",
            )
        },
    )
    assert up.status_code == status.HTTP_201_CREATED, up.text
    started = await client.post(
        f"/pods/{pod_id}/bundle/imports", json={"kind": "URL", "url": up.json()["url"]}
    )
    assert started.status_code == status.HTTP_202_ACCEPTED, started.text

    planned = await wait_import(
        client,
        pod_id,
        started.json()["import_id"],
        until={"AWAITING_CONFIRMATION", "FAILED"},
    )

    assert planned["status"] == "FAILED", planned
    assert planned["error_code"] == "POD_BUNDLE_INVALID", planned
    assert planned["error"] == (
        "Column 'user_id' on table 'fac_member' is reserved for the row owner on "
        "tables with row-level security; rename it, e.g. 'member_user_id'."
    )
    table = await client.get(f"/pods/{pod_id}/datastore/tables/fac_member")
    assert table.status_code == status.HTTP_404_NOT_FOUND, table.text
