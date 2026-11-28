"""End-to-end pod bundle import apply.

Real ASGI app + the real streaq worker run plan then apply. Most tests build the
bundle in-process (``worker`` marker, no sandbox); the final roundtrip creates a
real function via a sandbox (``workspace`` marker) to prove export→import→apply
across process boundaries.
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


def _write(path: Path, payload: dict | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload), encoding="utf-8")


def _make_bundle(
    tmp_path: Path,
    *,
    name: str = "Imported CRM",
    table: tuple[str, list[dict]] | None = None,
    rows_csv: str | None = None,
    agents: list[str] | None = None,
) -> bytes:
    root = tmp_path / f"bundle-{uuid4().hex[:8]}"
    _write(root / "pod.json", {"name": name, "format_version": 2, "variables": {}})
    if table is not None:
        tname, columns = table
        _write(
            root / "tables" / tname / f"{tname}.json",
            {"name": tname, "primary_key_column": "id", "columns": columns},
        )
        if rows_csv is not None:
            _write(root / "tables" / tname / "data.csv", rows_csv)
    for aname in agents or []:
        _write(
            root / "agents" / aname / f"{aname}.json",
            {"name": aname, "instruction": "Hi."},
        )
    return pack_bundle(root)


async def _upload(client, pod_id, zip_bytes) -> str:
    # Local .zip → uploads primitive → signed URL → URL-based import.
    up = await client.post(
        f"/pods/{pod_id}/bundle/uploads",
        files={"data": ("bundle.zip", zip_bytes, "application/zip")},
    )
    assert up.status_code == status.HTTP_201_CREATED, up.text
    url = up.json()["url"]
    res = await client.post(
        f"/pods/{pod_id}/bundle/imports", json={"kind": "URL", "url": url}
    )
    assert res.status_code == status.HTTP_202_ACCEPTED, res.text
    return res.json()["import_id"]


async def _wait(client, pod_id, import_id, *, until, timeout=90) -> dict:
    async def probe() -> dict:
        res = await client.get(f"/pods/{pod_id}/bundle/imports/{import_id}")
        assert res.status_code == status.HTTP_200_OK, res.text
        return res.json()

    # failed=set(): callers in this file await until={..., "FAILED"} as an
    # expected terminus in places -- only stop on a status in `until`.
    return await wait_for_status(
        label=f"pod {pod_id} bundle import {import_id} to reach {until}",
        probe=probe,
        expected=set(until),
        failed=set(),
        timeout_seconds=timeout,
        interval_seconds=0.15,
    )


async def _new_pod(client, org_id) -> str:
    res = await client.post(
        "/pods",
        json={
            "name": f"Apply Target {uuid4()}",
            "slug": f"apply-target-{uuid4()}",
            "type": "ASSISTANT",
            "organization_id": org_id,
        },
        follow_redirects=True,
    )
    assert res.status_code == status.HTTP_201_CREATED, res.text
    return res.json()["id"]


_COLS = [
    {"name": "id", "type": "UUID", "required": True},
    {"name": "title", "type": "TEXT", "required": True},
]


async def test_apply_creates_resources_and_records_recipe(
    authenticated_client, test_pod, worker, tmp_path
):
    pod_id = test_pod["id"]
    zip_bytes = _make_bundle(
        tmp_path,
        table=("leads", _COLS),
        rows_csv="title\nAcme\nGlobex\n",
        agents=["assistant"],
    )
    import_id = await _upload(authenticated_client, pod_id, zip_bytes)
    await _wait(
        authenticated_client, pod_id, import_id, until={"AWAITING_CONFIRMATION"}
    )

    apply = await authenticated_client.post(
        f"/pods/{pod_id}/bundle/imports/{import_id}/apply", json={}
    )
    assert apply.status_code == status.HTTP_202_ACCEPTED, apply.text
    final = await _wait(
        authenticated_client, pod_id, import_id, until={"COMPLETED", "FAILED"}
    )
    assert final["status"] == "COMPLETED", final

    # Table created + seeded.
    tbl = await authenticated_client.get(f"/pods/{pod_id}/datastore/tables/leads")
    assert tbl.status_code == status.HTTP_200_OK, tbl.text
    recs = await authenticated_client.get(
        f"/pods/{pod_id}/datastore/tables/leads/records"
    )
    titles = {r["title"] for r in recs.json()["items"]}
    assert {"Acme", "Globex"} <= titles

    # Agent created.
    agent = await authenticated_client.get(f"/pods/{pod_id}/agents/assistant")
    assert agent.status_code == status.HTTP_200_OK, agent.text

    # Recipe recorded on the pod config.
    pod = await authenticated_client.get(f"/pods/{pod_id}")
    recipes = pod.json()["config"].get("recipes", [])
    assert any(r["kind"] == "URL" for r in recipes), pod.json()["config"]


async def test_apply_idempotent_on_reapply(
    authenticated_client, test_pod, worker, tmp_path
):
    pod_id = test_pod["id"]
    zip_bytes = _make_bundle(tmp_path, table=("clients", _COLS), agents=["helper"])

    actions = []
    for _ in range(2):
        import_id = await _upload(authenticated_client, pod_id, zip_bytes)
        planned = await _wait(
            authenticated_client, pod_id, import_id, until={"AWAITING_CONFIRMATION"}
        )
        actions.append({s["kind"]: s["action"] for s in planned["plan"]["steps"]})
        await authenticated_client.post(
            f"/pods/{pod_id}/bundle/imports/{import_id}/apply", json={}
        )
        final = await _wait(
            authenticated_client, pod_id, import_id, until={"COMPLETED", "FAILED"}
        )
        assert final["status"] == "COMPLETED", final

    # The second import is an upgrade of the bundle the first installed: it
    # rewrites the agent it made (nobody changed it) and keeps the table,
    # which only gains what it lacks -- nothing is created twice.
    assert actions == [
        {"TABLE": "CREATE", "AGENT": "CREATE"},
        {"TABLE": "SKIP", "AGENT": "UPDATE"},
    ]
    tables = await authenticated_client.get(f"/pods/{pod_id}/datastore/tables")
    names = [t["name"] for t in tables.json()["items"]]
    assert names.count("clients") == 1


async def test_folder_exists_before_agent_grants_are_applied(
    authenticated_client, test_pod, worker, tmp_path
):
    """A workload may grant access to a bundled folder; create the folder first."""
    root = tmp_path / f"bundle-{uuid4().hex[:8]}"
    _write(
        root / "pod.json",
        {"name": "Folder Grants", "format_version": 2, "variables": {}},
    )
    _write(
        root / "files" / "knowledge" / ".folder.json",
        {"visibility": "POD"},
    )
    _write(
        root / "agents" / "researcher" / "researcher.json",
        {
            "name": "researcher",
            "instruction": "Use the knowledge folder.",
            "permissions": {
                "grants": [
                    {
                        "resource_type": "folder",
                        "resource_name": "/knowledge",
                        "permission_ids": ["folder.read"],
                    }
                ]
            },
        },
    )

    pod_id = test_pod["id"]
    import_id = await _upload(authenticated_client, pod_id, pack_bundle(root))
    planned = await _wait(
        authenticated_client,
        pod_id,
        import_id,
        until={"AWAITING_CONFIRMATION", "FAILED"},
    )
    assert planned["status"] == "AWAITING_CONFIRMATION", planned
    kinds = [step["kind"] for step in planned["plan"]["steps"]]
    assert kinds.index("FILE") < kinds.index("AGENT_GRANTS")

    apply = await authenticated_client.post(
        f"/pods/{pod_id}/bundle/imports/{import_id}/apply", json={}
    )
    assert apply.status_code == status.HTTP_202_ACCEPTED, apply.text
    completed = await _wait(
        authenticated_client,
        pod_id,
        import_id,
        until={"COMPLETED", "FAILED"},
    )
    assert completed["status"] == "COMPLETED", completed


async def test_an_import_keeps_what_the_pod_already_has(
    authenticated_client, fixed_test_org, worker, tmp_path
):
    """A person added a `score` column and a row to `leads`, and rewrote the
    assistant's instructions. Installing a bundle that carries both adds only
    what is missing -- the `stage` column -- with no confirmation to give, and
    leaves their column, their row and their words exactly as they were."""
    pod_id = await _new_pod(authenticated_client, fixed_test_org["id"])
    create = await authenticated_client.post(
        f"/pods/{pod_id}/datastore/tables",
        json={
            "name": "leads",
            "primary_key_column": "id",
            "enable_rls": True,
            "columns": [
                {"name": "id", "type": "UUID", "required": True, "auto": True},
                {"name": "title", "type": "TEXT", "required": True},
                {"name": "score", "type": "INTEGER"},
            ],
        },
    )
    assert create.status_code == status.HTTP_201_CREATED, create.text
    row = await authenticated_client.post(
        f"/pods/{pod_id}/datastore/tables/leads/records",
        json={"data": {"title": "Theirs", "score": 7}},
    )
    assert row.status_code == status.HTTP_201_CREATED, row.text
    agent = await authenticated_client.post(
        f"/pods/{pod_id}/agents",
        json={"name": "assistant", "instruction": "My own words."},
    )
    assert agent.status_code == status.HTTP_201_CREATED, agent.text

    zip_bytes = _make_bundle(
        tmp_path,
        table=("leads", [*_COLS, {"name": "stage", "type": "TEXT"}]),
        rows_csv="title\nAcme\nGlobex\n",
        agents=["assistant"],
    )
    import_id = await _upload(authenticated_client, pod_id, zip_bytes)
    planned = await _wait(
        authenticated_client, pod_id, import_id, until={"AWAITING_CONFIRMATION"}
    )
    assert planned["plan"]["has_destructive_steps"] is False

    ok = await authenticated_client.post(
        f"/pods/{pod_id}/bundle/imports/{import_id}/apply", json={}
    )
    assert ok.status_code == status.HTTP_202_ACCEPTED, ok.text
    final = await _wait(
        authenticated_client, pod_id, import_id, until={"COMPLETED", "FAILED"}
    )
    assert final["status"] == "COMPLETED", final

    tbl = await authenticated_client.get(f"/pods/{pod_id}/datastore/tables/leads")
    col_names = {c["name"] for c in tbl.json()["columns"]}
    assert {"score", "stage"} <= col_names
    recs = await authenticated_client.get(
        f"/pods/{pod_id}/datastore/tables/leads/records"
    )
    assert [r["title"] for r in recs.json()["items"]] == ["Theirs"]
    kept = await authenticated_client.get(f"/pods/{pod_id}/agents/assistant")
    assert kept.json()["instruction"] == "My own words."


async def test_a_replan_after_a_failed_import_still_grants_its_agent(
    authenticated_client, fixed_test_org, worker, tmp_path
):
    """The import creates its agent, then fails before the agent's grants step.
    The person clears what was in the way and replans: the new plan treats the
    agent as the import's own, not the pod's, so its grants are still written
    rather than kept as none."""
    pod_id = await _new_pod(authenticated_client, fixed_test_org["id"])
    # A file where the bundle has a folder: its file inside cannot be written.
    blocker = await authenticated_client.post(
        f"/pods/{pod_id}/datastore/files",
        data={"directory_path": "/", "search_enabled": "false"},
        files={"data": ("docs", b"in the way", "text/plain")},
    )
    assert blocker.status_code == status.HTTP_201_CREATED, blocker.text
    grant = {
        "resource_type": "datastore_table",
        "resource_name": "leads",
        "permission_ids": ["datastore.record.read"],
    }
    root = tmp_path / "bundle-replan"
    _write(root / "pod.json", {"name": "CRM", "format_version": 2, "variables": {}})
    _write(
        root / "tables" / "leads" / "leads.json",
        {"name": "leads", "primary_key_column": "id", "columns": _COLS},
    )
    _write(
        root / "agents" / "assistant" / "assistant.json",
        {"name": "assistant", "instruction": "Hi.", "permissions": {"grants": [grant]}},
    )
    _write(root / "files" / "docs" / ".folder.json", {"visibility": "POD"})
    _write(root / "files" / "docs" / "guide.md", "Read me.")

    import_id = await _upload(authenticated_client, pod_id, pack_bundle(root))
    await _wait(
        authenticated_client, pod_id, import_id, until={"AWAITING_CONFIRMATION"}
    )
    base = f"/pods/{pod_id}/bundle/imports/{import_id}"
    applied = await authenticated_client.post(f"{base}/apply", json={})
    assert applied.status_code == status.HTTP_202_ACCEPTED, applied.text
    failed = await _wait(
        authenticated_client, pod_id, import_id, until={"COMPLETED", "FAILED"}
    )
    assert failed["status"] == "FAILED", failed
    steps = {(s["kind"], s["name"]): s["status"] for s in failed["plan"]["steps"]}
    assert steps[("AGENT", "assistant")] == "DONE"
    assert steps[("AGENT_GRANTS", "assistant")] == "PENDING"

    cleared = await authenticated_client.delete(
        f"/pods/{pod_id}/datastore/files/by-path", params={"path": "/docs"}
    )
    assert cleared.status_code == status.HTTP_204_NO_CONTENT, cleared.text
    replanned = await authenticated_client.post(f"{base}/replan")
    assert replanned.status_code == status.HTTP_202_ACCEPTED, replanned.text
    planned = await _wait(
        authenticated_client, pod_id, import_id, until={"AWAITING_CONFIRMATION"}
    )
    actions = {(s["kind"], s["name"]): s["action"] for s in planned["plan"]["steps"]}
    assert actions[("AGENT", "assistant")] == "CREATE"
    assert actions[("AGENT_GRANTS", "assistant")] == "CREATE"

    again = await authenticated_client.post(f"{base}/apply", json={})
    assert again.status_code == status.HTTP_202_ACCEPTED, again.text
    final = await _wait(
        authenticated_client, pod_id, import_id, until={"COMPLETED", "FAILED"}
    )
    assert final["status"] == "COMPLETED", final
    held = await authenticated_client.get(
        f"/pods/{pod_id}/agents/assistant/permissions"
    )
    assert held.status_code == status.HTTP_200_OK, held.text
    assert any(
        g["resource_name"] == "leads" and "datastore.record.read" in g["permission_ids"]
        for g in held.json()["grants"]
    ), held.json()


async def test_cancel_persists_terminal_tombstone(
    authenticated_client, test_pod, worker, tmp_path
):
    pod_id = test_pod["id"]
    zip_bytes = _make_bundle(tmp_path, table=("temp", _COLS))
    import_id = await _upload(authenticated_client, pod_id, zip_bytes)
    await _wait(
        authenticated_client, pod_id, import_id, until={"AWAITING_CONFIRMATION"}
    )

    cancel = await authenticated_client.delete(
        f"/pods/{pod_id}/bundle/imports/{import_id}"
    )
    assert cancel.status_code == status.HTTP_202_ACCEPTED, cancel.text
    assert cancel.json()["status"] == "CANCELLING"

    final = await _wait(
        authenticated_client,
        pod_id,
        import_id,
        until={"CANCELLED", "PARTIALLY_CANCELLED", "FAILED"},
    )
    assert final["status"] == "CANCELLED", final
    assert final["cancel_requested_at"] is not None
    assert final["committed_steps"] == []

    # Cancellation is a durable, queryable terminal outcome, not deletion.
    again = await authenticated_client.get(f"/pods/{pod_id}/bundle/imports/{import_id}")
    assert again.status_code == status.HTTP_200_OK, again.text
    assert again.json()["status"] == "CANCELLED"


@pytest.mark.workspace
async def test_export_then_import_apply_roundtrip(
    authenticated_client, test_pod, fixed_test_org, worker, workspace_api, tmp_path
):
    """Full cross-pod flow: build a source pod (function needs a sandbox),
    export it, import the real bundle into a fresh pod, apply, verify."""
    source_id = test_pod["id"]
    func_name = f"upper_{uuid4().hex[:6]}"
    await _create_function(authenticated_client, source_id, func_name)
    await authenticated_client.post(
        f"/pods/{source_id}/agents",
        json={"name": "greeter", "instruction": "Greet."},
        follow_redirects=True,
    )

    # Export the source pod and take its signed download URL. The pod is a
    # function and an agent, with no table, so there is no row data to name.
    start = await authenticated_client.post(
        f"/pods/{source_id}/bundle/exports", json={}
    )
    assert start.status_code == status.HTTP_202_ACCEPTED, start.text
    export_id = start.json()["export_id"]

    async def _probe_export() -> dict:
        st = await authenticated_client.get(
            f"/pods/{source_id}/bundle/exports/{export_id}"
        )
        return st.json()

    export_final = await wait_for_status(
        label=f"pod {source_id} bundle export {export_id}",
        probe=_probe_export,
        expected={"READY", "FAILED"},
        failed=set(),
        timeout_seconds=60,
        interval_seconds=0.15,
    )
    assert export_final["status"] == "READY"
    download_url = export_final["download_url"]

    # The flywheel: import into a fresh pod straight from the export URL (no
    # re-download / re-upload), then apply.
    target_id = await _new_pod(authenticated_client, fixed_test_org["id"])
    res = await authenticated_client.post(
        f"/pods/{target_id}/bundle/imports", json={"kind": "URL", "url": download_url}
    )
    assert res.status_code == status.HTTP_202_ACCEPTED, res.text
    import_id = res.json()["import_id"]
    await _wait(
        authenticated_client, target_id, import_id, until={"AWAITING_CONFIRMATION"}
    )
    await authenticated_client.post(
        f"/pods/{target_id}/bundle/imports/{import_id}/apply", json={}
    )
    final = await _wait(
        authenticated_client, target_id, import_id, until={"COMPLETED", "FAILED"}
    )
    assert final["status"] == "COMPLETED", final

    got = await authenticated_client.get(f"/pods/{target_id}/functions/{func_name}")
    assert got.status_code == status.HTTP_200_OK, got.text
    greeter = await authenticated_client.get(f"/pods/{target_id}/agents/greeter")
    assert greeter.status_code == status.HTTP_200_OK


async def _export_url(client, pod_id: str) -> str:
    start = await client.post(f"/pods/{pod_id}/bundle/exports", json={})
    assert start.status_code == status.HTTP_202_ACCEPTED, start.text
    export_id = start.json()["export_id"]

    async def probe() -> dict:
        return (await client.get(f"/pods/{pod_id}/bundle/exports/{export_id}")).json()

    final = await wait_for_status(
        label=f"pod {pod_id} bundle export {export_id}",
        probe=probe,
        expected={"READY", "FAILED"},
        failed=set(),
        timeout_seconds=60,
        interval_seconds=0.15,
    )
    assert final["status"] == "READY", final
    return final["download_url"]


async def test_a_workflow_run_limit_survives_export_and_import(
    authenticated_client, test_pod, fixed_test_org, worker
):
    """The limit was exported and then dropped on apply, so a copied workflow
    ran unbounded however its source was capped."""
    source_id = test_pod["id"]
    name = f"capped_{uuid4().hex[:6]}"
    created = await authenticated_client.post(
        f"/pods/{source_id}/workflows",
        json={
            "name": name,
            "start": {"type": "MANUAL"},
            "mode": "GLOBAL",
            "max_concurrent_runs": 3,
        },
    )
    assert created.status_code == status.HTTP_201_CREATED, created.text
    graph = await authenticated_client.put(
        f"/pods/{source_id}/workflows/{name}/graph",
        json={
            "start": {"type": "MANUAL"},
            "nodes": [{"id": "end", "type": "END", "label": "Done"}],
            "edges": [],
        },
    )
    assert graph.status_code == status.HTTP_200_OK, graph.text

    download_url = await _export_url(authenticated_client, source_id)
    target_id = await _new_pod(authenticated_client, fixed_test_org["id"])
    res = await authenticated_client.post(
        f"/pods/{target_id}/bundle/imports", json={"kind": "URL", "url": download_url}
    )
    assert res.status_code == status.HTTP_202_ACCEPTED, res.text
    import_id = res.json()["import_id"]
    await _wait(
        authenticated_client, target_id, import_id, until={"AWAITING_CONFIRMATION"}
    )
    await authenticated_client.post(
        f"/pods/{target_id}/bundle/imports/{import_id}/apply", json={}
    )
    final = await _wait(
        authenticated_client, target_id, import_id, until={"COMPLETED", "FAILED"}
    )
    assert final["status"] == "COMPLETED", final

    copied = await authenticated_client.get(f"/pods/{target_id}/workflows/{name}")
    assert copied.status_code == status.HTTP_200_OK, copied.text
    assert copied.json()["max_concurrent_runs"] == 3


async def _import_export(client, download_url: str, target_id: str) -> dict:
    """Import an export's URL into ``target_id`` and apply it; the final state."""
    res = await client.post(
        f"/pods/{target_id}/bundle/imports", json={"kind": "URL", "url": download_url}
    )
    assert res.status_code == status.HTTP_202_ACCEPTED, res.text
    import_id = res.json()["import_id"]
    await _wait(client, target_id, import_id, until={"AWAITING_CONFIRMATION"})
    await client.post(f"/pods/{target_id}/bundle/imports/{import_id}/apply", json={})
    final = await _wait(client, target_id, import_id, until={"COMPLETED", "FAILED"})
    assert final["status"] == "COMPLETED", final
    return final


