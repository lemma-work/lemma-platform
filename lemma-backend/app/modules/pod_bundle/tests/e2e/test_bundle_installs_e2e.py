"""Use-case e2e: a bundle's install record, its upgrade, and its uninstall.

Real ASGI app and worker. A server import records what it brought; importing
the next version of the same bundle rewrites the agent it made, widens a
table's ENUM options, deletes the agent it dropped and detaches the table it
dropped; uninstalling removes the rest. A grant on a table nobody has yet
waits for it; one on a function nobody has refuses the apply.
"""

from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import status

from app.modules.test_support.e2e.waiters import wait_for_status
from lemma_pod_bundle import pack_bundle

pytestmark = [pytest.mark.e2e, pytest.mark.worker]


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _bundle(
    tmp_path: Path,
    *,
    stages: list[str],
    agents: dict[str, str],
    notes: bool,
    grants: list[dict] | None = None,
) -> bytes:
    root = tmp_path / f"bundle-{uuid4().hex[:8]}"
    _write(root / "pod.json", {"name": "Shop", "format_version": 2})
    _write(
        root / "tables" / "orders" / "orders.json",
        {
            "name": "orders",
            "primary_key_column": "id",
            "columns": [
                {"name": "id", "type": "UUID", "required": True},
                {"name": "stage", "type": "ENUM", "options": stages},
            ],
        },
    )
    if notes:
        _write(
            root / "tables" / "notes" / "notes.json",
            {
                "name": "notes",
                "primary_key_column": "id",
                "columns": [{"name": "id", "type": "UUID", "required": True}],
            },
        )
    for name, instruction in agents.items():
        manifest: dict[str, object] = {"name": name, "instruction": instruction}
        if grants is not None:
            manifest["permissions"] = {"grants": grants}
        _write(root / "agents" / name / f"{name}.json", manifest)
    return pack_bundle(root)


async def _plan(client, pod_id: str, zip_bytes: bytes) -> tuple[str, dict]:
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
    return import_id, await _wait(
        client, pod_id, import_id, until={"AWAITING_CONFIRMATION", "FAILED"}
    )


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
    done = await _wait(client, pod_id, import_id, until={"COMPLETED", "FAILED"})
    assert done["status"] == "COMPLETED", done
    return done


def _steps(plan: dict) -> dict[tuple[str, str], str]:
    return {(s["kind"], s["name"]): s["action"] for s in plan["steps"]}


async def _parts(client, pod_id: str) -> dict[tuple[str, str], str]:
    res = await client.get(f"/pods/{pod_id}/bundle/installed/shop")
    assert res.status_code == status.HTTP_200_OK, res.text
    return {(p["kind"], p["name"]): p["origin"] for p in res.json()["parts"]}


async def test_install_upgrade_and_uninstall(
    authenticated_client, test_pod, worker, tmp_path
):
    client = authenticated_client
    pod_id = test_pod["id"]

    v1 = _bundle(
        tmp_path,
        stages=["new"],
        agents={"helper": "Version one.", "cleaner": "Tidy."},
        notes=True,
    )
    import_id, planned = await _plan(client, pod_id, v1)
    assert planned["plan"]["bundle_key"] == "shop"
    assert planned["plan"]["upgrade"] is False
    await _apply(client, pod_id, import_id)

    listed = await client.get(f"/pods/{pod_id}/bundle/installed")
    assert [i["bundle_key"] for i in listed.json()["items"]] == ["shop"]
    assert await _parts(client, pod_id) == {
        ("TABLE", "orders"): "created",
        ("TABLE", "notes"): "created",
        ("AGENT", "helper"): "created",
        ("AGENT", "cleaner"): "created",
    }

    # The next version: helper rewritten, a stage added, cleaner and notes gone.
    v2 = _bundle(
        tmp_path, stages=["new", "won"], agents={"helper": "Version two."}, notes=False
    )
    import_id, planned = await _plan(client, pod_id, v2)
    plan = planned["plan"]
    assert plan["upgrade"] is True
    steps = _steps(plan)
    assert steps[("AGENT", "helper")] == "UPDATE"
    assert steps[("TABLE", "orders")] == "UPDATE"
    assert steps[("AGENT", "cleaner")] == "DELETE"
    assert steps[("TABLE", "notes")] == "DELETE"
    await _apply(client, pod_id, import_id)  # not confirm_destructive

    helper = await client.get(f"/pods/{pod_id}/agents/helper")
    assert helper.json()["instruction"] == "Version two."
    gone = await client.get(f"/pods/{pod_id}/agents/cleaner")
    assert gone.status_code == status.HTTP_404_NOT_FOUND
    notes = await client.get(f"/pods/{pod_id}/datastore/tables/notes")
    assert notes.status_code == status.HTTP_200_OK  # detached, not dropped
    orders = (await client.get(f"/pods/{pod_id}/datastore/tables/orders")).json()
    [stage] = [c for c in orders["columns"] if c["name"] == "stage"]
    assert stage["options"] == ["new", "won"]
    assert await _parts(client, pod_id) == {
        ("TABLE", "orders"): "created",
        ("AGENT", "helper"): "created",
    }

    dry = await client.post(
        f"/pods/{pod_id}/bundle/installed/shop/uninstall", json={"dry_run": True}
    )
    assert dry.status_code == status.HTTP_200_OK, dry.text
    assert {(s["kind"], s["name"]): s["action"] for s in dry.json()["steps"]} == {
        ("AGENT", "helper"): "DELETE",
        ("TABLE", "orders"): "DETACH",
    }
    assert (await client.get(f"/pods/{pod_id}/agents/helper")).status_code == 200

    done = await client.post(
        f"/pods/{pod_id}/bundle/installed/shop/uninstall", json={"drop_data": True}
    )
    assert done.status_code == status.HTTP_200_OK, done.text
    assert done.json()["completed"] is True
    assert (await client.get(f"/pods/{pod_id}/agents/helper")).status_code == 404
    orders = await client.get(f"/pods/{pod_id}/datastore/tables/orders")
    assert orders.status_code == status.HTTP_404_NOT_FOUND
    missing = await client.get(f"/pods/{pod_id}/bundle/installed/shop")
    assert missing.status_code == status.HTTP_404_NOT_FOUND
    assert missing.json()["code"] == "BUNDLE_INSTALL_NOT_FOUND"


