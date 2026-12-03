"""Use-case e2e: an install that stopped part-way, and how it is finished.

Real ASGI app and worker. A first install whose grants step fails leaves its
table and agent in the pod; they are recorded as the bundle's, so importing
the fixed bundle again finishes them -- grants set, seed rows loaded -- and an
upgrade and an uninstall treat them as the bundle's. Retrying the failed
import itself resumes it. A part an old import kept as the pod's own is handed
to the bundle by claiming it. A CLI-recorded install upgrades on the server.
And a function or agent's permissions may hold a grant on a table the pod
does not have yet, the way the CLI's import asks for it.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import status

from app.modules.datastore.tests.e2e.harness import auth_headers, invite_to_pod
from app.modules.test_support.e2e.waiters import wait_for_status
from app.modules.test_support.e2e_authz import signup_user
from lemma_pod_bundle import pack_bundle

pytestmark = [pytest.mark.e2e, pytest.mark.worker]

_READ_ORDERS = {
    "resource_type": "datastore_table",
    "resource_name": "orders",
    "permission_ids": ["datastore.table.read"],
}
#: A folder neither the bundle nor the pod has: the plan does not check
#: folders, so the apply fails at the agent's grants step.
_READ_NOWHERE = {
    "resource_type": "folder",
    "resource_name": "/nowhere",
    "permission_ids": ["folder.read"],
}


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _bundle(
    tmp_path: Path, *, instruction: str, grants: list[dict], version: str = "1"
) -> bytes:
    root = tmp_path / f"bundle-{uuid4().hex[:8]}"
    _write(root / "pod.json", {"name": "Shop", "version": version, "format_version": 2})
    table = root / "tables" / "orders"
    _write(
        table / "orders.json",
        {
            "name": "orders",
            "primary_key_column": "id",
            "columns": [
                {"name": "id", "type": "UUID", "required": True, "auto": True},
                {"name": "item", "type": "TEXT"},
            ],
        },
    )
    (table / "data.csv").write_text("item\napples\npears\n", encoding="utf-8")
    _write(
        root / "agents" / "helper" / "helper.json",
        {
            "name": "helper",
            "instruction": instruction,
            "permissions": {"grants": grants},
        },
    )
    return pack_bundle(root)


async def _start(client, pod_id: str, zip_bytes: bytes) -> tuple[str, dict]:
    up = await client.post(
        f"/pods/{pod_id}/bundle/uploads",
        files={"data": ("bundle.zip", zip_bytes, "application/zip")},
    )
    assert up.status_code == status.HTTP_201_CREATED, up.text
    res = await client.post(
        f"/pods/{pod_id}/bundle/imports", json={"kind": "URL", "url": up.json()["url"]}
    )
    assert res.status_code == status.HTTP_202_ACCEPTED, res.text
    import_id = res.json()["import_id"]
    planned = await _wait(
        client, pod_id, import_id, until={"AWAITING_CONFIRMATION", "FAILED"}
    )
    assert planned["status"] == "AWAITING_CONFIRMATION", planned
    return import_id, planned


async def _wait(client, pod_id: str, import_id: str, *, until: set[str]) -> dict:
    async def probe() -> dict:
        res = await client.get(f"/pods/{pod_id}/bundle/imports/{import_id}")
        assert res.status_code == status.HTTP_200_OK, res.text
        return res.json()

    return await wait_for_status(
        label=f"bundle import {import_id} to reach {until}",
        probe=probe,
        expected=set(until),
        failed=set(),
        timeout_seconds=120,
        interval_seconds=0.15,
    )


async def _apply(client, pod_id: str, import_id: str, **body: object) -> dict:
    res = await client.post(
        f"/pods/{pod_id}/bundle/imports/{import_id}/apply", json=body
    )
    assert res.status_code == status.HTTP_202_ACCEPTED, res.text
    return await _wait(client, pod_id, import_id, until={"COMPLETED", "FAILED"})


def _steps(plan: dict) -> dict[tuple[str, str], str]:
    return {(s["kind"], s["name"]): s["action"] for s in plan["steps"]}


async def _parts(client, pod_id: str, key: str = "shop") -> dict:
    res = await client.get(f"/pods/{pod_id}/bundle/installed/{key}")
    assert res.status_code == status.HTTP_200_OK, res.text
    return res.json()


async def _origins(client, pod_id: str, key: str = "shop") -> dict:
    install = await _parts(client, pod_id, key)
    return {(p["kind"], p["name"]): p["origin"] for p in install["parts"]}


async def _grants(client, pod_id: str, kind: str, name: str) -> set[tuple[str, str]]:
    res = await client.get(f"/pods/{pod_id}/{kind}/{name}/permissions")
    assert res.status_code == status.HTTP_200_OK, res.text
    return {(g["resource_type"], g["resource_name"]) for g in res.json()["grants"]}


async def _rows(client, pod_id: str, table: str) -> list[str]:
    res = await client.get(f"/pods/{pod_id}/datastore/tables/{table}/records")
    assert res.status_code == status.HTTP_200_OK, res.text
    return sorted(str(r.get("item")) for r in res.json()["items"])


async def _fail_first_install(client, pod_id: str, tmp_path: Path) -> dict:
    """v1 with a grant on a folder nobody has: the grants step fails."""
    bad = _bundle(tmp_path, instruction="One.", grants=[_READ_ORDERS, _READ_NOWHERE])
    import_id, _planned = await _start(client, pod_id, bad)
    failed = await _apply(client, pod_id, import_id)
    assert failed["status"] == "FAILED", failed
    assert "trying this import again continues from step 'helper'" in (
        failed["error"] or ""
    )
    return failed


async def test_a_new_import_finishes_what_a_failed_install_made(
    authenticated_client, test_pod, worker, tmp_path
):
    client = authenticated_client
    pod_id = test_pod["id"]
    await _fail_first_install(client, pod_id, tmp_path)

    # What landed is recorded as the bundle's, with no version: it is part-way.
    install = await _parts(client, pod_id)
    assert install["version"] is None
    assert await _origins(client, pod_id) == {
        ("TABLE", "orders"): "created",
        ("AGENT", "helper"): "created",
    }

    # The fixed bundle, imported afresh, finishes the parts instead of keeping
    # them as the pod's own.
    fixed = _bundle(tmp_path, instruction="One.", grants=[_READ_ORDERS])
    import_id, planned = await _start(client, pod_id, fixed)
    steps = _steps(planned["plan"])
    assert steps[("TABLE", "orders")] == "CREATE"
    assert steps[("AGENT", "helper")] == "CREATE"
    assert steps[("AGENT_GRANTS", "helper")] == "CREATE"
    assert steps[("TABLE_DATA", "orders")] == "CREATE"
    assert any("finishes it" in w for w in planned["plan"]["warnings"])
    done = await _apply(client, pod_id, import_id)
    assert done["status"] == "COMPLETED", done

    assert ("datastore_table", "orders") in await _grants(
        client, pod_id, "agents", "helper"
    )
    assert await _rows(client, pod_id, "orders") == ["apples", "pears"]
    install = await _parts(client, pod_id)
    assert install["version"] == "1"
    assert set((await _origins(client, pod_id)).values()) == {"created"}

    # The next version rewrites the agent the bundle made.
    v2 = _bundle(tmp_path, instruction="Two.", grants=[_READ_ORDERS], version="2")
    import_id, planned = await _start(client, pod_id, v2)
    assert planned["plan"]["upgrade"] is True
    assert _steps(planned["plan"])[("AGENT", "helper")] == "UPDATE"
    done = await _apply(client, pod_id, import_id)
    assert done["status"] == "COMPLETED", done
    helper = await client.get(f"/pods/{pod_id}/agents/helper")
    assert helper.json()["instruction"] == "Two."

    gone = await client.post(
        f"/pods/{pod_id}/bundle/installed/shop/uninstall", json={"drop_data": True}
    )
    assert gone.status_code == status.HTTP_200_OK, gone.text
    assert gone.json()["completed"] is True
    assert (await client.get(f"/pods/{pod_id}/agents/helper")).status_code == 404
    orders = await client.get(f"/pods/{pod_id}/datastore/tables/orders")
    assert orders.status_code == status.HTTP_404_NOT_FOUND


async def test_trying_a_failed_import_again_resumes_it(
    authenticated_client, test_pod, worker, tmp_path
):
    client = authenticated_client
    pod_id = test_pod["id"]
    failed = await _fail_first_install(client, pod_id, tmp_path)

    folder = await client.post(
        f"/pods/{pod_id}/datastore/files/folders", json={"path": "/nowhere"}
    )
    assert folder.status_code < 300, folder.text
    done = await _apply(client, pod_id, failed["import_id"])
    assert done["status"] == "COMPLETED", done

    assert {("datastore_table", "orders"), ("folder", "/nowhere")} <= await _grants(
        client, pod_id, "agents", "helper"
    )
    assert await _rows(client, pod_id, "orders") == ["apples", "pears"]
    assert set((await _origins(client, pod_id)).values()) == {"created"}


async def _make_agent(client, pod_id: str, name: str, headers=None) -> None:
    made = await client.post(
        f"/pods/{pod_id}/agents",
        json={"name": name, "instruction": "One."},
        headers=headers,
    )
    assert made.status_code == status.HTTP_201_CREATED, made.text


async def _make_table(client, pod_id: str, name: str, **extra: object) -> None:
    made = await client.post(
        f"/pods/{pod_id}/datastore/tables",
        json={
            "name": name,
            "primary_key_column": "id",
            "columns": [
                {"name": "id", "type": "UUID", "required": True, "auto": True},
                {"name": "item", "type": "TEXT"},
            ],
            **extra,
        },
    )
    assert made.status_code == status.HTTP_201_CREATED, made.text


async def _record(client, pod_id: str, key: str, parts: list[tuple[str, str, str]]):
    res = await client.put(
        f"/pods/{pod_id}/bundle/installed/{key}/parts",
        json={
            "parts": [
                {"kind": kind, "name": name, "origin": origin}
                for kind, name, origin in parts
            ]
        },
    )
    assert res.status_code == status.HTTP_200_OK, res.text
    return res.json()


async def test_a_stuck_adopted_part_is_claimed_and_then_upgraded(
    authenticated_client, test_pod, worker, tmp_path
):
    """Before the fix, a retried install recorded its own parts adopted and
    never touched them again. Claiming hands them to the bundle."""
    client = authenticated_client
    pod_id = test_pod["id"]
    await _make_table(client, pod_id, "orders")
    await _make_agent(client, pod_id, "helper")
    await _record(
        client,
        pod_id,
        "shop",
        [("TABLE", "orders", "adopted"), ("AGENT", "helper", "adopted")],
    )
    fixed = _bundle(tmp_path, instruction="Two.", grants=[_READ_ORDERS])
    _import_id, planned = await _start(client, pod_id, fixed)
    assert _steps(planned["plan"])[("AGENT", "helper")] == "SKIP"
    assert any(
        "lemma pods installed claim" in w and "'helper'" in w
        for w in planned["plan"]["warnings"]
    ), planned["plan"]["warnings"]

    # Another install that made the table keeps it from being claimed here.
    await _record(client, pod_id, "journal", [("TABLE", "orders", "created")])
    refused = await client.post(
        f"/pods/{pod_id}/bundle/installed/shop/claim", json={"all_adopted": True}
    )
    assert refused.status_code == status.HTTP_409_CONFLICT, refused.text
    assert refused.json()["code"] == "BUNDLE_INSTALL_PART_HELD"
    assert set((await _origins(client, pod_id)).values()) == {"adopted"}
    await client.put(
        f"/pods/{pod_id}/bundle/installed/journal/parts",
        json={"forget": [{"kind": "TABLE", "name": "orders"}]},
    )

    neither = await client.post(
        f"/pods/{pod_id}/bundle/installed/shop/claim",
        json={"all_adopted": True, "parts": [{"kind": "AGENT", "name": "helper"}]},
    )
    assert neither.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    missing = await client.post(
        f"/pods/{pod_id}/bundle/installed/shop/claim",
        json={"parts": [{"kind": "AGENT", "name": "nobody"}]},
    )
    assert missing.status_code == status.HTTP_400_BAD_REQUEST, missing.text

    claimed = await client.post(
        f"/pods/{pod_id}/bundle/installed/shop/claim", json={"all_adopted": True}
    )
    assert claimed.status_code == status.HTTP_200_OK, claimed.text
    assert {p["origin"] for p in claimed.json()["parts"]} == {"created"}

    import_id, planned = await _start(client, pod_id, fixed)
    steps = _steps(planned["plan"])
    assert steps[("AGENT", "helper")] == "UPDATE"
    assert steps[("AGENT_GRANTS", "helper")] == "CREATE"
    done = await _apply(client, pod_id, import_id)
    assert done["status"] == "COMPLETED", done
    helper = await client.get(f"/pods/{pod_id}/agents/helper")
    assert helper.json()["instruction"] == "Two."
    assert ("datastore_table", "orders") in await _grants(
        client, pod_id, "agents", "helper"
    )


async def test_a_cli_recorded_install_upgrades_on_the_server_and_back(
    authenticated_client, test_pod, worker, tmp_path
):
    """The CLI writes parts through the API and records them with PUT …/parts;
    the server's import of the same bundle reads that record, and the CLI
    reads the server's. Both name the bundle by the same key."""
    client = authenticated_client
    pod_id = test_pod["id"]
    # What `lemma pods import` does for this bundle, by its API calls.
    await _make_table(client, pod_id, "orders")
    await _make_agent(client, pod_id, "helper")
    await _record(
        client,
        pod_id,
        "shop",
        [("TABLE", "orders", "created"), ("AGENT", "helper", "created")],
    )

    v2 = _bundle(tmp_path, instruction="Two.", grants=[_READ_ORDERS], version="2")
    import_id, planned = await _start(client, pod_id, v2)
    assert planned["plan"]["bundle_key"] == "shop"
    assert planned["plan"]["upgrade"] is True
    steps = _steps(planned["plan"])
    assert steps[("AGENT", "helper")] == "UPDATE"
    assert steps[("AGENT_GRANTS", "helper")] == "CREATE"
    done = await _apply(client, pod_id, import_id)
    assert done["status"] == "COMPLETED", done

    # And back: the CLI rewrites the agent and records it as it found it --
    # created, since the install records it so (`part_origin`).
    patched = await client.patch(
        f"/pods/{pod_id}/agents/helper", json={"instruction": "Three."}
    )
    assert patched.status_code == status.HTTP_200_OK, patched.text
    recorded = await _record(client, pod_id, "shop", [("AGENT", "helper", "created")])
    [helper] = [p for p in recorded["parts"] if p["name"] == "helper"]
    assert helper["origin"] == "created" and helper["edited"] is False

    v3 = _bundle(tmp_path, instruction="Four.", grants=[_READ_ORDERS], version="3")
    _import_id, planned = await _start(client, pod_id, v3)
    assert _steps(planned["plan"])[("AGENT", "helper")] == "UPDATE"