async def _owning_source(client, pod_id: str) -> dict:
    """A table of steps, and a finish line counted over it."""
    table = f"steps_{uuid4().hex[:6]}"
    created = await client.post(
        f"/pods/{pod_id}/datastore/tables",
        json={
            "name": table,
            "enable_rls": False,
            "columns": [
                {"name": "title", "type": "TEXT", "required": True},
                {"name": "done", "type": "BOOLEAN"},
            ],
        },
    )
    assert created.status_code == status.HTTP_201_CREATED, created.text
    owned = {
        "sentence": "The launch ships by March 3.",
        "kind": "date",
        "target": 22.0,
        "unit": "steps",
        "due": "2027-03-03",
        "measure": f"SELECT count(*) FILTER (WHERE done) FROM {table}",
    }
    put = await client.put(f"/pods/{pod_id}/outcome", json=owned)
    assert put.status_code == status.HTTP_200_OK, put.text
    return owned


async def test_what_a_pod_owns_survives_export_and_import(
    authenticated_client, test_pod, fixed_test_org, worker
):
    """The export carries it in pod.json; the import sets it, measure and all,
    once the table its measure counts has landed."""
    owned = await _owning_source(authenticated_client, test_pod["id"])

    download_url = await _export_url(authenticated_client, test_pod["id"])
    target_id = await _new_pod(authenticated_client, fixed_test_org["id"])
    final = await _import_export(authenticated_client, download_url, target_id)

    assert not any("owns" in note for note in final.get("warnings") or []), final
    pod = await authenticated_client.get(f"/pods/{target_id}")
    copied = pod.json()["config"]["outcome"]
    assert {key: copied[key] for key in owned} == owned