async def test_recording_parts_merges_and_refuses_what_the_pod_lacks(
    authenticated_client, test_pod
):
    client = authenticated_client
    pod_id = test_pod["id"]
    made = await client.post(
        f"/pods/{pod_id}/datastore/tables",
        json={
            "name": "ledger",
            "primary_key_column": "id",
            "columns": [{"name": "id", "type": "UUID", "required": True, "auto": True}],
        },
    )
    assert made.status_code == status.HTTP_201_CREATED, made.text
    url = f"/pods/{pod_id}/bundle/installed/books/parts"

    first = await client.put(
        url,
        json={
            "version": "1",
            "parts": [{"kind": "TABLE", "name": "ledger", "origin": "created"}],
        },
    )
    assert first.status_code == status.HTTP_200_OK, first.text
    [part] = first.json()["parts"]
    assert part["origin"] == "created" and part["content_hash"].startswith("sha256:")
    assert part["resource_id"] is not None

    # adopted never downgrades a recorded part.
    again = await client.put(
        url, json={"parts": [{"kind": "TABLE", "name": "ledger", "origin": "adopted"}]}
    )
    assert again.json()["parts"][0]["origin"] == "created"
    assert again.json()["version"] == "1"

    unknown = await client.put(
        url, json={"parts": [{"kind": "AGENT", "name": "nobody", "origin": "created"}]}
    )
    assert unknown.status_code == status.HTTP_400_BAD_REQUEST, unknown.text
    assert unknown.json()["code"] == "BUNDLE_INSTALL_PART_UNKNOWN"

    # Somebody changes the table: its record now reads as edited.
    assert part["edited"] is False and part["present"] is True
    column = await client.post(
        f"/pods/{pod_id}/datastore/tables/ledger/columns",
        json={"column": {"name": "memo", "type": "TEXT"}},
    )
    assert column.status_code < 300, column.text
    read = (await client.get(f"/pods/{pod_id}/bundle/installed/books")).json()
    assert read["parts"][0]["edited"] is True

    # A part an upgrade removed or detached is forgotten, the install kept.
    forgotten = await client.put(
        url, json={"forget": [{"kind": "TABLE", "name": "ledger"}]}
    )
    assert forgotten.status_code == status.HTTP_200_OK, forgotten.text
    assert forgotten.json()["parts"] == []
    nowhere = await client.put(
        f"/pods/{pod_id}/bundle/installed/never/parts",
        json={"forget": [{"kind": "TABLE", "name": "ledger"}]},
    )
    assert nowhere.status_code == status.HTTP_404_NOT_FOUND, nowhere.text