async def test_permissions_hold_a_grant_on_a_table_the_pod_lacks(
    authenticated_client, async_client, fixed_test_org, test_pod
):
    client = authenticated_client
    pod_id = test_pod["id"]
    await _make_agent(client, pod_id, "reader")
    url = f"/pods/{pod_id}/agents/reader/permissions"

    def later(name: str, permission: str = "datastore.table.read") -> dict:
        return {
            "resource_type": "datastore_table",
            "resource_name": name,
            "permission_ids": [permission],
        }

    refused = await client.put(url, json={"grants": [later("later")]})
    assert refused.status_code == status.HTTP_400_BAD_REQUEST, refused.text

    held = await client.put(
        url, json={"grants": [later("later")], "hold_missing_tables": True}
    )
    assert held.status_code == status.HTTP_200_OK, held.text
    assert held.json()["waiting"] == [
        {"resource_name": "later", "permission_ids": ["datastore.table.read"]}
    ]
    assert ("datastore_table", "later") not in {
        (g["resource_type"], g["resource_name"]) for g in held.json()["grants"]
    }

    await _make_table(client, pod_id, "later")
    assert ("datastore_table", "later") in await _grants(
        client, pod_id, "agents", "reader"
    )

    # A replace without the table stops waiting for it.
    await client.put(url, json={"grants": [later("gone")], "hold_missing_tables": True})
    cleared = await client.put(url, json={"grants": []})
    assert cleared.status_code == status.HTTP_200_OK, cleared.text
    assert cleared.json()["waiting"] == []
    await _make_table(client, pod_id, "gone")
    assert ("datastore_table", "gone") not in await _grants(
        client, pod_id, "agents", "reader"
    )

    # Only a pod-wide table settles it, never a personal one.
    await client.put(url, json={"grants": [later("mine")], "hold_missing_tables": True})
    await _make_table(client, pod_id, "mine", visibility="PERSONAL")
    assert ("datastore_table", "mine") not in await _grants(
        client, pod_id, "agents", "reader"
    )

    # Held like any grant: only what the writer could use themselves.
    editor = await signup_user(async_client, f"hold-editor-{uuid4().hex[:6]}")
    await invite_to_pod(
        client,
        async_client,
        org_id=fixed_test_org["id"],
        pod_id=pod_id,
        user=editor,
        role="POD_EDITOR",
    )
    headers = auth_headers(editor["token"])
    await _make_agent(async_client, pod_id, "theirs", headers=headers)
    beyond = await async_client.put(
        f"/pods/{pod_id}/agents/theirs/permissions",
        json={
            "grants": [later("someday", "datastore.table.delete")],
            "hold_missing_tables": True,
        },
        headers=headers,
    )
    assert beyond.status_code == status.HTTP_403_FORBIDDEN, beyond.text
    assert beyond.json()["code"] == "CONFERRAL_EXCEEDS_HOLDER"