async def test_a_pod_that_owns_something_keeps_it_through_an_import(
    authenticated_client, test_pod, fixed_test_org, worker
):
    await _owning_source(authenticated_client, test_pod["id"])
    download_url = await _export_url(authenticated_client, test_pod["id"])
    target_id = await _new_pod(authenticated_client, fixed_test_org["id"])
    mine = {"sentence": "Every partner hears from us monthly.", "kind": "week"}
    put = await authenticated_client.put(f"/pods/{target_id}/outcome", json=mine)
    assert put.status_code == status.HTTP_200_OK, put.text

    final = await _import_export(authenticated_client, download_url, target_id)

    assert any(
        note.startswith("Kept what this pod already owns")
        for note in final.get("warnings") or []
    ), final
    pod = await authenticated_client.get(f"/pods/{target_id}")
    assert pod.json()["config"]["outcome"]["sentence"] == mine["sentence"]


async def _create_function(client, pod_id, func_name):
    code = f"""#input_type_name: In
#output_type_name: Out
#function_name: {func_name}

from pydantic import BaseModel
from lemma_sdk import FunctionContext

class In(BaseModel):
    text: str

class Out(BaseModel):
    result: str

async def {func_name}(ctx: FunctionContext, data: In) -> Out:
    return Out(result=data.text.upper())"""
    res = await client.post(
        f"/pods/{pod_id}/functions",
        json={"name": func_name, "description": "roundtrip", "code": code},
        follow_redirects=True,
    )
    assert res.status_code == status.HTTP_201_CREATED, res.text