async def test_a_grant_on_a_table_nobody_has_refuses_until_it_exists(
    authenticated_client, test_pod, worker, tmp_path
):
    """No grant is held for a table that might take the name later: the apply
    is refused with the pod untouched, and goes through once the table is
    there -- made by hand, or by the bundle that brings it."""
    client = authenticated_client
    pod_id = test_pod["id"]
    grant = {
        "resource_type": "datastore_table",
        "resource_name": "later",
        "permission_ids": ["datastore.table.read"],
    }
    bundle = _bundle(
        tmp_path,
        stages=["new"],
        agents={"reader": "Read."},
        notes=False,
        grants=[grant],
    )
    import_id, planned = await _plan(client, pod_id, bundle)
    assert any("'later'" in w for w in planned["plan"]["warnings"])
    res = await client.post(f"/pods/{pod_id}/bundle/imports/{import_id}/apply", json={})
    assert res.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, res.text
    assert res.json()["code"] == "POD_BUNDLE_GRANT_TARGET_MISSING"
    assert "datastore_table 'later'" in res.json()["details"]["missing"][0]
    assert (await client.get(f"/pods/{pod_id}/agents/reader")).status_code == 404

    made = await client.post(
        f"/pods/{pod_id}/datastore/tables",
        json={
            "name": "later",
            "primary_key_column": "id",
            "columns": [{"name": "id", "type": "UUID", "required": True, "auto": True}],
        },
    )
    assert made.status_code == status.HTTP_201_CREATED, made.text
    import_id, _planned = await _plan(client, pod_id, bundle)
    await _apply(client, pod_id, import_id)
    grants = (await client.get(f"/pods/{pod_id}/agents/reader/permissions")).json()
    assert ("datastore_table", "later") in {
        (g["resource_type"], g["resource_name"]) for g in grants["grants"]
    }


async def test_a_grant_on_a_function_nobody_has_refuses_the_apply(
    authenticated_client, test_pod, worker, tmp_path
):
    client = authenticated_client
    pod_id = test_pod["id"]
    grant = {
        "resource_type": "function",
        "resource_name": "nowhere",
        "permission_ids": ["function.execute"],
    }
    bundle = _bundle(
        tmp_path,
        stages=["new"],
        agents={"caller": "Call."},
        notes=False,
        grants=[grant],
    )
    import_id, _planned = await _plan(client, pod_id, bundle)
    res = await client.post(f"/pods/{pod_id}/bundle/imports/{import_id}/apply", json={})
    assert res.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT, res.text
    assert res.json()["code"] == "POD_BUNDLE_GRANT_TARGET_MISSING"
    assert (await client.get(f"/pods/{pod_id}/agents/caller")).status_code == 404


async def _make_ledger(client, pod_id: str) -> None:
    made = await client.post(
        f"/pods/{pod_id}/datastore/tables",
        json={
            "name": "ledger",
            "primary_key_column": "id",
            "columns": [{"name": "id", "type": "UUID", "required": True, "auto": True}],
        },
    )
    assert made.status_code == status.HTTP_201_CREATED, made.text


async def test_the_pods_own_part_stays_adopted_and_a_remade_one_is_not_the_bundles(
    authenticated_client, test_pod
):
    """``created`` never turns a recorded ``adopted`` part into the bundle's;
    a table deleted and made again under the same name -- same columns and
    all -- reads as another part, and an uninstall keeps it."""
    client = authenticated_client
    pod_id = test_pod["id"]
    await _make_ledger(client, pod_id)
    url = f"/pods/{pod_id}/bundle/installed/books/parts"

    adopted = await client.put(
        url, json={"parts": [{"kind": "TABLE", "name": "ledger", "origin": "adopted"}]}
    )
    assert adopted.status_code == status.HTTP_200_OK, adopted.text
    flipped = await client.put(
        url, json={"parts": [{"kind": "TABLE", "name": "ledger", "origin": "created"}]}
    )
    assert flipped.json()["parts"][0]["origin"] == "adopted"

    # Recorded as the bundle's under another key, then remade by hand.
    other = f"/pods/{pod_id}/bundle/installed/journal/parts"
    first = await client.put(
        other,
        json={"parts": [{"kind": "TABLE", "name": "ledger", "origin": "created"}]},
    )
    assert first.json()["parts"][0]["origin"] == "created"
    await client.put(url, json={"forget": [{"kind": "TABLE", "name": "ledger"}]})
    dropped = await client.delete(f"/pods/{pod_id}/datastore/tables/ledger")
    assert dropped.status_code < 300, dropped.text
    await _make_ledger(client, pod_id)

    read = (await client.get(f"/pods/{pod_id}/bundle/installed/journal")).json()
    assert read["parts"][0]["edited"] is True
    plan = await client.post(
        f"/pods/{pod_id}/bundle/installed/journal/uninstall",
        json={"dry_run": True, "drop_data": True},
    )
    [step] = plan.json()["steps"]
    assert step["action"] == "KEEP" and "made again" in step["reason"]


async def test_an_upgrade_keeps_a_users_column_on_the_bundles_table_an_edit(
    authenticated_client, test_pod, worker, tmp_path
):
    """The bundle's new ENUM option still lands on a table somebody added a
    column to, but the record keeps the fingerprint the bundle installed: the
    table stays edited, and a later uninstall --drop-data keeps it."""
    client = authenticated_client
    pod_id = test_pod["id"]
    v1 = _bundle(tmp_path, stages=["new"], agents={}, notes=False)
    import_id, _planned = await _plan(client, pod_id, v1)
    await _apply(client, pod_id, import_id)
    column = await client.post(
        f"/pods/{pod_id}/datastore/tables/orders/columns",
        json={"column": {"name": "memo", "type": "TEXT"}},
    )
    assert column.status_code < 300, column.text

    v2 = _bundle(tmp_path, stages=["new", "won"], agents={}, notes=False)
    import_id, planned = await _plan(client, pod_id, v2)
    assert _steps(planned["plan"])[("TABLE", "orders")] == "UPDATE"
    await _apply(client, pod_id, import_id)

    read = (await client.get(f"/pods/{pod_id}/bundle/installed/shop")).json()
    [orders] = [p for p in read["parts"] if p["name"] == "orders"]
    assert orders["origin"] == "created" and orders["edited"] is True
    done = await client.post(
        f"/pods/{pod_id}/bundle/installed/shop/uninstall", json={"drop_data": True}
    )
    assert done.status_code == status.HTTP_200_OK, done.text
    kept = await client.get(f"/pods/{pod_id}/datastore/tables/orders")
    assert kept.status_code == status.HTTP_200_OK


def _serial_bundle(tmp_path: Path) -> bytes:
    """A bundle written the way an author would: SERIAL with no ``auto``."""
    root = tmp_path / f"serial-{uuid4().hex[:8]}"
    _write(root / "pod.json", {"name": "Shop", "format_version": 2})
    _write(
        root / "tables" / "tickets" / "tickets.json",
        {
            "name": "tickets",
            "primary_key_column": "number",
            "columns": [
                {"name": "number", "type": "SERIAL", "required": True},
                {"name": "line", "type": "SERIAL"},
                {"name": "title", "type": "TEXT"},
            ],
        },
    )
    return pack_bundle(root)


async def test_a_bundle_with_serial_columns_installs_and_reimports_unchanged(
    authenticated_client, test_pod, worker, tmp_path
):
    """SERIAL is stored as auto; re-importing the same bundle plans no change.

    The bundle never says ``auto``, and the stored table does: the plan diff
    compares what a column is (type, required, unique), so the table reads as
    the bundle's own rather than as defined differently.
    """
    client = authenticated_client
    pod_id = test_pod["id"]
    bundle = _serial_bundle(tmp_path)

    import_id, planned = await _plan(client, pod_id, bundle)
    assert planned["status"] == "AWAITING_CONFIRMATION", planned
    assert _steps(planned["plan"])[("TABLE", "tickets")] == "CREATE"
    await _apply(client, pod_id, import_id)

    table = (await client.get(f"/pods/{pod_id}/datastore/tables/tickets")).json()
    stored = {c["name"]: c for c in table["columns"]}
    assert (stored["number"]["auto"], stored["number"]["required"]) == (True, True)
    assert (stored["line"]["auto"], stored["line"]["required"]) == (True, False)
    for title in ("first", "second"):
        made = await client.post(
            f"/pods/{pod_id}/datastore/tables/tickets/records",
            json={"data": {"title": title}},
        )
        assert made.status_code == status.HTTP_201_CREATED, made.text
    rows = await client.get(f"/pods/{pod_id}/datastore/tables/tickets/records")
    assert sorted((r["number"], r["line"]) for r in rows.json()["items"]) == [
        (1, 1),
        (2, 2),
    ]

    import_id, planned = await _plan(client, pod_id, _serial_bundle(tmp_path))
    [step] = [s for s in planned["plan"]["steps"] if s["name"] == "tickets"]
    assert step["action"] == "SKIP", step
    assert not (step.get("detail") or {}).get("columns_kept"), step
    assert not [w for w in planned["plan"]["warnings"] if "tickets" in w]
    await _apply(client, pod_id, import_id)
    [part] = [
        p
        for p in (await client.get(f"/pods/{pod_id}/bundle/installed/shop")).json()[
            "parts"
        ]
        if p["name"] == "tickets"
    ]
    assert part["edited"] is False
