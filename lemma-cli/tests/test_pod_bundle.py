from __future__ import annotations

import json
import tempfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from lemma_sdk.errors import LemmaAPIError
from lemma_cli.cli_core.sdk import _FlatPodProxy
from lemma_cli.cli_app.pod_bundle import (
    _collect_grant_advisories,
    _export_pod_files,
    _build_app_bundle,
    _import_pod_files,
    _resource_dirs,
    diff_table_columns,
    export_pod_bundle,
    fetch_files_index,
    import_pod_bundle,
    load_resource_payload,
)
import lemma_cli.cli_app.pod_bundle as pod_bundle_module


def _list_all_from_tree(files):
    """Serve `list_all` out of a fake that only knows how to answer `tree`.

    Export and import now enumerate directories with the listing endpoint,
    because the tree is a capped preview. Most fakes in this file predate that
    and describe a pod as a tree, which still says exactly what is in each
    directory -- so derive the listing from it rather than restating every
    fixture. Tests that are *about* the walk build their own listing fake.
    """

    def list_all(_pod_id, path="/", *, page_size=500):
        payload = files.tree(_pod_id)
        root = payload.get("tree") if isinstance(payload, dict) else None
        if not isinstance(root, dict):
            return []

        def children_of(node, target):
            if str(node.get("path") or "") == target:
                return [c for c in (node.get("children") or []) if isinstance(c, dict)]
            for child in node.get("children") or []:
                if isinstance(child, dict):
                    found = children_of(child, target)
                    if found is not None:
                        return found
            return None

        return children_of(root, path) or []

    return list_all


class _NoPodConnectors:
    """A pod that declares no connectors, for fakes that predate them."""

    @staticmethod
    def pod_connectors(*_args, **_kwargs):
        return {"items": []}


class _NoPodMachines:
    """A pod with no machines of its own, for fakes that predate them."""

    @staticmethod
    def list(*_args, **_kwargs):
        return {"machines": []}

    @staticmethod
    def policy(*_args, **_kwargs):
        return {
            "default_size": "1x2",
            "templates": [
                {"template": "workspace", "sizes": ["1x2", "2x4", "4x8", "8x16"]},
                {"template": "workspace-docker", "sizes": ["4x8", "8x16"]},
            ],
        }


class FakeClient(SimpleNamespace):
    #: Export reads the pod's connectors; a fake that names none has none.
    connectors = _NoPodConnectors()
    #: Export reads the pod's machines; likewise.
    machines = _NoPodMachines()

    def pod(self, pod_id):
        files = getattr(self, "files", None)
        if (
            files is not None
            and not hasattr(files, "list_all")
            and hasattr(files, "tree")
        ):
            files.list_all = _list_all_from_tree(files)
        return _FlatPodProxy(self, pod_id)


def _plain(payload):
    """Convert typed SDK request models (e.g. CreateAgentRequest) to plain dicts."""
    return payload.to_dict() if hasattr(payload, "to_dict") else payload


def test_load_resource_payload_resolves_file_refs(tmp_path):
    resource_dir = tmp_path / "functions" / "hello-world"
    resource_dir.mkdir(parents=True)
    (resource_dir / "code.py").write_text("print('hello')\n", encoding="utf-8")
    (resource_dir / "config.json").write_text(
        json.dumps({"mode": "fast"}), encoding="utf-8"
    )
    (resource_dir / "hello-world.json").write_text(
        json.dumps(
            {
                "name": "hello-world",
                "code": {"$file": "code.py"},
                "config": {"$json_file": "config.json"},
            }
        ),
        encoding="utf-8",
    )

    payload = load_resource_payload(resource_dir, "hello-world")

    assert payload == {
        "name": "hello-world",
        "code": "print('hello')\n",
        "config": {"mode": "fast"},
    }


def test_load_resource_payload_normalizes_legacy_agent_tool_sets(tmp_path):
    resource_dir = tmp_path / "agents" / "triage"
    resource_dir.mkdir(parents=True)
    (resource_dir / "triage.json").write_text(
        json.dumps({"name": "triage", "tool_sets": ["WORKSPACE_CLI"]}),
        encoding="utf-8",
    )

    payload = load_resource_payload(resource_dir, "triage")

    assert payload == {"name": "triage", "toolsets": ["WORKSPACE_CLI"]}


def _write_agent(root: Path, name: str, payload: dict) -> None:
    resource_dir = root / "agents" / name
    resource_dir.mkdir(parents=True)
    (resource_dir / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_collect_grant_advisories_flags_connector_destructive_and_subagents(tmp_path):
    _write_agent(
        tmp_path,
        "cleaner",
        {
            "name": "cleaner",
            "toolsets": ["SUBAGENTS"],
            "permissions": {
                "grants": [
                    {
                        "resource_type": "connector",
                        "resource_name": "gmail",
                        "permission_ids": ["connector.use"],
                    },
                    {
                        "resource_type": "datastore_table",
                        "resource_name": "orders",
                        "permission_ids": ["datastore.table.delete"],
                    },
                ]
            },
        },
    )

    advisories = _collect_grant_advisories(tmp_path)

    joined = "\n".join(advisories)
    assert "connector grant" in joined
    assert "gmail" in joined
    assert "datastore.table.delete" in joined
    assert "standing authority" in joined
    # SUBAGENTS toolset but no agent grant -> self-spawn advisory.
    assert "SUBAGENTS toolset but no agent grants" in joined


def test_collect_grant_advisories_quiet_for_plain_bundle(tmp_path):
    _write_agent(
        tmp_path,
        "reader",
        {
            "name": "reader",
            "toolsets": ["POD"],
            "permissions": {
                "grants": [
                    {
                        "resource_type": "datastore_table",
                        "resource_name": "tickets",
                        "permission_ids": [
                            "datastore.table.read",
                            "datastore.record.read",
                        ],
                    }
                ]
            },
        },
    )

    assert _collect_grant_advisories(tmp_path) == []


def test_collect_grant_advisories_subagents_with_agent_grant_is_quiet(tmp_path):
    _write_agent(
        tmp_path,
        "dispatcher",
        {
            "name": "dispatcher",
            "toolsets": ["SUBAGENTS"],
            "permissions": {
                "grants": [
                    {
                        "resource_type": "agent",
                        "resource_name": "helper",
                        "permission_ids": ["agent.execute"],
                    }
                ]
            },
        },
    )

    assert _collect_grant_advisories(tmp_path) == []


def test_diff_table_columns_detects_add_remove_and_incompatible():
    existing = {
        "primary_key_column": "id",
        "columns": [
            {"name": "id", "type": "TEXT", "required": True},
            {"name": "title", "type": "TEXT", "required": True},
            {"name": "legacy", "type": "TEXT", "required": False},
        ],
    }
    desired = {
        "primary_key_column": "id",
        "columns": [
            {"name": "id", "type": "TEXT", "required": True},
            {"name": "title", "type": "TEXT", "required": False},
            {"name": "status", "type": "TEXT", "required": True},
        ],
    }

    diff = diff_table_columns(existing, desired)

    assert diff.to_add == [{"name": "status", "type": "TEXT", "required": True}]
    assert diff.to_remove == ["legacy"]
    assert diff.incompatible == ["title"]


def test_diff_table_columns_ignores_server_only_column_metadata():
    existing = {
        "primary_key_column": "id",
        "columns": [
            {
                "name": "issue_id",
                "type": "TEXT",
                "required": True,
                "unique": False,
                "auto": False,
                "computed": False,
                "default": None,
                "description": None,
                "expression": None,
                "foreign_key": None,
                "max_length": None,
                "options": None,
                "type_params": None,
            },
            {
                "name": "body",
                "type": "TEXT",
                "required": True,
                "unique": False,
                "auto": False,
                "computed": False,
                "default": None,
                "description": None,
                "expression": None,
                "foreign_key": None,
                "max_length": None,
                "options": None,
                "type_params": None,
            },
        ],
    }
    desired = {
        "primary_key_column": "id",
        "columns": [
            {"name": "issue_id", "type": "TEXT", "required": True},
            {"name": "body", "type": "TEXT", "required": True},
        ],
    }

    diff = diff_table_columns(existing, desired)

    assert diff.to_add == []
    assert diff.to_remove == []
    assert diff.incompatible == []


def test_diff_table_columns_ignores_system_columns_from_export_and_live_schema():
    existing = {
        "primary_key_column": "id",
        "columns": [
            {"name": "id", "type": "UUID", "required": True},
            {"name": "title", "type": "TEXT", "required": True},
            {"name": "created_at", "type": "DATETIME", "system": True},
            {"name": "updated_at", "type": "DATETIME", "system": True},
            {"name": "user_id", "type": "UUID", "system": True},
        ],
    }
    desired = {
        "primary_key_column": "id",
        "columns": [
            {"name": "id", "type": "UUID", "required": True},
            {"name": "title", "type": "TEXT", "required": True},
            {"name": "created_at", "type": "DATETIME", "system": True},
            {"name": "updated_at", "type": "DATETIME", "system": True},
        ],
    }

    diff = diff_table_columns(existing, desired)

    assert diff.to_add == []
    assert diff.to_remove == []
    assert diff.incompatible == []


def test_export_pod_files_only_writes_pod_visible_folders(tmp_path: Path):
    items = {
        "folder_root": {
            "id": "folder_root",
            "name": "product_datasheets",
            "kind": "FOLDER",
            "visibility": "POD",
            "path": "/product_datasheets",
            "description": "Shared product PDFs",
        },
        "folder_child": {
            "id": "folder_child",
            "name": "indoor",
            "kind": "FOLDER",
            "visibility": "POD",
            "path": "/product_datasheets/indoor",
            "description": "Indoor range",
        },
        "private_folder": {
            "id": "private_folder",
            "name": "private_notes",
            "kind": "FOLDER",
            "visibility": "PRIVATE",
            "path": "/private_notes",
            "description": "Should not export",
        },
        "file_item": {
            "id": "file_item",
            "name": "spec-sheet.pdf",
            "kind": "FILE",
            "visibility": "POD",
            "path": "/product_datasheets/spec-sheet.pdf",
        },
    }
    client = FakeClient(
        files=SimpleNamespace(download=lambda _pod_id, path: b"%PDF-1.4")
    )

    from lemma_cli.cli_app import pod_bundle

    original_fetch = pod_bundle.fetch_files_index
    pod_bundle.fetch_files_index = lambda _client, _pod_id: ({None: []}, items)
    try:
        counts = _export_pod_files(
            client, "pod_123", tmp_path, file_folders=["/product_datasheets"]
        )
    finally:
        pod_bundle.fetch_files_index = original_fetch

    assert counts == {"folders": 2, "files": 1}
    assert (tmp_path / "files" / "product_datasheets" / ".folder.json").exists()
    assert (
        tmp_path / "files" / "product_datasheets" / "indoor" / ".folder.json"
    ).exists()
    assert (
        tmp_path / "files" / "product_datasheets" / "spec-sheet.pdf"
    ).read_bytes() == b"%PDF-1.4"
    # An unnamed folder does not ride along, private or not.
    assert not (tmp_path / "files" / "private_notes").exists()


def test_export_pod_bundle_skips_excluded_apps(tmp_path: Path):
    client = FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "demo-pod"}),
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        schedules=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(list=lambda pod_id, limit=100: {"items": []}),
        apps=SimpleNamespace(
            list=lambda pod_id, limit=1000: (_ for _ in ()).throw(
                AssertionError("apps.list should not be called")
            )
        ),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = export_pod_bundle(
        client,
        pod_id="pod_123",
        output_dir=tmp_path,
        exclude={"apps"},
    )

    assert result["ok"] is True
    assert result["excluded"] == ["apps"]
    assert result["counts"]["apps"] == 0
    assert (tmp_path / "demo-pod" / "pod.json").exists()
    # No pod connectors: format 3, which a reader of 3 reads whole.
    pod = json.loads((tmp_path / "demo-pod" / "pod.json").read_text())
    assert pod["format_version"] == 3
    assert list((tmp_path / "demo-pod" / "apps").iterdir()) == []


def test_download_app_assets_exports_both_source_and_dist(tmp_path: Path):
    """Preserve source and build without claiming cross-pod portability."""
    resource_dir = tmp_path / "apps" / "support_app"
    resource_dir.mkdir(parents=True)

    source_zip = BytesIO()
    with ZipFile(source_zip, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("package.json", '{"name":"app"}\n')
        archive.writestr("src/main.ts", "console.log('app');\n")

    dist_zip = BytesIO()
    with ZipFile(dist_zip, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("index.html", "<html></html>")
        archive.writestr("assets/app.js", "console.log('built');")

    client = FakeClient(
        apps=SimpleNamespace(
            download_source_archive=lambda pod_id, app_name: source_zip.getvalue(),
            download_dist_archive=lambda pod_id, app_name: dist_zip.getvalue(),
        )
    )

    from lemma_cli.cli_app.pod_bundle import _ByteBudget, _download_app_assets

    _download_app_assets(
        client,
        "pod_123",
        "support_app",
        resource_dir,
        app_budget=_ByteBudget(per_item=10_000_000, total=20_000_000, warnings=[]),
    )

    assert (resource_dir / "source" / "package.json").exists()
    assert (resource_dir / "source" / "src" / "main.ts").exists()
    assert (resource_dir / "dist.zip").exists()
    assert not (resource_dir / "dist.json").exists()


def test_download_app_assets_preserves_a_dist_only_app(tmp_path: Path):
    """When source is unavailable, export retains the exact executable bytes."""
    resource_dir = tmp_path / "apps" / "baked_app"
    resource_dir.mkdir(parents=True)

    dist_zip = BytesIO()
    with ZipFile(dist_zip, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("index.html", "<html></html>")
        archive.writestr("assets/app.js", 'const POD="pod_123";')

    client = FakeClient(
        apps=SimpleNamespace(
            download_source_archive=lambda pod_id, app_name: b"",
            download_dist_archive=lambda pod_id, app_name: dist_zip.getvalue(),
        )
    )

    from lemma_cli.cli_app.pod_bundle import _ByteBudget, _download_app_assets

    _download_app_assets(
        client,
        "pod_123",
        "baked_app",
        resource_dir,
        app_budget=_ByteBudget(per_item=10_000_000, total=20_000_000, warnings=[]),
    )

    assert (resource_dir / "dist.zip").read_bytes() == dist_zip.getvalue()
    assert not (resource_dir / "source").exists()
    assert not (resource_dir / "dist.json").exists()


def test_export_pod_bundle_rejects_unknown_exclude_value(tmp_path: Path):
    client = FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "demo-pod"})
    )

    try:
        export_pod_bundle(
            client,
            pod_id="pod_123",
            output_dir=tmp_path,
            exclude={"bogus"},
        )
    except ValueError as exc:
        assert "Unknown export exclude value" in str(exc)
        assert "bogus" in str(exc)
    else:
        raise AssertionError("export_pod_bundle should reject unknown exclude values")


def test_export_pod_bundle_can_export_single_agent(tmp_path: Path):
    client = FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "demo-pod"}),
        agents=SimpleNamespace(
            list=lambda pod_id, limit=1000: {
                "items": [{"name": "triage"}, {"name": "research"}]
            },
            get=lambda pod_id, agent_name: {
                "id": f"agent_{agent_name}",
                "pod_id": pod_id,
                "name": agent_name,
                "instruction": f"Use {agent_name}.",
            },
            get_permissions=lambda pod_id, agent_name: {
                "agent_name": agent_name,
                "grants": [
                    {
                        "resource_type": "connector",
                        "resource_name": "slack",
                        "permission_ids": ["connector.use"],
                    }
                ],
            },
        ),
    )

    result = export_pod_bundle(
        client,
        pod_id="pod_123",
        output_dir=tmp_path,
        include={"agents"},
        names={"triage"},
    )

    assert result["ok"] is True
    assert result["included"] == ["agents"]
    assert result["names"] == ["triage"]
    assert result["counts"]["agents"] == 1
    agent_json = tmp_path / "demo-pod" / "agents" / "triage" / "triage.json"
    assert agent_json.exists()
    agent_payload = json.loads(agent_json.read_text(encoding="utf-8"))
    assert agent_payload["permissions"] == {
        "grants": [
            {
                "resource_type": "connector",
                "resource_name": "slack",
                "permission_ids": ["connector.use"],
            }
        ]
    }
    assert not (tmp_path / "demo-pod" / "agents" / "research").exists()


def test_export_pod_bundle_embeds_function_permissions(tmp_path: Path):
    client = FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "demo-pod"}),
        functions=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": [{"name": "sync"}]},
            get=lambda pod_id, function_name: {
                "id": "function_sync",
                "pod_id": pod_id,
                "name": function_name,
                "description": "Sync.",
                "type": "API",
                "code": "#function_name: run\n",
            },
            get_permissions=lambda pod_id, function_name: {
                "function_name": function_name,
                "grants": [
                    {
                        "resource_type": "datastore_table",
                        "resource_name": "customers_table",
                        "permission_ids": ["datastore.table.read"],
                    }
                ],
            },
        ),
    )

    result = export_pod_bundle(
        client,
        pod_id="pod_123",
        output_dir=tmp_path,
        include={"functions"},
    )

    assert result["ok"] is True
    function_json = tmp_path / "demo-pod" / "functions" / "sync" / "sync.json"
    payload = json.loads(function_json.read_text(encoding="utf-8"))
    assert payload["code"] == {"$file": "code.py"}
    assert payload["permissions"] == {
        "grants": [
            {
                "resource_type": "datastore_table",
                "resource_name": "customers_table",
                "permission_ids": ["datastore.table.read"],
            }
        ]
    }


def test_import_pod_bundle_accepts_resource_collection_dir(tmp_path: Path):
    agents_root = tmp_path / "agents"
    agent_dir = agents_root / "triage"
    agent_dir.mkdir(parents=True)
    (agent_dir / "instruction.md").write_text("Handle triage.", encoding="utf-8")
    (agent_dir / "triage.json").write_text(
        json.dumps(
            {
                "name": "triage",
                "instruction": {"$file": "instruction.md"},
                "permissions": {
                    "grants": [
                        {
                            "resource_type": "connector",
                            "resource_name": "slack",
                            "permission_ids": ["connector.use"],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    created_payloads: list[tuple[str, dict[str, object]]] = []
    permission_payloads: list[tuple[str, str, dict[str, object]]] = []

    client = FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, payload: (
                created_payloads.append((pod_id, _plain(payload)))
                or {"name": _plain(payload)["name"]}
            ),
            replace_permissions=lambda pod_id, agent_name, payload: (
                permission_payloads.append((pod_id, agent_name, _plain(payload)))
                or {"agent_name": agent_name, **_plain(payload)}
            ),
        ),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
        # The grant names `slack`, which this pod already declares.
        connectors=SimpleNamespace(
            pod_connectors=lambda pod_id: {"items": [{"slug": "slack"}]}
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=agents_root)

    assert result["ok"] is True
    assert result["source_dir"] == str(agents_root)
    assert created_payloads == [
        ("pod_123", {"name": "triage", "instruction": "Handle triage."})
    ]
    assert permission_payloads == [
        (
            "pod_123",
            "triage",
            {
                "grants": [
                    {
                        "resource_type": "connector",
                        "resource_name": "slack",
                        "permission_ids": ["connector.use"],
                    }
                ],
            },
        )
    ]


def test_import_pod_bundle_agent_update_strips_name_and_clears_absent_schemas(
    tmp_path: Path,
):
    agents_root = tmp_path / "agents"
    agent_dir = agents_root / "triage"
    agent_dir.mkdir(parents=True)
    (agent_dir / "triage.json").write_text(
        json.dumps(
            {
                "name": "triage",
                "description": "Updated",
                "toolsets": ["WORKSPACE_CLI"],
                "permissions": {
                    "grants": [
                        {
                            "resource_type": "datastore_table",
                            "resource_name": "customers_table",
                            "permission_ids": ["datastore.table.read"],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    updated_payloads: list[tuple[str, str, dict[str, object]]] = []
    permission_payloads: list[tuple[str, str, dict[str, object]]] = []

    client = FakeClient(
        tables=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": [{"name": "customers_table"}]}
        ),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": [{"name": "triage"}]},
            get=lambda pod_id, agent_name: {
                "name": agent_name,
            },
            # _FlatPodProxy routes `.update(name, request)` to `update_graph(pod_id, name, **request.to_dict())`
            update_graph=lambda pod_id, agent_name, **payload: (
                updated_payloads.append((pod_id, agent_name, payload))
                or {"name": agent_name}
            ),
            replace_permissions=lambda pod_id, agent_name, payload: (
                permission_payloads.append((pod_id, agent_name, _plain(payload)))
                or {"agent_name": agent_name, **_plain(payload)}
            ),
        ),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
        # The grant names `slack`, which this pod already declares.
        connectors=SimpleNamespace(
            pod_connectors=lambda pod_id: {"items": [{"slug": "slack"}]}
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=agents_root)

    assert result["ok"] is True
    # The bundle declares no input/output schema, so the update sends explicit
    # nulls to clear any stale schema on the existing agent (declarative sync).
    assert updated_payloads == [
        (
            "pod_123",
            "triage",
            {
                "description": "Updated",
                "toolsets": ["WORKSPACE_CLI"],
                "output_schema": None,
                "input_schema": None,
                "machine": None,
            },
        )
    ]
    assert permission_payloads == [
        (
            "pod_123",
            "triage",
            {
                "grants": [
                    {
                        "resource_type": "datastore_table",
                        "resource_name": "customers_table",
                        "permission_ids": ["datastore.table.read"],
                    }
                ],
            },
        )
    ]


def test_import_pod_bundle_rejects_grants_without_resource_name(tmp_path: Path):
    agents_root = tmp_path / "agents"
    agent_dir = agents_root / "triage"
    agent_dir.mkdir(parents=True)
    (agent_dir / "triage.json").write_text(
        json.dumps(
            {
                "name": "triage",
                "instruction": "Handle triage.",
                "permissions": {
                    "grants": [
                        {
                            "resource_type": "AGENT",
                            "resource_id": "00000000-0000-0000-0000-000000000999",
                            "permission_ids": ["agent.invoke"],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    client = FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, payload: {"name": _plain(payload)["name"]},
            replace_permissions=lambda pod_id, agent_name, payload: (
                _ for _ in ()
            ).throw(
                AssertionError(
                    "replace_permissions should not be called for invalid grants"
                )
            ),
        ),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    with pytest.raises(ValueError, match="resource_name"):
        import_pod_bundle(client, pod_id="pod_123", source_dir=agents_root)


class _ListingFilesApi:
    """A pod's files, served the way the API serves them: one page at a time."""

    def __init__(self, directories: dict[str, list[dict[str, object]]], page: int = 2):
        self.directories = directories
        self.page = page
        self.listed: list[tuple[str, str | None]] = []

    def list_all(self, pod_id: str, path: str = "/", *, page_size: int = 500):
        entries: list[dict[str, object]] = []
        token: str | None = None
        while True:
            page = self.list(pod_id, path, limit=self.page, page_token=token)
            entries.extend(page["items"])
            token = page.get("next_page_token")
            if not token:
                return entries

    def list(self, pod_id: str, path: str = "/", *, limit=100, page_token=None):
        self.listed.append((path, page_token))
        items = self.directories.get(path, [])
        offset = int(page_token or 0)
        window = items[offset : offset + limit]
        nxt = offset + limit
        return {
            "items": window,
            "next_page_token": str(nxt) if nxt < len(items) else None,
        }

    def tree(self, *args, **kwargs):
        raise AssertionError(
            "the tree endpoint is a preview capped at files_per_directory; "
            "an export that must be complete cannot be built from it"
        )

    def get(self, pod_id: str, path: str):
        raise AssertionError(f"no per-path fetch expected for {pod_id}:{path}")


def _folder(path: str, name: str, visibility: str = "POD") -> dict[str, object]:
    return {
        "id": f"folder{path}",
        "name": name,
        "kind": "FOLDER",
        "visibility": visibility,
        "path": path,
    }


def _file(path: str, name: str, visibility: str = "POD") -> dict[str, object]:
    return {
        "id": f"file{path}",
        "name": name,
        "kind": "FILE",
        "visibility": visibility,
        "path": path,
    }


def test_fetch_files_index_sees_every_file_not_the_first_few():
    """The bug this replaced: a directory of many files exported three of them.

    The index came from the directory-*tree* endpoint, which returns at most
    `files_per_directory` entries per directory -- three by default, twenty at
    most. Export treated that preview as the pod's contents, and counted what it
    collected, so nothing looked wrong. Measured on a real pod: 266 files, 104
    exported, no warning.
    """
    many = [
        _file(f"/library/note-{index:02d}.md", f"note-{index:02d}.md")
        for index in range(12)
    ]
    api = _ListingFilesApi(
        {
            "/": [_folder("/library", "library")],
            "/library": many,
        }
    )

    _, all_items = fetch_files_index(FakeClient(files=api), "pod_123")

    exported = sorted(
        item["path"] for item in all_items.values() if item["kind"] == "FILE"
    )
    assert exported == sorted(entry["path"] for entry in many), (
        "the walk stopped short of the directory's contents"
    )
    # Paged to exhaustion rather than taking whatever one page held.
    assert len([call for call in api.listed if call[0] == "/library"]) > 1


def test_fetch_files_index_keeps_walking_when_a_folder_lists_itself():
    """A home folder lists itself; without a guard the walk never returns.

    The backend's exporter documents this exact hazard -- it recursed until the
    interpreter gave up, and the error was swallowed, so every pod with a home
    folder exported an empty `files/` and said nothing.
    """
    api = _ListingFilesApi(
        {
            "/": [_folder("/me", "me", "PERSONAL")],
            # `/me` contains itself, and a real file underneath.
            "/me": [
                _folder("/me", "me", "PERSONAL"),
                _file("/me/notes.md", "notes.md", "PERSONAL"),
            ],
        }
    )

    _, all_items = fetch_files_index(FakeClient(files=api), "pod_123")

    assert "/me/notes.md" in {item["path"] for item in all_items.values()}


def test_fetch_files_index_reports_a_pod_visible_skills_tree():
    """Skills are pod-visible and must survive an export.

    The tree endpoint returned the whole `/skills` subtree with no visibility at
    all, and export keeps only `visibility == "POD"` -- so a pod's skills were
    dropped from every bundle, silently. The listing endpoint reports them
    correctly.
    """
    api = _ListingFilesApi(
        {
            "/": [_folder("/skills", "skills")],
            "/skills": [_folder("/skills/research", "research")],
            "/skills/research": [_file("/skills/research/SKILL.md", "SKILL.md")],
        }
    )

    _, all_items = fetch_files_index(FakeClient(files=api), "pod_123")

    skill = next(
        item
        for item in all_items.values()
        if item["path"] == "/skills/research/SKILL.md"
    )
    assert skill["visibility"] == "POD"


def test_exporting_the_root_folder_is_refused_out_loud():
    """`--folder /` selects nothing, and now says so.

    Naming folders exists to avoid publishing a pod's whole file tree, so `/` is
    refused. The backend already refused it with this warning; the CLI dropped
    it inside its own copy of the normalizer and returned an empty export with
    nothing to read. Both shipped the same bytes, so the entire difference was
    whether the person who typed it found out why nothing came back.

    Asserted on the warning rather than the counts, because the counts were
    already right -- and being right while silent is the bug.
    """
    from lemma_cli.cli_app.pod_bundle import _export_pod_files

    warnings: list[str] = []
    counts = _export_pod_files(
        FakeClient(),
        "pod_123",
        Path(tempfile.mkdtemp()),
        file_folders=["/"],
        warnings=warnings,
    )

    assert counts == {"folders": 0, "files": 0}
    assert any("not exportable" in note for note in warnings), warnings
    assert any("whole file tree" in note for note in warnings), warnings


def test_a_published_schedule_does_not_carry_its_authors_installation():
    """The CLI must strip `installation_id`, and be tested against the copy it ships.

    This is really two claims, and the second is why it is worth a test here when
    `lemma-pod-bundle` already has one. `installation_id` identifies the author's
    GitHub App installation; a pod bundle published with it carries a credential
    handle for somebody else's account. #604 fixed that in the canonical package.

    `lemma-cli` did not see the fix for months. Its dependency on
    `../lemma-pod-bundle` was a *non-editable* path, so `uv sync` copied a
    snapshot into the venv and the pinned version gave uv no reason to
    re-resolve. `uv run pytest` loaded that snapshot; the shipped wheel did not,
    because `setup.py` re-vendors from source on every build. So the tests were
    green against code that does not ship -- and the test directly above this one
    exercises this very function, for a different field list, and passed
    throughout.

    Run this against the stale copy and it fails, which is the only reason to
    have it in this package rather than only in the one that owns the function.
    """
    from lemma_pod_bundle.normalize import _normalize_schedule_payload

    payload = _normalize_schedule_payload(
        {
            "name": "nightly-sync",
            "schedule_type": "EVENT",
            "agent_name": "coach",
            "config": {
                "source": "github",
                "event": "pull_request",
                "installation_id": "158040062",
                "provider_trigger_id": "trg_1",
            },
        }
    )

    config = payload["config"]
    assert "installation_id" not in config, (
        f"a bundle would publish the author's GitHub installation: {config}"
    )
    assert "provider_trigger_id" not in config
    # The parts that say what the schedule *is* survive; only the parts that say
    # whose copy it was are dropped.
    assert config["source"] == "github"
    assert config["event"] == "pull_request"


def test_a_schedule_exports_without_where_it_last_ran():
    """A bundle this code writes has to be one this code can import.

    The strip list drifted from the API: it removed `last_run_at`/`next_run_at`
    and not the seven fields that replaced them, so import refused the bundle by
    name -- "Unrecognized field(s) on schedule" -- and the only way through was
    editing the JSON by hand.
    """
    from lemma_pod_bundle.normalize import _normalize_schedule_payload

    payload = _normalize_schedule_payload(
        {
            "name": "weekly-coach",
            "schedule_type": "TIME",
            "config": {"cron": "0 9 * * 1"},
            "agent_name": "coach",
            "is_active": True,
            "id": "sched_1",
            "pod_id": "pod_1",
            "consecutive_failures": 3,
            "is_internal": False,
            "last_error": "boom",
            "last_fire_status": "FAILED",
            "last_fired_at": "2026-08-29T00:00:00Z",
            "last_run_id": "run_9",
            "paused_by_failures": True,
        }
    )

    # What a schedule is, kept.
    assert payload["name"] == "weekly-coach"
    assert payload["config"] == {"cron": "0 9 * * 1"}
    assert payload["agent_name"] == "coach"
    assert payload["is_active"] is True
    # How one installation's copy has been getting on, dropped.
    for runtime_only in (
        "consecutive_failures",
        "is_internal",
        "last_error",
        "last_fire_status",
        "last_fired_at",
        "last_run_id",
        "paused_by_failures",
    ):
        assert runtime_only not in payload, runtime_only


def test_an_agent_exports_only_fields_the_api_will_take():
    """A bundle this code writes has to be one this code can import.

    `kind` drifted in exactly as the schedule fields above did: export wrote it,
    import refused it by name -- "Unrecognized field(s) on agent: kind" -- so
    every bundle with an agent in it died at the plan step, and the only way
    through was editing the JSON by hand.

    Asserted as the whole-payload invariant rather than against `kind` alone,
    because naming one field is what let the schedule list drift in the first
    place: any future field added to `AgentResponse` and not to the requests
    fails here, at the export, instead of on somebody's import.
    """
    from lemma_cli.cli_app.pod_bundle import _accepted_bundle_fields
    from lemma_pod_bundle.normalize import _normalize_agent_payload

    payload = _normalize_agent_payload(
        {
            "name": "triage",
            "instruction": "Be helpful.",
            "description": "Triages inbound mail",
            "icon_url": None,
            "visibility": "POD",
            "agent_runtime": None,
            "toolsets": ["WEB_SEARCH"],
            "metadata": None,
            # Server-owned, all of it.
            "id": "agent_1",
            "pod_id": "pod_1",
            "user_id": "user_1",
            "kind": "USER",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
            "allowed_actions": ["agent.read"],
        }
    )

    # What an agent is, kept.
    assert payload["name"] == "triage"
    assert payload["instruction"] == "Be helpful."
    assert payload["toolsets"] == ["WEB_SEARCH"]
    # Which agents the pod came with is the receiving pod's to decide, not the
    # bundle's to carry -- same category as pod_id and user_id beside it.
    assert "kind" not in payload
    assert not set(payload) - _accepted_bundle_fields("agents")


def test_an_older_bundle_carrying_kind_still_imports(tmp_path: Path):
    """Fixing the exporter does nothing for the bundles it already wrote.

    Every bundle exported before the fix has `kind` sitting in its agent JSON,
    and the import refuses unrecognized fields outright. So it is stripped on
    the way in too, on the same terms as a function's `revision_hash`.
    """
    agents_root = tmp_path / "agents"
    agent_dir = agents_root / "triage"
    agent_dir.mkdir(parents=True)
    (agent_dir / "triage.json").write_text(
        json.dumps(
            {
                "name": "triage",
                "instruction": "Be helpful.",
                "kind": "USER",
            }
        ),
        encoding="utf-8",
    )

    created_payloads: list[dict[str, object]] = []

    client = FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, payload: (
                created_payloads.append(_plain(payload)) or {"name": "triage"}
            ),
        ),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
        # The grant names `slack`, which this pod already declares.
        connectors=SimpleNamespace(
            pod_connectors=lambda pod_id: {"items": [{"slug": "slack"}]}
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=agents_root)

    assert result["ok"] is True
    assert len(created_payloads) == 1
    assert created_payloads[0]["name"] == "triage"
    assert "kind" not in created_payloads[0]


def test_export_leaves_the_pods_own_assistant_out_of_the_bundle(tmp_path: Path):
    """A bundle is a pod's design; the assistant every pod mints with itself is
    not part of one. The server-side exporter has always skipped it
    (`pod_bundle.domain.exportable`); this path wrote it out like any other
    agent, so importing the bundle minted a duplicate beside the target pod's
    own.
    """
    client = FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "demo-pod"}),
        agents=SimpleNamespace(
            list=lambda pod_id, limit=1000: {
                "items": [
                    {"name": "assistant", "kind": "POD_DEFAULT"},
                    {"name": "triage", "kind": "USER"},
                ]
            },
            get=lambda pod_id, agent_name: {
                "id": f"agent_{agent_name}",
                "pod_id": pod_id,
                "name": agent_name,
                "kind": "USER",
                "instruction": f"Use {agent_name}.",
            },
            get_permissions=lambda pod_id, agent_name: {
                "agent_name": agent_name,
                "grants": [],
            },
        ),
    )

    result = export_pod_bundle(
        client, pod_id="pod_123", output_dir=tmp_path, include={"agents"}
    )

    assert result["ok"] is True
    assert result["counts"]["agents"] == 1
    agents_root = tmp_path / "demo-pod" / "agents"
    assert (agents_root / "triage").exists()
    assert not (agents_root / "assistant").exists()


def test_a_text_column_holding_digits_survives_a_csv_round_trip(tmp_path: Path):
    """`year` is TEXT and holds "2026"; CSV has no types, so the reader guessed
    int and Postgres refused the insert outright. The declared type is in the
    table's own JSON next to the data file."""
    from lemma_cli.cli_app.pod_bundle import _rows_typed_by_schema

    resource_dir = tmp_path / "sources"
    resource_dir.mkdir()
    (resource_dir / "sources.json").write_text(
        json.dumps(
            {
                "name": "sources",
                "columns": [
                    {"name": "slug", "type": "TEXT"},
                    {"name": "year", "type": "TEXT"},
                    {"name": "rank", "type": "INTEGER"},
                    {"name": "score", "type": "FLOAT"},
                ],
            }
        ),
        encoding="utf-8",
    )

    rows = _rows_typed_by_schema(
        [{"slug": "rigveda", "year": 2026, "rank": 3, "score": 1.5}], resource_dir
    )

    assert rows[0]["year"] == "2026", "a TEXT column must arrive as text"
    # Columns that really are numbers are left alone.
    assert rows[0]["rank"] == 3
    assert rows[0]["score"] == 1.5
    assert rows[0]["slug"] == "rigveda"


def test_rows_are_left_alone_when_the_table_declares_nothing_usable(tmp_path: Path):
    """No schema, no opinion: never invent a conversion from a missing type."""
    from lemma_cli.cli_app.pod_bundle import _rows_typed_by_schema

    resource_dir = tmp_path / "sources"
    resource_dir.mkdir()
    rows = [{"year": 2026}]
    assert _rows_typed_by_schema(rows, resource_dir) == rows

    (resource_dir / "sources.json").write_text("not json", encoding="utf-8")
    assert _rows_typed_by_schema(rows, resource_dir) == rows


def test_import_pod_files_only_creates_missing_folders(tmp_path: Path):
    files_root = tmp_path / "files"
    (files_root / "product_datasheets" / "indoor").mkdir(parents=True)
    (files_root / "product_datasheets" / ".folder.json").write_text(
        json.dumps({"description": "Shared product PDFs", "visibility": "POD"}),
        encoding="utf-8",
    )
    (files_root / "product_datasheets" / "indoor" / ".folder.json").write_text(
        json.dumps({"description": "Indoor range", "visibility": "POD"}),
        encoding="utf-8",
    )
    (files_root / "product_datasheets" / "indoor" / "ignored.pdf").write_text(
        "not exported",
        encoding="utf-8",
    )

    created_calls: list[dict[str, object]] = []
    existing_items = [
        {
            "id": "folder_root_existing",
            "name": "product_datasheets",
            "kind": "FOLDER",
            "visibility": "POD",
            "path": "/product_datasheets",
            "description": "Shared product PDFs",
        }
    ]

    def create_folder(
        pod_id: str,
        *,
        path: str,
        description: str | None = None,
        visibility: str | None = None,
    ) -> dict[str, object]:
        created_calls.append(
            {
                "pod_id": pod_id,
                "path": path,
                "description": description,
                "visibility": visibility,
            }
        )
        return {
            "id": f"created_{len(created_calls)}",
            "name": Path(str(path)).name,
            "path": path,
            "kind": "FOLDER",
            "visibility": visibility or "POD",
        }

    client = FakeClient(files=SimpleNamespace(create_folder=create_folder))

    from lemma_cli.cli_app import pod_bundle

    original_list = pod_bundle._list_pod_visible_items
    pod_bundle._list_pod_visible_items = lambda _client, _pod_id: existing_items
    try:
        summary = _import_pod_files(client, "pod_123", tmp_path)
    finally:
        pod_bundle._list_pod_visible_items = original_list

    assert summary == ["created-folder:product_datasheets/indoor"]
    assert created_calls == [
        {
            "pod_id": "pod_123",
            "path": "/product_datasheets/indoor",
            "description": "Indoor range",
            "visibility": "POD",
        }
    ]


def test_import_pod_files_updates_existing_folder_metadata_on_conflict(tmp_path: Path):
    files_root = tmp_path / "files"
    (files_root / "DEMO_SKILLS").mkdir(parents=True)
    (files_root / "DEMO_SKILLS" / ".folder.json").write_text(
        json.dumps({"description": "Shared skills", "visibility": "POD"}),
        encoding="utf-8",
    )

    update_calls: list[dict[str, object]] = []

    def create_folder(
        pod_id: str,
        *,
        path: str,
        description: str | None = None,
        visibility: str | None = None,
    ):
        raise LemmaAPIError(
            status_code=409, message="Exists", code="DATASTORE_CONFLICT"
        )

    def get_file(pod_id: str, path: str) -> dict[str, object]:
        assert pod_id == "pod_123"
        assert path == "/DEMO_SKILLS"
        return {
            "id": "folder_existing",
            "name": "DEMO_SKILLS",
            "kind": "FOLDER",
            "visibility": "PRIVATE",
            "path": "/DEMO_SKILLS",
            "description": "Old private folder",
        }

    def update_file(pod_id: str, path: str, body) -> dict[str, object]:
        payload = body.to_dict()
        update_calls.append(
            {
                "pod_id": pod_id,
                "path": path,
                "description": payload.get("description"),
                "visibility": payload.get("visibility"),
            }
        )
        return {
            "id": "folder_existing",
            "name": "DEMO_SKILLS",
            "kind": "FOLDER",
            "visibility": payload.get("visibility") or "PRIVATE",
            "path": path,
            "description": payload.get("description"),
        }

    client = FakeClient(
        files=SimpleNamespace(
            create_folder=create_folder,
            get=get_file,
            update=update_file,
        )
    )

    from lemma_cli.cli_app import pod_bundle

    original_list = pod_bundle._list_pod_visible_items
    pod_bundle._list_pod_visible_items = lambda _client, _pod_id: []
    try:
        summary = _import_pod_files(client, "pod_123", tmp_path)
    finally:
        pod_bundle._list_pod_visible_items = original_list

    assert summary == ["updated-folder:DEMO_SKILLS"]
    assert update_calls == [
        {
            "pod_id": "pod_123",
            "path": "/DEMO_SKILLS",
            "description": "Shared skills",
            "visibility": "POD",
        }
    ]


def test_import_pod_bundle_function_update_sends_config(tmp_path: Path):
    """A function's config is the bundle's settings for it, sent on update as
    on create. It used to be stripped from updates alone, so a re-import kept
    the old config and still said "updated"."""
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}),
        encoding="utf-8",
    )
    function_dir = tmp_path / "functions" / "sync_demo_products"
    function_dir.mkdir(parents=True)
    (function_dir / "code.py").write_text(
        "#input_type_name: SyncInput\n"
        "#output_type_name: SyncOutput\n"
        "#function_name: sync_demo_products\n\n"
        "from pydantic import BaseModel\n\n"
        "class SyncInput(BaseModel):\n"
        "    pass\n\n"
        "class SyncOutput(BaseModel):\n"
        "    ok: bool = True\n",
        encoding="utf-8",
    )
    (function_dir / "sync_demo_products.json").write_text(
        json.dumps(
            {
                "name": "sync_demo_products",
                "description": "Sync test",
                "type": "JOB",
                "config": {"default_status": "submitted"},
                "code": {"$file": "code.py"},
                "permissions": {
                    "grants": [
                        {
                            "resource_type": "datastore_table",
                            "resource_name": "products_table",
                            "permission_ids": [
                                "datastore.table.read",
                                "datastore.record.write",
                            ],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    update_payloads: list[tuple[str, str, dict[str, object]]] = []
    permission_payloads: list[tuple[str, str, dict[str, object]]] = []

    client = FakeClient(
        pods=SimpleNamespace(
            update=lambda pod_id, request: {"id": pod_id, **_plain(request)}
        ),
        tables=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": [{"name": "products_table"}]}
        ),
        functions=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": [{"name": "sync_demo_products"}]},
            get=lambda pod_id, name: {"name": name, "description": "Sync test"},
            # _FlatPodProxy routes `.update(name, request)` to `update_graph(pod_id, name, **request.to_dict())`
            update_graph=lambda pod_id, function_name, **payload: (
                update_payloads.append((pod_id, function_name, payload))
                or {"name": function_name}
            ),
            replace_permissions=lambda pod_id, function_name, payload: (
                permission_payloads.append((pod_id, function_name, _plain(payload)))
                or {"function_name": function_name, **_plain(payload)}
            ),
        ),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=tmp_path)

    assert result["ok"] is True
    assert len(update_payloads) == 1
    # The description already matches the live function, so it is not sent.
    assert update_payloads[0][2] == {
        "type": "JOB",
        "config": {"default_status": "submitted"},
        "code": (
            "#input_type_name: SyncInput\n"
            "#output_type_name: SyncOutput\n"
            "#function_name: sync_demo_products\n\n"
            "from pydantic import BaseModel\n\n"
            "class SyncInput(BaseModel):\n"
            "    pass\n\n"
            "class SyncOutput(BaseModel):\n"
            "    ok: bool = True\n"
        ),
    }
    assert permission_payloads == [
        (
            "pod_123",
            "sync_demo_products",
            {
                "grants": [
                    {
                        "resource_type": "datastore_table",
                        "resource_name": "products_table",
                        "permission_ids": [
                            "datastore.table.read",
                            "datastore.record.write",
                        ],
                    }
                ],
            },
        )
    ]


def test_import_pod_bundle_table_create_strips_system_columns(tmp_path: Path):
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}),
        encoding="utf-8",
    )
    table_dir = tmp_path / "tables" / "expenses"
    table_dir.mkdir(parents=True)
    (table_dir / "expenses.json").write_text(
        json.dumps(
            {
                "name": "expenses",
                "enable_rls": True,
                "primary_key_column": "id",
                "columns": [
                    {"name": "id", "type": "UUID", "required": True, "auto": True},
                    {"name": "title", "type": "TEXT", "required": True},
                    {"name": "created_at", "type": "DATETIME", "system": True},
                    {"name": "updated_at", "type": "DATETIME", "system": True},
                    {"name": "user_id", "type": "UUID", "system": True},
                ],
            }
        ),
        encoding="utf-8",
    )

    create_payloads: list[dict[str, object]] = []

    client = FakeClient(
        pods=SimpleNamespace(
            update=lambda pod_id, request: {"id": pod_id, **_plain(request)}
        ),
        tables=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, payload: (
                create_payloads.append(_plain(payload))
                or {"name": _plain(payload)["name"]}
            ),
        ),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=tmp_path)

    assert result["ok"] is True
    assert len(create_payloads) == 1
    assert create_payloads[0]["columns"] == [
        {"name": "id", "type": "UUID", "required": True, "auto": True},
        {"name": "title", "type": "TEXT", "required": True},
    ]


def _reserved_column_bundle(tmp_path: Path, *, enable_rls: bool = True) -> None:
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}), encoding="utf-8"
    )
    table_dir = tmp_path / "tables" / "presence"
    table_dir.mkdir(parents=True)
    (table_dir / "presence.json").write_text(
        json.dumps(
            {
                "name": "presence",
                "enable_rls": enable_rls,
                "primary_key_column": "id",
                "columns": [
                    {"name": "user_id", "type": "TEXT"},
                    {"name": "status", "type": "TEXT"},
                ],
            }
        ),
        encoding="utf-8",
    )


def _no_resources_client() -> "FakeClient":
    return FakeClient(
        tables=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, payload: {"name": _plain(payload)["name"]},
        ),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )


def test_import_pod_bundle_dry_run_flags_declared_system_column(tmp_path: Path):
    _reserved_column_bundle(tmp_path)

    result = import_pod_bundle(
        _no_resources_client(), pod_id="pod_123", source_dir=tmp_path, dry_run=True
    )

    assert result["ok"] is False
    assert any(
        "reserved for the row owner" in err["message"] and "user_id" in err["message"]
        for err in result["errors"]
    )


def test_import_pod_bundle_rejects_declared_system_column(tmp_path: Path):
    _reserved_column_bundle(tmp_path)

    with pytest.raises(ValueError, match="user_id"):
        import_pod_bundle(_no_resources_client(), pod_id="pod_123", source_dir=tmp_path)


def test_import_pod_bundle_allows_user_id_without_rls(tmp_path: Path):
    # user_id is only system-managed when RLS is enabled; without it the author may
    # define their own user_id column.
    _reserved_column_bundle(tmp_path, enable_rls=False)

    result = import_pod_bundle(
        _no_resources_client(), pod_id="pod_123", source_dir=tmp_path, dry_run=True
    )

    assert result["ok"] is True


def test_import_pod_bundle_creates_user_id_without_rls(tmp_path: Path):
    # The import used to drop it as the row owner: the table was made without
    # the column and every write naming it failed afterwards.
    _reserved_column_bundle(tmp_path, enable_rls=False)
    created: list[dict[str, object]] = []
    client = _no_resources_client()
    client.tables.create = lambda pod_id, payload: (
        created.append(_plain(payload)) or {"name": _plain(payload)["name"]}
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=tmp_path)

    assert result["ok"] is True
    assert [c["name"] for c in created[0]["columns"]] == ["user_id", "status"]


def test_import_pod_bundle_dry_run_reports_validation_errors(tmp_path: Path):
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}), encoding="utf-8"
    )
    function_dir = tmp_path / "functions" / "broken_function"
    function_dir.mkdir(parents=True)
    (function_dir / "code.py").write_text("def not_valid(:\n", encoding="utf-8")
    (function_dir / "broken_function.json").write_text(
        json.dumps(
            {
                "name": "broken_function",
                "description": "Bad syntax test",
                "input_schema": {"type": "object"},
                "output_schema": {"type": "object"},
                "code": {"$file": "code.py"},
            }
        ),
        encoding="utf-8",
    )

    client = FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = import_pod_bundle(
        client, pod_id="pod_123", source_dir=tmp_path, dry_run=True
    )

    assert result["ok"] is False
    assert result["dry_run"] is True
    assert result["summary"]["functions"] == ["created:broken_function"]
    assert result["errors"]
    assert "Python syntax error" in result["errors"][0]["message"]


def test_build_app_bundle_uses_npm_ci_when_lockfile_exists(tmp_path: Path):
    resource_dir = tmp_path / "apps" / "support_app"
    source_dir = resource_dir / "source"
    source_dir.mkdir(parents=True)
    (source_dir / "package.json").write_text('{"name":"app"}\n', encoding="utf-8")
    (source_dir / "package-lock.json").write_text(
        '{"lockfileVersion": 3}\n', encoding="utf-8"
    )

    from lemma_cli.cli_app import pod_bundle

    calls: list[tuple[list[str], Path, bool, dict[str, str] | None]] = []
    original_run = pod_bundle._run_command

    def fake_run(command: list[str], *, cwd: Path, stream_output: bool, env=None):
        calls.append((command, cwd, stream_output, env))
        if command == ["npm", "run", "build"]:
            dist_dir = source_dir / "dist"
            dist_dir.mkdir()
            (dist_dir / "index.html").write_text("<html>fresh</html>", encoding="utf-8")
        return SimpleNamespace(stdout="", stderr="")

    pod_bundle._run_command = fake_run
    try:
        dist_path = _build_app_bundle(
            resource_dir,
            stream_output=False,
        )
    finally:
        pod_bundle._run_command = original_run

    assert dist_path == resource_dir / "dist.zip"
    with ZipFile(dist_path) as archive:
        assert archive.read("index.html").decode("utf-8") == "<html>fresh</html>"
    assert [call[:3] for call in calls] == [
        (["npm", "ci"], source_dir, False),
        (["npm", "run", "build"], source_dir, False),
    ]
    assert calls[0][3] is None
    assert calls[1][3] is None


def test_deploy_app_bundle_builds_with_project_env(
    tmp_path: Path,
    monkeypatch,
):
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    (source_dir / "package.json").write_text('{"name":"app"}\n', encoding="utf-8")
    (source_dir / ".env.local").write_text(
        "\n".join(
            [
                "VITE_LEMMA_API_URL=https://api.example.test",
                "VITE_LEMMA_AUTH_URL=https://auth.example.test",
                "VITE_LEMMA_POD_ID=pod_123",
                "VITE_LEMMA_APP_BASE_PATH=/",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    from lemma_cli.cli_app import app_bundle

    calls: list[dict[str, object]] = []

    def fake_run(command, *, cwd, env, check):
        calls.append({"command": command, "cwd": cwd, "env": env, "check": check})
        dist = source_dir / "dist"
        dist.mkdir()
        (dist / "index.html").write_text("<html>fresh</html>", encoding="utf-8")
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(app_bundle.subprocess, "run", fake_run)

    uploads: list[dict[str, object]] = []

    class FakeApps:
        def get(self, pod_id, app_name):
            return {"name": app_name, "public_slug": "ops-app"}

        def upload_bundle(self, pod_id, app_name, *, source_archive, dist_archive):
            uploads.append(
                {
                    "pod_id": pod_id,
                    "app_name": app_name,
                    "source_archive": source_archive,
                    "dist_archive": dist_archive,
                }
            )
            return {"ok": True}

    client = FakeClient(apps=FakeApps())

    result = app_bundle.deploy_app_bundle(
        client,
        pod_id="pod_123",
        app_name="support_app",
        source_dir=source_dir,
    )

    assert result == {"ok": True}
    assert calls[0]["command"] == [
        "npm",
        "run",
        "build",
    ]
    env = calls[0]["env"]
    assert env["VITE_LEMMA_API_URL"] == "https://api.example.test"
    assert env["VITE_LEMMA_AUTH_URL"] == "https://auth.example.test"
    assert env["VITE_LEMMA_POD_ID"] == "pod_123"
    assert env["VITE_LEMMA_APP_BASE_PATH"] == "/"
    assert len(uploads) == 1


def test_build_app_bundle_falls_back_to_npm_install_without_lockfile(tmp_path: Path):
    resource_dir = tmp_path / "apps" / "support_app"
    source_dir = resource_dir / "source"
    source_dir.mkdir(parents=True)
    (source_dir / "package.json").write_text('{"name":"app"}\n', encoding="utf-8")

    from lemma_cli.cli_app import pod_bundle

    calls: list[tuple[list[str], Path, bool, dict[str, str] | None]] = []
    original_run = pod_bundle._run_command

    def fake_run(command: list[str], *, cwd: Path, stream_output: bool, env=None):
        calls.append((command, cwd, stream_output, env))
        if command == ["npm", "run", "build"]:
            dist_dir = source_dir / "dist"
            dist_dir.mkdir()
            (dist_dir / "index.html").write_text("<html>fresh</html>", encoding="utf-8")
        return SimpleNamespace(stdout="", stderr="")

    pod_bundle._run_command = fake_run
    try:
        dist_path = _build_app_bundle(resource_dir, stream_output=False)
    finally:
        pod_bundle._run_command = original_run

    assert dist_path == resource_dir / "dist.zip"
    assert calls == [
        (["npm", "install"], source_dir, False, None),
        (["npm", "run", "build"], source_dir, False, None),
    ]


def test_import_pod_bundle_dry_run_validates_app_build(tmp_path: Path):
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}), encoding="utf-8"
    )
    app_dir = tmp_path / "apps" / "support_app"
    source_dir = app_dir / "source"
    source_dir.mkdir(parents=True)
    (source_dir / "package.json").write_text('{"name":"app"}\n', encoding="utf-8")
    (app_dir / "support_app.json").write_text(
        json.dumps({"name": "support_app", "description": "app"}),
        encoding="utf-8",
    )

    client = FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    from lemma_cli.cli_app import pod_bundle

    original_build = pod_bundle._build_app_bundle
    pod_bundle._build_app_bundle = lambda resource_dir, stream_output: (
        "<html>built</html>"
    )
    try:
        result = import_pod_bundle(
            client, pod_id="pod_123", source_dir=tmp_path, dry_run=True
        )
    finally:
        pod_bundle._build_app_bundle = original_build

    assert result["ok"] is True
    assert result["summary"]["apps"] == ["created:support_app"]


def test_import_pod_bundle_validates_and_uploads_app_source(tmp_path: Path):
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}), encoding="utf-8"
    )
    app_dir = tmp_path / "apps" / "support_app"
    source_dir = app_dir / "source"
    source_dir.mkdir(parents=True)
    (source_dir / "package.json").write_text('{"name":"app"}\n', encoding="utf-8")
    (app_dir / "support_app.json").write_text(
        json.dumps({"name": "support_app", "description": "app"}),
        encoding="utf-8",
    )

    deploy_calls: list[dict[str, object]] = []

    client = FakeClient(
        pods=SimpleNamespace(
            update=lambda pod_id, request: {"id": pod_id, **_plain(request)}
        ),
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, payload: {"name": _plain(payload)["name"]},
        ),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    from lemma_cli.cli_app import pod_bundle

    original_build = pod_bundle._build_app_bundle
    original_deploy = pod_bundle.deploy_app_bundle

    def fake_deploy(
        client,
        *,
        pod_id: str,
        app_name: str,
        source_dir: Path,
        dist_dir=None,
        ensure_exists=False,
        target_env=None,
    ):
        deploy_calls.append(
            {
                "pod_id": pod_id,
                "app_name": app_name,
                "source_dir": source_dir,
                "dist_dir": dist_dir,
                "ensure_exists": ensure_exists,
            }
        )
        return {"ok": True}

    pod_bundle._build_app_bundle = lambda resource_dir, stream_output: (
        resource_dir / "dist.zip"
    )
    pod_bundle.deploy_app_bundle = fake_deploy
    try:
        result = import_pod_bundle(
            client,
            pod_id="pod_123",
            source_dir=tmp_path,
        )
    finally:
        pod_bundle._build_app_bundle = original_build
        pod_bundle.deploy_app_bundle = original_deploy

    assert result["ok"] is True
    assert deploy_calls == [
        {
            "pod_id": "pod_123",
            "app_name": "support_app",
            "source_dir": source_dir,
            "dist_dir": None,
            "ensure_exists": False,
        },
    ]


def test_import_pod_bundle_retries_app_create_with_unique_public_slug_on_conflict(
    tmp_path: Path,
):
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}), encoding="utf-8"
    )
    app_dir = tmp_path / "apps" / "support_app"
    source_dir = app_dir / "source"
    source_dir.mkdir(parents=True)
    (source_dir / "package.json").write_text('{"name":"app"}\n', encoding="utf-8")
    (app_dir / "support_app.json").write_text(
        json.dumps(
            {
                "name": "support_app",
                "public_slug": "support-app",
                "description": "app",
            }
        ),
        encoding="utf-8",
    )

    create_payloads: list[dict[str, object]] = []

    def create_app(pod_id: str, payload) -> dict[str, object]:
        plain = _plain(payload)
        create_payloads.append(plain)
        if len(create_payloads) == 1:
            raise LemmaAPIError(
                status_code=409,
                message="App with public slug exists",
                code="APP_CONFLICT",
            )
        return {"name": plain["name"]}

    client = FakeClient(
        pods=SimpleNamespace(
            update=lambda pod_id, request: {"id": pod_id, **_plain(request)}
        ),
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=create_app,
            upload_bundle=lambda pod_id, app_name, source_archive=None, dist_archive=None: {},
        ),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    from lemma_cli.cli_app import pod_bundle

    original_build = pod_bundle._build_app_bundle
    original_deploy = pod_bundle.deploy_app_bundle
    pod_bundle._build_app_bundle = lambda resource_dir, stream_output: (
        resource_dir / "dist.zip"
    )
    pod_bundle.deploy_app_bundle = (
        lambda client, *, pod_id, app_name, source_dir, dist_dir=None, ensure_exists=False, target_env=None: {}
    )
    try:
        result = import_pod_bundle(client, pod_id="pod_123", source_dir=tmp_path)
    finally:
        pod_bundle._build_app_bundle = original_build
        pod_bundle.deploy_app_bundle = original_deploy

    assert result["ok"] is True
    assert create_payloads == [
        {
            "name": "support_app",
            "public_slug": "support-app",
            "description": "app",
        },
        {
            "name": "support_app",
            "public_slug": "support-app-pod123",
            "description": "app",
        },
    ]


def test_export_pod_bundle_writes_normalized_surfaces(tmp_path: Path):
    client = FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "demo-pod"}),
        surfaces=SimpleNamespace(
            list=lambda pod_id, limit=100: {
                "items": [
                    {
                        "id": "surface_1",
                        "pod_id": pod_id,
                        "platform": "SLACK",
                        "surface_type": "SLACK",
                        "agent_id": "agent_1",
                        "agent_name": "triage-agent",
                        "credential_mode": "CUSTOM",
                        "pod_connector": "slack-shared",
                        "status": "ACTIVE",
                        "webhook_url": "https://example.com/hook",
                        "surface_identity_id": "B123",
                        "config": {
                            "type": "SLACK",
                            "id": "cfg_1",
                            "dm": {"enabled": True},
                            "setup": {"step": "done"},
                            "channels": [
                                {
                                    "enabled": True,
                                    "channel_id": "C123",
                                    "channel_name": "support",
                                    "agent_name": "triage-agent",
                                    "external_workspace_id": "T123",
                                },
                                {"enabled": False, "channel_id": "C999"},
                            ],
                            "identity": {
                                "allowed_domains": ["example.com"],
                                "allowed_email_addresses": [],
                                "internal_field": "x",
                            },
                        },
                    }
                ]
            }
        ),
    )

    result = export_pod_bundle(
        client,
        pod_id="pod_123",
        output_dir=tmp_path,
        include={"surfaces"},
    )

    assert result["ok"] is True
    assert result["counts"]["surfaces"] == 1
    # The pod connector slug is portable as it is: no account variable.
    assert result["variables"] == []
    surface_json = tmp_path / "demo-pod" / "surfaces" / "slack" / "slack.json"
    assert surface_json.exists()
    payload = json.loads(surface_json.read_text(encoding="utf-8"))
    assert payload == {
        "name": "slack",
        "platform": "SLACK",
        "default_agent_name": "triage-agent",
        "credential_mode": "CUSTOM",
        "pod_connector": "slack-shared",
        "is_enabled": True,
        "config": {
            # The place travels, not a per-channel agent: a surface answers as
            # exactly one agent, named once by `default_agent_name` above.
            "channels": [
                {
                    "channel_id": "C123",
                    "channel_name": "support",
                }
            ],
            "identity": {"allowed_domains": ["example.com"]},
            # Written at their defaults too: an import onto an existing
            # surface keeps whatever it is not given.
            "send_policy": {"allow_send": False},
            "groups": {"answers_outsiders": True},
            "contacts": {"answer": "off"},
        },
    }


def test_import_pod_bundle_upserts_surfaces_by_name(tmp_path: Path):
    surfaces_root = tmp_path / "surfaces"
    slack_dir = surfaces_root / "slack"
    slack_dir.mkdir(parents=True)
    (slack_dir / "slack.json").write_text(
        json.dumps(
            {
                "name": "slack",
                "platform": "SLACK",
                "default_agent_name": "triage-agent",
                "credential_mode": "CUSTOM",
                "is_enabled": True,
                "config": {"identity": {"allowed_domains": ["example.com"]}},
            }
        ),
        encoding="utf-8",
    )
    telegram_dir = surfaces_root / "telegram"
    telegram_dir.mkdir(parents=True)
    (telegram_dir / "telegram.json").write_text(
        json.dumps(
            {
                "name": "telegram",
                "platform": "TELEGRAM",
                "default_agent_name": "inbox-agent",
                "is_enabled": False,
            }
        ),
        encoding="utf-8",
    )

    upserted: list[tuple[str, str, dict[str, object]]] = []

    client = FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(
            list=lambda pod_id, limit=100: {
                "items": [{"id": "surface_1", "platform": "SLACK"}]
            },
            upsert=lambda pod_id, platform, payload: (
                upserted.append((pod_id, platform, _plain(payload)))
                or {"id": "surface_1", "platform": platform}
            ),
        ),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=surfaces_root)

    assert result["ok"] is True
    assert sorted(result["summary"]["surfaces"]) == [
        "created:telegram",
        "updated:slack",
    ]
    # Addressed by the pod-unique surface name; the platform rides in the body
    # because it is not the key.
    assert upserted == [
        (
            "pod_123",
            "slack",
            {
                "default_agent_name": "triage-agent",
                "credential_mode": "CUSTOM",
                "is_enabled": True,
                "config": {"identity": {"allowed_domains": ["example.com"]}},
                "platform": "SLACK",
            },
        ),
        (
            "pod_123",
            "telegram",
            {
                "default_agent_name": "inbox-agent",
                "is_enabled": False,
                "platform": "TELEGRAM",
            },
        ),
    ]


def _surface_item(name: str, agent: str) -> dict[str, object]:
    return {
        "id": f"surface_{name}",
        "pod_id": "pod_123",
        "platform": "SLACK",
        "name": name,
        "agent_name": agent,
        "is_enabled": True,
    }


def test_export_pod_bundle_keeps_every_surface_of_one_platform(tmp_path: Path):
    """A pod may run two Slack surfaces; both have to leave in the bundle.

    Export used to dedupe on platform, so the second Slack surface was dropped
    without a warning and the bundle silently described a pod that did not
    exist.
    """
    client = FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "demo-pod"}),
        surfaces=SimpleNamespace(
            list=lambda pod_id, limit=100: {
                "items": [
                    _surface_item("support", "triage-agent"),
                    _surface_item("sales", "deals-agent"),
                ]
            }
        ),
    )

    result = export_pod_bundle(
        client, pod_id="pod_123", output_dir=tmp_path, include={"surfaces"}
    )

    assert result["counts"]["surfaces"] == 2
    surfaces_root = tmp_path / "demo-pod" / "surfaces"
    assert sorted(d.name for d in surfaces_root.iterdir()) == ["sales", "support"]
    for name, agent in (("support", "triage-agent"), ("sales", "deals-agent")):
        payload = json.loads(
            (surfaces_root / name / f"{name}.json").read_text(encoding="utf-8")
        )
        assert payload["name"] == name
        assert payload["platform"] == "SLACK"
        assert payload["default_agent_name"] == agent


def test_import_pod_bundle_does_not_collapse_two_surfaces_of_one_platform(
    tmp_path: Path,
):
    """The mirror of the export case, and the reason the key matters.

    Keyed on platform, the second Slack surface was reported as an update of
    the first and overwrote it — one surface where the bundle asked for two.
    """
    surfaces_root = tmp_path / "surfaces"
    for name, agent in (("support", "triage-agent"), ("sales", "deals-agent")):
        resource_dir = surfaces_root / name
        resource_dir.mkdir(parents=True)
        (resource_dir / f"{name}.json").write_text(
            json.dumps(
                {"name": name, "platform": "SLACK", "default_agent_name": agent}
            ),
            encoding="utf-8",
        )

    upserted: list[tuple[str, dict[str, object]]] = []
    client = FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(
            # The pod already runs the first of the two.
            list=lambda pod_id, limit=100: {
                "items": [_surface_item("support", "triage-agent")]
            },
            upsert=lambda pod_id, name, payload: (
                upserted.append((name, _plain(payload)))
                or {"id": f"surface_{name}", "name": name}
            ),
        ),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=surfaces_root)

    assert result["ok"] is True
    assert sorted(result["summary"]["surfaces"]) == [
        "created:sales",
        "updated:support",
    ]
    assert [name for name, _ in upserted] == ["sales", "support"]
    assert {name: body["default_agent_name"] for name, body in upserted} == {
        "support": "triage-agent",
        "sales": "deals-agent",
    }


def test_import_pod_bundle_rejects_unknown_surface_platform(tmp_path: Path):
    surfaces_root = tmp_path / "surfaces"
    bogus_dir = surfaces_root / "myspace"
    bogus_dir.mkdir(parents=True)
    (bogus_dir / "myspace.json").write_text(
        json.dumps({"name": "myspace", "platform": "MYSPACE"}),
        encoding="utf-8",
    )

    client = FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(list=lambda pod_id, limit=100: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = import_pod_bundle(
        client, pod_id="pod_123", source_dir=surfaces_root, dry_run=True
    )

    assert result["ok"] is False
    assert any(
        "Unknown surface platform" in error["message"] for error in result["errors"]
    )


def test_import_pod_bundle_applies_workflow_graph(tmp_path: Path):
    workflows_root = tmp_path / "workflows"
    workflow_dir = workflows_root / "intake"
    workflow_dir.mkdir(parents=True)
    nodes = [
        {
            "id": "start_fn",
            "type": "FUNCTION",
            "config": {"function_name": "create_ticket"},
        },
        {"id": "end", "type": "END"},
    ]
    edges = [{"id": "e1", "source": "start_fn", "target": "end"}]
    (workflow_dir / "intake.json").write_text(
        json.dumps(
            {
                "name": "intake",
                "description": "Intake flow",
                "start": {"type": "MANUAL"},
                "nodes": nodes,
                "edges": edges,
            }
        ),
        encoding="utf-8",
    )

    created: list[dict[str, object]] = []
    graphs: list[tuple[str, str, dict[str, object]]] = []

    client = FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, payload: (
                created.append(_plain(payload)) or {"name": "intake"}
            ),
            update_graph=lambda pod_id, name, payload: (
                graphs.append((pod_id, name, _plain(payload))) or {"name": name}
            ),
        ),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=workflows_root)

    assert result["ok"] is True
    assert result["summary"]["workflows"] == ["created:intake"]
    assert created and created[0]["name"] == "intake"
    assert graphs == [
        (
            "pod_123",
            "intake",
            {"nodes": nodes, "edges": edges, "start": {"type": "MANUAL"}},
        )
    ]


def test_order_table_dirs_respects_foreign_keys(tmp_path: Path):
    from lemma_cli.cli_app.pod_bundle import _order_table_dirs_by_dependency

    tables_root = tmp_path / "tables"
    # ticket_events references tickets; alphabetical order would create it first.
    events_dir = tables_root / "ticket_events"
    events_dir.mkdir(parents=True)
    (events_dir / "ticket_events.json").write_text(
        json.dumps(
            {
                "name": "ticket_events",
                "columns": [
                    {
                        "name": "ticket_id",
                        "type": "UUID",
                        "foreign_key": {"references": "tickets.id"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    tickets_dir = tables_root / "tickets"
    tickets_dir.mkdir(parents=True)
    (tickets_dir / "tickets.json").write_text(
        json.dumps({"name": "tickets", "columns": [{"name": "title", "type": "TEXT"}]}),
        encoding="utf-8",
    )

    ordered = _order_table_dirs_by_dependency([events_dir, tickets_dir])
    assert [path.name for path in ordered] == ["tickets", "ticket_events"]


def _empty_files_client() -> "FakeClient":
    return FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        schedules=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(list=lambda pod_id, limit=100: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )


def test_import_pod_bundle_ignores_empty_resource_dir(tmp_path: Path):
    """An author deleted a starter resource's JSON but left the empty directory
    (e.g. `tables/items/` with no `items.json`). The leftover dir must be treated
    as "not a resource" and ignored, not break the import plan."""
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}), encoding="utf-8"
    )
    tables_root = tmp_path / "tables"

    real_table = tables_root / "expenses"
    real_table.mkdir(parents=True)
    (real_table / "expenses.json").write_text(
        json.dumps(
            {
                "name": "expenses",
                "columns": [{"name": "title", "type": "TEXT", "required": True}],
            }
        ),
        encoding="utf-8",
    )

    # Empty leftover: directory exists but has no `items.json` (or no JSON at all).
    (tables_root / "items").mkdir(parents=True)

    result = import_pod_bundle(
        _empty_files_client(), pod_id="pod_123", source_dir=tmp_path, dry_run=True
    )

    assert result["ok"] is True
    assert result["errors"] == []
    # Only the real table is in the plan; the empty `items/` dir is ignored.
    assert result["summary"]["tables"] == ["created:expenses"]


def test_import_pod_bundle_accepts_lemma_app_json_manifest(tmp_path: Path):
    """Some app scaffolds write `lemma.app.json` instead of `<name>.json`.
    The importer should accept it as the app's manifest."""
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}), encoding="utf-8"
    )
    app_dir = tmp_path / "apps" / "spark_board"
    app_dir.mkdir(parents=True)
    (app_dir / "lemma.app.json").write_text(
        json.dumps({"name": "spark_board", "description": "Spark Board"}),
        encoding="utf-8",
    )

    create_payloads: list[dict[str, object]] = []

    client = _empty_files_client()
    client.pods = SimpleNamespace(
        update=lambda pod_id, request: {"id": pod_id, **_plain(request)}
    )
    client.apps = SimpleNamespace(
        list=lambda pod_id, limit=1000: {"items": []},
        create=lambda pod_id, payload: (
            create_payloads.append(_plain(payload)) or {"name": _plain(payload)["name"]}
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=tmp_path)

    assert result["ok"] is True
    assert result["summary"]["apps"] == ["created:spark_board"]
    assert create_payloads == [{"name": "spark_board", "description": "Spark Board"}]


# --- $POD_MEMBER import resolution (export tokenizes; import must substitute) ---


def _write_tokenized_workflow(root: Path, name: str = "approval") -> None:
    wf_dir = root / "workflows" / name
    wf_dir.mkdir(parents=True)
    (wf_dir / f"{name}.json").write_text(
        json.dumps(
            {
                "name": name,
                "nodes": [
                    {
                        "id": "n1",
                        "type": "FORM",
                        "config": {"assignee_pod_member_id": "$POD_MEMBER"},
                    }
                ],
                "edges": [],
            }
        ),
        encoding="utf-8",
    )


def _import_client(recorded, *, members, profile_id="user-1"):
    return FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        schedules=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(list=lambda pod_id, limit=100: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, request: {"name": _plain(request).get("name")},
            update_graph=lambda pod_id, name, payload: (
                recorded.append((name, payload)) or {"name": name}
            ),
        ),
        members=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": members}),
        user=SimpleNamespace(profile=lambda: SimpleNamespace(id=profile_id)),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )


def _assignee_in(recorded) -> str:
    assert len(recorded) == 1
    _name, payload = recorded[0]
    return payload["nodes"][0]["config"]["assignee_pod_member_id"]


def test_import_resolves_pod_member_token_to_importing_member(tmp_path: Path):
    _write_tokenized_workflow(tmp_path)
    recorded: list = []
    client = _import_client(
        recorded,
        members=[{"user_id": "user-1", "pod_member_id": "member-1", "email": "a@x.io"}],
        profile_id="user-1",
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=tmp_path)

    assert result["ok"] is True
    assert _assignee_in(recorded) == "member-1"  # NOT the literal "$POD_MEMBER"


def test_import_pod_member_override_takes_precedence(tmp_path: Path):
    _write_tokenized_workflow(tmp_path)
    recorded: list = []
    # No matching member + a different profile: override must still win.
    client = _import_client(recorded, members=[], profile_id="nobody")

    result = import_pod_bundle(
        client, pod_id="pod_123", source_dir=tmp_path, pod_member_id="explicit-member"
    )

    assert result["ok"] is True
    assert _assignee_in(recorded) == "explicit-member"


def test_import_fails_loudly_when_token_unresolvable(tmp_path: Path):
    _write_tokenized_workflow(tmp_path)
    recorded: list = []
    client = _import_client(
        recorded,
        members=[
            {"user_id": "someone-else", "pod_member_id": "member-9", "email": "b@x.io"}
        ],
        profile_id="user-1",  # importing user is not a member
    )

    with pytest.raises(ValueError, match=r"\$POD_MEMBER|--pod-member"):
        import_pod_bundle(client, pod_id="pod_123", source_dir=tmp_path)
    assert recorded == []  # nothing imported with a bogus assignee


def test_resource_dirs_warns_on_misnamed_manifest(tmp_path: Path, monkeypatch):
    (tmp_path / "tables" / "good").mkdir(parents=True)
    (tmp_path / "tables" / "good" / "good.json").write_text("{}", encoding="utf-8")
    (tmp_path / "tables" / "misnamed").mkdir(parents=True)
    (tmp_path / "tables" / "misnamed" / "oops.json").write_text("{}", encoding="utf-8")
    (tmp_path / "tables" / "leftover_empty").mkdir(parents=True)

    msgs: list[str] = []
    monkeypatch.setattr(
        pod_bundle_module.console, "print", lambda *a, **k: msgs.append(str(a[0]))
    )

    dirs = _resource_dirs(tmp_path, "tables")

    assert [d.name for d in dirs] == ["good"]
    assert any("misnamed" in m for m in msgs)  # non-empty + no manifest → warn
    assert not any("leftover_empty" in m for m in msgs)  # empty → silent


def test_export_then_seed_table_data_strips_audit_columns(tmp_path: Path):
    from lemma_cli.cli_app.pod_bundle import (
        _ByteBudget,
        _export_table_data,
        _import_table_data,
        _RowBudget,
    )

    resource_dir = tmp_path / "tables" / "people"
    resource_dir.mkdir(parents=True)
    src_rows = [
        {
            "id": "11111111-1111-1111-1111-111111111111",
            "name": "Ada",
            "user_id": "old-user",
            "created_at": "2020-01-01",
            "updated_at": "2021-01-01",
        },
        {
            "id": "22222222-2222-2222-2222-222222222222",
            "name": "Lin",
            "user_id": "old-user",
            "created_at": "2020-01-01",
            "updated_at": "2021-01-01",
        },
    ]

    export_sdk = SimpleNamespace(
        records=SimpleNamespace(
            list=lambda table, *, limit, offset: {
                "items": src_rows[offset : offset + limit],
                "total": len(src_rows),
            }
        )
    )
    _export_table_data(
        export_sdk,
        "people",
        resource_dir,
        row_budget=_RowBudget(),
        data_budget=_ByteBudget(per_item=10_000_000, total=20_000_000, warnings=[]),
        warnings=[],
    )
    assert (resource_dir / "data.csv").is_file()

    captured: list[tuple[str, list[dict]]] = []
    import_sdk = SimpleNamespace(
        records=SimpleNamespace(
            bulk_create=lambda table, items, upsert=False, intent=None: (
                captured.append((table, items, upsert)) or len(items)
            )
        )
    )
    count = _import_table_data(import_sdk, "people", resource_dir)

    assert count == 2
    table, items, upsert = captured[0]
    assert table == "people"
    assert upsert is True  # idempotent re-seed
    for item in items:
        # Audit/ownership columns are dropped so the backend manages them.
        assert "user_id" not in item
        assert "created_at" not in item
        assert "updated_at" not in item
        # Primary key + business columns survive for FK integrity.
        assert "id" in item
        assert "name" in item


def test_with_files_export_then_import_round_trip(tmp_path: Path):
    from lemma_cli.cli_app import pod_bundle
    from lemma_cli.cli_app.pod_bundle import _export_pod_files, _import_pod_files

    items = {
        "d1": {
            "id": "d1",
            "name": "docs",
            "kind": "FOLDER",
            "visibility": "POD",
            "path": "/docs",
        },
        "f1": {
            "id": "f1",
            "name": "guide.md",
            "kind": "FILE",
            "visibility": "POD",
            "path": "/docs/guide.md",
            "description": "the guide",
            "search_enabled": True,
        },
    }

    def download(_pod_id: str, path: str) -> bytes:
        assert path == "/docs/guide.md"
        return b"hello world"

    export_client = FakeClient(files=SimpleNamespace(download=download))
    original_fetch = pod_bundle.fetch_files_index
    pod_bundle.fetch_files_index = lambda _client, _pod_id: ({None: []}, items)
    try:
        counts = _export_pod_files(
            export_client, "pod_123", tmp_path, file_folders=["/docs"]
        )
    finally:
        pod_bundle.fetch_files_index = original_fetch

    assert counts == {"folders": 1, "files": 1}
    assert (tmp_path / "files" / "docs" / "guide.md").read_bytes() == b"hello world"
    manifest = json.loads((tmp_path / "files" / ".files.json").read_text())
    assert manifest["files"][0]["path"] == "/docs/guide.md"

    uploads: list[dict[str, object]] = []

    def upload(
        _pod_id: str,
        *,
        file_path: str,
        directory_path: str,
        name: str,
        description=None,
        search_enabled: bool = True,
        visibility=None,
    ) -> dict[str, object]:
        uploads.append(
            {
                "name": name,
                "directory_path": directory_path,
                "description": description,
                "search_enabled": search_enabled,
                "visibility": visibility,
                "content": Path(file_path).read_bytes(),
            }
        )
        return {"path": f"{directory_path.rstrip('/')}/{name}"}

    def create_folder(_pod_id: str, **kwargs) -> dict[str, object]:
        path = str(kwargs.get("path") or kwargs.get("directory_path") or "/")
        return {"path": path}

    import_client = FakeClient(
        files=SimpleNamespace(upload=upload, create_folder=create_folder)
    )
    original_list = pod_bundle._list_pod_visible_items
    pod_bundle._list_pod_visible_items = lambda _client, _pod_id: []
    try:
        summary = _import_pod_files(import_client, "pod_123", tmp_path, with_files=True)
    finally:
        pod_bundle._list_pod_visible_items = original_list

    assert summary == ["created-folder:docs", "uploaded-file:docs/guide.md"]
    assert uploads[0]["name"] == "guide.md"
    assert uploads[0]["directory_path"] == "/docs"
    assert uploads[0]["description"] == "the guide"
    assert uploads[0]["search_enabled"] is True
    assert uploads[0]["content"] == b"hello world"


def test_variable_applier_resolves_and_strips_unresolved(tmp_path: Path):
    from lemma_cli.cli_app.pod_bundle import _build_variable_applier

    (tmp_path / "pod.json").write_text(
        json.dumps(
            {
                "name": "demo",
                "variables": {
                    "approver": {"type": "pod_member"},
                    "region": {"type": "string"},
                    "ghost": {"type": "string"},
                },
            }
        ),
        encoding="utf-8",
    )
    apply = _build_variable_applier(
        client=None,
        pod_sdk=None,
        source_dir=tmp_path,
        var_overrides={"region": "eu"},
        member_override="member-xyz",
    )
    out = apply(
        {
            "assignee_pod_member_id": "${approver}",
            "region": "${region}",
            "other": "${ghost}",
            "keep": "value",
        }
    )
    assert out["assignee_pod_member_id"] == "member-xyz"  # pod_member default
    assert out["region"] == "eu"  # --var override
    assert "other" not in out  # unresolved -> field dropped
    assert out["keep"] == "value"


def test_a_bundle_asking_for_an_account_still_imports_with_a_warning(
    tmp_path: Path, capsys
):
    """An ``account`` variable predates pod connectors. It is deprecated, not
    refused -- templates nobody re-exported still import, as the server's
    importer takes them: an optional variable, resolved only by --var (never
    by the exporting org's recorded default)."""
    from lemma_cli.cli_app.pod_bundle import _build_variable_applier

    (tmp_path / "pod.json").write_text(
        json.dumps(
            {
                "name": "demo",
                "variables": {
                    "slack_account": {
                        "type": "account",
                        "connector": "slack",
                        "default": "acct-from-the-exporting-org",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    def applier(overrides):
        return _build_variable_applier(
            client=None,
            pod_sdk=None,
            source_dir=tmp_path,
            var_overrides=overrides,
            member_override=None,
        )

    unsupplied = applier(None)
    assert "slack_account" in _console_text(capsys)
    assert unsupplied({"account_id": "${slack_account}", "keep": 1}) == {"keep": 1}

    supplied = applier({"slack_account": "acct-mine"})
    assert supplied({"account_id": "${slack_account}"}) == {"account_id": "acct-mine"}


def _console_text(capsys) -> str:
    """What the import printed, with rich's line wrapping undone."""
    captured = capsys.readouterr()
    return " ".join((captured.out + captured.err).split())


def _account_bundle(root: Path) -> Path:
    """A bundle exported before pod connectors: a webhook schedule and a
    surface that name an account through an ``account`` variable."""
    (root / "pod.json").write_text(
        json.dumps(
            {
                "name": "demo",
                "variables": {"gmail_account": {"type": "account"}},
            }
        ),
        encoding="utf-8",
    )
    schedule_dir = root / "schedules" / "inbox-watch"
    schedule_dir.mkdir(parents=True)
    (schedule_dir / "inbox-watch.json").write_text(
        json.dumps(
            {
                "name": "inbox-watch",
                "schedule_type": "WEBHOOK",
                "agent_name": "triage",
                "config": {"source": "composio"},
                "account_id": "${gmail_account}",
                "connector_trigger_id": "gmail:new_message",
            }
        ),
        encoding="utf-8",
    )
    surface_dir = root / "surfaces" / "slack"
    surface_dir.mkdir(parents=True)
    (surface_dir / "slack.json").write_text(
        json.dumps(
            {
                "name": "slack",
                "platform": "SLACK",
                "default_agent_name": "triage",
                "account_id": "${gmail_account}",
            }
        ),
        encoding="utf-8",
    )
    return root


def _account_bundle_client(created: list, upserted: list) -> FakeClient:
    empty = {"items": []}
    return FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: empty),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: empty),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: empty),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: empty),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: empty),
        schedules=SimpleNamespace(
            list=lambda pod_id, limit=1000: empty,
            create=lambda pod_id, request: (
                created.append(_plain(request)) or {"id": "sch-1", **_plain(request)}
            ),
        ),
        surfaces=SimpleNamespace(
            list=lambda pod_id, limit=100: empty,
            upsert=lambda pod_id, name, payload: (
                upserted.append(_plain(payload)) or {"name": name}
            ),
        ),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )


def test_an_account_named_schedule_is_skipped_when_no_account_is_supplied(
    tmp_path: Path, capsys
):
    """Without an account the schedule cannot listen: it is left out and said
    so, rather than failing the import -- the server's importer does the same."""
    created: list = []
    upserted: list = []
    result = import_pod_bundle(
        _account_bundle_client(created, upserted),
        pod_id="pod_123",
        source_dir=_account_bundle(tmp_path),
    )

    assert result["ok"] is True
    assert created == []
    assert result["summary"]["schedules"] == ["skipped:inbox-watch"]
    # The surface still imports, on the platform's own bot, with no account.
    assert len(upserted) == 1 and "account_id" not in upserted[0]
    out = _console_text(capsys)
    assert "'inbox-watch' named a connected account" in out
    assert "not imported" in out
    # Said as the server's importer says it: a surface left on its own bot.
    assert "surface 'slack' named a connected account" in out
    assert "platform's own bot" in out


def test_an_account_named_schedule_sends_the_supplied_account_deprecated(
    tmp_path: Path, capsys
):
    """Given an account, the schedule is created with the deprecated
    ``account_id``, which the server turns into the pod connector serving it."""
    created: list = []
    upserted: list = []
    result = import_pod_bundle(
        _account_bundle_client(created, upserted),
        pod_id="pod_123",
        source_dir=_account_bundle(tmp_path),
        variables={"gmail_account": "11111111-2222-3333-4444-555555555555"},
    )

    assert result["ok"] is True
    assert result["summary"]["schedules"] == ["created:inbox-watch"]
    assert created[0]["account_id"] == "11111111-2222-3333-4444-555555555555"
    assert "pod_connector" not in created[0]
    assert upserted[0]["account_id"] == "11111111-2222-3333-4444-555555555555"
    out = _console_text(capsys)
    assert "surface 'slack' names an account (deprecated)" in out
    assert "pod connector serving that account" in out


def test_variable_applier_rejects_unknown_var(tmp_path: Path):
    from lemma_cli.cli_app.pod_bundle import _build_variable_applier

    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "variables": {"approver": {"type": "pod_member"}}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unknown --var"):
        _build_variable_applier(
            client=None,
            pod_sdk=None,
            source_dir=tmp_path,
            var_overrides={"nope": "x"},
            member_override="m",
        )


def _empty_pod_client(pod_updates: list) -> "FakeClient":
    return FakeClient(
        pods=SimpleNamespace(
            update=lambda pod_id, payload: pod_updates.append((pod_id, _plain(payload)))
        ),
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        schedules=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(list=lambda pod_id, limit=100: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )


def test_import_pod_bundle_does_not_rename_pod_by_default(tmp_path: Path):
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "bundle-name", "description": "from bundle"}),
        encoding="utf-8",
    )
    for name in (
        "tables",
        "functions",
        "agents",
        "workflows",
        "schedules",
        "surfaces",
        "apps",
        "files",
    ):
        (tmp_path / name).mkdir()

    pod_updates: list = []
    import_pod_bundle(
        _empty_pod_client(pod_updates), pod_id="pod_123", source_dir=tmp_path
    )
    assert pod_updates == []  # target pod is never renamed by default

    import_pod_bundle(
        _empty_pod_client(pod_updates),
        pod_id="pod_123",
        source_dir=tmp_path,
        set_pod_meta=True,
    )
    assert pod_updates == [
        ("pod_123", {"name": "bundle-name", "description": "from bundle"})
    ]


def test_export_contents_manifest_roundtrip(tmp_path: Path):
    from lemma_cli.cli_app.pod_bundle import (
        _read_export_contents,
        _record_export_contents,
    )

    (tmp_path / "pod.json").write_text(json.dumps({"name": "demo"}), encoding="utf-8")
    contents = _record_export_contents(
        tmp_path,
        included={"tables", "files"},
        excluded=set(),
        names={"issues", "/docs"},
        with_data=True,
        with_files=True,
    )
    assert contents == {
        "resources": ["files", "tables"],
        "names": ["/docs", "issues"],
        "with_data": True,
        "with_files": True,
    }
    pod = json.loads((tmp_path / "pod.json").read_text(encoding="utf-8"))
    assert pod["contents"]["with_data"] is True
    # Re-readable (drives import auto-enable of data/files).
    assert _read_export_contents(tmp_path) == contents
    # Older bundle without a contents block reads as empty.
    (tmp_path / "bare").mkdir()
    (tmp_path / "bare" / "pod.json").write_text('{"name":"x"}', encoding="utf-8")
    assert _read_export_contents(tmp_path / "bare") == {}


def test_validate_grant_references_flags_dangling_grants(tmp_path: Path):
    """Folders and documents have visibility of their own, so one hidden from
    the importer is not missing from the pod: that is an advisory. A machine
    has no such visibility, so one missing from its listing is missing."""
    from lemma_cli.cli_app.pod_bundle import _validate_grant_references

    agent_dir = tmp_path / "agents" / "triage"
    agent_dir.mkdir(parents=True)
    grants = [
        ("datastore_table", "issues", "datastore.table.read"),
        ("folder", "/docs/missing", "folder.read"),
        ("document", "/docs/guide.md", "document.read"),
        ("machine", "builder", "machine.use"),
    ]
    (agent_dir / "triage.json").write_text(
        json.dumps(
            {
                "name": "triage",
                "permissions": {
                    "grants": [
                        {
                            "resource_type": rtype,
                            "resource_name": name,
                            "permission_ids": [permission],
                        }
                        for rtype, name, permission in grants
                    ]
                },
            }
        ),
        encoding="utf-8",
    )

    known = {"datastore_table": {"issues"}, "function": set(), "agent": set()}
    no_machines = SimpleNamespace(
        machines=SimpleNamespace(list=lambda **_: {"machines": []})
    )

    def check(folders: set[str], documents: set[str]) -> tuple[list, list[str]]:
        issues: list = []
        advisories: list[str] = []
        _validate_grant_references(
            tmp_path,
            issues,
            advisories=advisories,
            client=no_machines,
            pod_sdk=SimpleNamespace(pod_id="pod_1"),
            known=known,
            valid_folder_keys=folders,
            valid_document_keys=documents,
        )
        return [issue.message for issue in issues], advisories

    errors, advisories = check(set(), set())
    assert len(errors) == 1 and "machine 'builder'" in errors[0]
    assert any("/docs/missing" in a for a in advisories)
    assert any("/docs/guide.md" in a for a in advisories)
    assert not any("'issues'" in a for a in advisories + errors)

    # A document grant is checked against files, a folder grant against folders.
    _, advisories = check({"docs/missing"}, {"docs/guide.md"})
    assert advisories == []


def test_a_grant_on_a_table_or_workload_nobody_can_see_refuses_the_plan(
    tmp_path: Path,
):
    """Refused before anything is written, as the server's import refuses it:
    a table, function, agent or workflow the importer cannot see is either
    missing or not theirs to grant, and the permissions step -- the import's
    last -- would fail. No grant waits for a table made later; one this bundle
    brings, or the pod has, passes."""
    from lemma_cli.cli_app.pod_bundle import _validate_grant_references

    (tmp_path / "tables" / "bundled").mkdir(parents=True)
    (tmp_path / "tables" / "bundled" / "bundled.json").write_text(
        '{"name": "bundled"}', encoding="utf-8"
    )
    agent_dir = tmp_path / "agents" / "triage"
    agent_dir.mkdir(parents=True)
    grants = [
        ("datastore_table", "ghost", "datastore.table.read"),
        ("datastore_table", "bundled", "datastore.table.read"),
        ("datastore_table", "present", "datastore.table.read"),
        ("function", "nowhere", "function.execute"),
        ("workflow", "${flow}", "workflow.execute"),
    ]
    (agent_dir / "triage.json").write_text(
        json.dumps(
            {
                "name": "triage",
                "permissions": {
                    "grants": [
                        {
                            "resource_type": rtype,
                            "resource_name": name,
                            "permission_ids": [permission],
                        }
                        for rtype, name, permission in grants
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    issues: list = []
    advisories: list[str] = []
    _validate_grant_references(
        tmp_path,
        issues,
        advisories=advisories,
        client=SimpleNamespace(),
        pod_sdk=SimpleNamespace(pod_id="pod_1"),
        known={"datastore_table": {"present"}, "function": set(), "agent": set()},
        valid_folder_keys=set(),
        valid_document_keys=set(),
    )

    errors = [issue.message for issue in issues]
    assert len(errors) == 2, errors
    [table, function] = sorted(errors)
    assert "unknown datastore_table 'ghost'" in table
    assert "install that bundle first" in table
    assert "unknown function 'nowhere'" in function
    assert advisories == []


def _export_fake_client(*, tables, rows_by_table):
    def records_list(pod_id, table, *, limit, offset):
        rows = rows_by_table.get(table, [])
        return {"items": rows[offset : offset + limit], "total": len(rows)}

    return FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "demo-pod"}),
        tables=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": tables},
            get=lambda pod_id, table_name: {
                "name": table_name,
                "primary_key_column": "id",
                "columns": [],
            },
        ),
        records=SimpleNamespace(list=records_list),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        schedules=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(list=lambda pod_id, limit=100: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )


def test_export_pod_bundle_data_tables_seeds_only_named_table(tmp_path: Path):
    client = _export_fake_client(
        tables=[{"name": "leads"}, {"name": "accounts"}],
        rows_by_table={
            "leads": [{"id": "1", "email": "a@x.com"}],
            "accounts": [{"id": "9", "name": "acme"}],
        },
    )

    result = export_pod_bundle(
        client,
        pod_id="pod_123",
        output_dir=tmp_path,
        data_tables={"leads"},
    )

    assert result["ok"] is True
    assert result["data_tables"] == ["leads"]
    root = tmp_path / "demo-pod"
    # Named table seeded; the other (which HAS rows) is left resources-only.
    assert (root / "tables" / "leads" / "data.csv").is_file()
    assert not (root / "tables" / "accounts" / "data.csv").exists()


def test_export_pod_bundle_data_tables_unknown_name_warns(tmp_path: Path):
    client = _export_fake_client(tables=[{"name": "leads"}], rows_by_table={})

    result = export_pod_bundle(
        client,
        pod_id="pod_123",
        output_dir=tmp_path,
        data_tables={"ghost"},
    )

    assert any("ghost" in w and "not a table" in w for w in result["warnings"])


def test_export_table_data_skips_when_over_byte_budget(tmp_path: Path):
    from lemma_cli.cli_app.pod_bundle import (
        _ByteBudget,
        _export_table_data,
        _RowBudget,
    )

    rows = [{"id": str(i), "blob": "x" * 100} for i in range(5)]
    sdk = SimpleNamespace(
        records=SimpleNamespace(
            list=lambda table, *, limit, offset: {
                "items": rows[offset : offset + limit],
                "total": len(rows),
            }
        )
    )
    resource_dir = tmp_path / "tables" / "big"
    resource_dir.mkdir(parents=True)
    warnings: list[str] = []
    # A per-item cap far below the CSV size → the whole table's data is dropped.
    _export_table_data(
        sdk,
        "big",
        resource_dir,
        row_budget=_RowBudget(),
        data_budget=_ByteBudget(per_item=10, total=1_000, warnings=warnings),
        warnings=warnings,
    )
    assert not (resource_dir / "data.csv").exists()
    assert any("tables/big/data.csv" in w and "per-item limit" in w for w in warnings)


# --------------------------------------------------------------------------- #
# grants: zero-access advisory + pinned-account portability
# --------------------------------------------------------------------------- #
def _write_function(root: Path, name: str, payload: dict) -> None:
    resource_dir = root / "functions" / name
    resource_dir.mkdir(parents=True)
    (resource_dir / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_zero_grant_advisory_fires_for_a_newly_created_workload(tmp_path: Path):
    """The failure that started this: a function imports clean with no grants and
    only fails later, at runtime, with MISSING_WORKLOAD_RESOURCE_GRANT."""
    _write_function(tmp_path, "maybe_rewrite_lesson", {"name": "maybe_rewrite_lesson"})
    _write_function(
        tmp_path,
        "request_lesson",
        {"name": "request_lesson", "permissions": {"grants": []}},
    )

    advisories = _collect_grant_advisories(
        tmp_path,
        created_names={
            "functions": {"maybe_rewrite_lesson", "request_lesson"},
            "agents": set(),
        },
    )

    joined = "\n".join(advisories)
    # No permissions block at all...
    assert "maybe_rewrite_lesson" in joined
    assert "declares no 'permissions' block" in joined
    # ...and an explicitly empty one both land, with different wording.
    assert "declares an empty grants list" in joined
    assert "MISSING_WORKLOAD_RESOURCE_GRANT" in joined


def test_zero_grant_advisory_is_quiet_for_an_existing_workload(tmp_path: Path):
    """Upserting a workload whose bundle omits `permissions` leaves its grants
    alone, so there is nothing to warn about."""
    _write_function(tmp_path, "request_lesson", {"name": "request_lesson"})

    assert (
        _collect_grant_advisories(
            tmp_path, created_names={"functions": set(), "agents": set()}
        )
        == []
    )


def test_zero_grant_advisory_is_quiet_when_grants_are_declared(tmp_path: Path):
    _write_function(
        tmp_path,
        "maybe_rewrite_lesson",
        {
            "name": "maybe_rewrite_lesson",
            "permissions": {
                "grants": [
                    {
                        "resource_type": "datastore_table",
                        "resource_name": "lesson_response",
                        "permission_ids": ["datastore.table.read"],
                    }
                ]
            },
        },
    )

    assert (
        _collect_grant_advisories(
            tmp_path,
            created_names={"functions": {"maybe_rewrite_lesson"}, "agents": set()},
        )
        == []
    )


def test_export_leaves_grants_on_accounts_out(tmp_path: Path):
    """A grant on a pod account decides nothing for a workload -- a shared
    account is used through a pod connector -- and an account never leaves its
    organization, so the bundle carries the connector grant and not the other."""
    account_id = "11111111-2222-4333-8444-555555555555"
    agent = {
        "name": "mailer",
        "instruction": "Send mail.",
        "toolsets": ["POD"],
    }
    permissions = {
        "grants": [
            {
                "resource_type": "connector",
                "resource_name": "gmail",
                "permission_ids": ["connector.use"],
            },
            {
                "resource_type": "connector_account",
                "resource_name": account_id,
                "permission_ids": ["connector_account.use"],
            },
        ]
    }
    client = FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "mailpod"}),
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": [{"name": "mailer"}]},
            get=lambda pod_id, name: agent,
            get_permissions=lambda pod_id, name: permissions,
        ),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        schedules=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(list=lambda pod_id, limit=100: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = export_pod_bundle(client, pod_id="pod_1", output_dir=tmp_path)

    bundle = Path(result["path"])
    payload = json.loads((bundle / "agents" / "mailer" / "mailer.json").read_text())
    assert payload["permissions"]["grants"] == [
        {
            "resource_type": "connector",
            "resource_name": "gmail",
            "permission_ids": ["connector.use"],
        }
    ]
    assert account_id not in json.dumps(payload)
    assert result["variables"] == []


def _bare_pod_client():
    """A pod with nothing in it — enough to plan an import against."""
    return FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        schedules=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(list=lambda pod_id, limit=100: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )


def test_scaffolded_pod_dry_run_imports_clean(tmp_path: Path):
    """Everything `lemma pod init` / `lemma <resource> init` writes must survive the
    import's strict unknown-field check — a scaffold that can't import is worse
    than no scaffold."""
    from lemma_cli.cli_app.scaffold import init_pod, init_resource

    init_pod(tmp_path, "demo")
    init_resource("table", "tickets", root=tmp_path)
    init_resource("function", "score_ticket", root=tmp_path)
    init_resource("agent", "triage", root=tmp_path)
    init_resource("workflow", "intake", root=tmp_path)

    result = import_pod_bundle(
        _bare_pod_client(), pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert result["errors"] == []
    assert result["ok"] is True


def test_dry_run_surfaces_the_zero_grant_advisory(tmp_path: Path):
    """End to end: a scaffolded function ships an empty grants list, and the plan
    says so before anything is written."""
    from lemma_cli.cli_app.scaffold import init_pod, init_resource

    init_pod(tmp_path, "demo", with_starter=False)
    init_resource("function", "score_ticket", root=tmp_path)

    result = import_pod_bundle(
        _bare_pod_client(), pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    advisories = "\n".join(result["advisories"])
    assert "score_ticket" in advisories
    assert "NO access" in advisories


def test_import_rejects_an_unrecognized_field_in_a_bundle(tmp_path: Path):
    """In a bundle, an unknown key is always an authoring mistake and nobody is
    watching the output — so it fails the import instead of vanishing."""
    _write_function(
        tmp_path,
        "score_ticket",
        {
            "name": "score_ticket",
            "code": (
                "#input_type_name: In\n"
                "#output_type_name: Out\n"
                "#function_name: score_ticket\n"
            ),
            "descriptoin": "typo",
        },
    )

    client = _bare_pod_client()
    client.functions = SimpleNamespace(
        list=lambda pod_id, limit=1000: {"items": []},
        create=lambda pod_id, payload: pytest.fail(
            "create must not be reached: the unknown field should fail the import first"
        ),
    )

    with pytest.raises(ValueError, match="descriptoin"):
        import_pod_bundle(client, pod_id="pod_1", source_dir=tmp_path)


def _mailer_granted(tmp_path: Path, grant: dict) -> None:
    _write_agent(
        tmp_path,
        "mailer",
        {
            "name": "mailer",
            "instruction": "Send mail.",
            "permissions": {"grants": [grant]},
        },
    )


def test_plan_refuses_a_grant_on_an_account(tmp_path: Path):
    """Left to the apply step it would fail the final permissions pass, after
    every other resource has already been written."""
    _mailer_granted(
        tmp_path,
        {
            "resource_type": "connector_account",
            "resource_name": "11111111-2222-4333-8444-555555555555",
            "permission_ids": ["connector_account.use"],
        },
    )

    result = import_pod_bundle(
        _bare_pod_client(), pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert result["ok"] is False
    assert any("connector:<slug>:use" in error["message"] for error in result["errors"])


def test_plan_flags_a_pod_connector_the_pod_does_not_declare(tmp_path: Path):
    """A connector grant names a pod connector by slug. Bundles do not declare
    connectors yet, so the target pod has to have it before the import."""
    _mailer_granted(
        tmp_path,
        {
            "resource_type": "connector",
            "resource_name": "support-inbox",
            "permission_ids": ["connector.use"],
        },
    )
    client = _bare_pod_client()
    client.connectors = SimpleNamespace(
        pod_connectors=lambda pod_id: {"items": [{"slug": "gmail"}]}
    )

    result = import_pod_bundle(
        client, pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert result["ok"] is False
    assert any("support-inbox" in error["message"] for error in result["errors"])


def test_plan_does_not_block_when_the_connector_check_cannot_run(tmp_path: Path):
    """A validator that can't validate must not invent a finding."""
    _mailer_granted(
        tmp_path,
        {
            "resource_type": "connector",
            "resource_name": "support-inbox",
            "permission_ids": ["connector.use"],
        },
    )

    client = _bare_pod_client()

    def _unreachable(*_args, **_kwargs):
        raise RuntimeError("connection reset")

    client.connectors = SimpleNamespace(pod_connectors=_unreachable)

    result = import_pod_bundle(
        client, pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert result["errors"] == []


# --------------------------------------------------------------------------- #
# dry-run must catch what the real import rejects
# --------------------------------------------------------------------------- #
def test_dry_run_flags_an_unrecognized_field(tmp_path: Path):
    """The apply step already refuses these — but mid-write. A real import created
    eleven resources before dying on the twelfth, and there are no transactions,
    so dry-run is the only safety net there is."""
    _write_agent(tmp_path, "triage", {"name": "triage", "toolsetz": ["POD"]})

    result = import_pod_bundle(
        _bare_pod_client(), pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert result["ok"] is False
    assert any("toolsetz" in error["message"] for error in result["errors"])


def test_dry_run_accepts_server_owned_fields_from_an_older_export(tmp_path: Path):
    """`input_schema` and friends are stripped by the apply step, not authoring
    mistakes — flagging them would fail every bundle exported by an older CLI."""
    _write_function(
        tmp_path,
        "score_ticket",
        {
            "name": "score_ticket",
            "code": (
                "#input_type_name: In\n"
                "#output_type_name: Out\n"
                "#function_name: score_ticket\n"
            ),
            "input_schema": {"type": "object"},
            "output_schema": {"type": "object"},
            "revision_hash": "abc123",
            "status": "READY",
        },
    )

    result = import_pod_bundle(
        _bare_pod_client(), pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert result["errors"] == []


def test_dry_run_flags_a_datastore_schedule_missing_table_name(tmp_path: Path):
    """`schedules init` scaffolds `{"datastore": "<table>"}`; the server wants
    `table_name` and 422s. Dry-run printed a clean plan and the real import died
    on the last of twelve resources."""
    resource_dir = tmp_path / "schedules" / "on-new-ticket"
    resource_dir.mkdir(parents=True)
    (resource_dir / "on-new-ticket.json").write_text(
        json.dumps(
            {
                "name": "on-new-ticket",
                "schedule_type": "DATASTORE",
                "config": {"datastore": "tickets", "operations": ["INSERT"]},
                "workflow_name": "ticket-intake",
            }
        ),
        encoding="utf-8",
    )

    result = import_pod_bundle(
        _bare_pod_client(), pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert result["ok"] is False
    messages = " ".join(error["message"] for error in result["errors"])
    assert "table_name" in messages
    # The offending file is named, so you don't infer it from a progress line.
    assert any("on-new-ticket.json" in error["path"] for error in result["errors"])


def test_dry_run_accepts_a_well_formed_datastore_schedule(tmp_path: Path):
    resource_dir = tmp_path / "schedules" / "on-new-ticket"
    resource_dir.mkdir(parents=True)
    (resource_dir / "on-new-ticket.json").write_text(
        json.dumps(
            {
                "name": "on-new-ticket",
                "schedule_type": "DATASTORE",
                "config": {"table_name": "tickets", "operations": ["INSERT"]},
                "workflow_name": "ticket-intake",
            }
        ),
        encoding="utf-8",
    )

    result = import_pod_bundle(
        _bare_pod_client(), pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert result["errors"] == []


def test_import_warns_when_an_empty_grant_list_revokes_live_access(
    tmp_path: Path, capsys
):
    """`<resource> init` scaffolds an empty grants list, which means "revoke
    everything". Harmless on create; on an upsert it silently disables a working
    workload."""
    _write_agent(
        tmp_path,
        "triage",
        {"name": "triage", "instruction": "Triage.", "permissions": {"grants": []}},
    )
    client = _bare_pod_client()
    client.agents = SimpleNamespace(
        list=lambda pod_id, limit=1000: {"items": [{"name": "triage"}]},
        get=lambda pod_id, name: {"name": name},
        update_graph=lambda pod_id, name, **payload: {"name": name},
        get_permissions=lambda pod_id, name: {
            "grants": [
                {
                    "resource_type": "datastore_table",
                    "resource_name": "tickets",
                    "permission_ids": ["datastore.table.read"],
                }
            ]
        },
        replace_permissions=lambda pod_id, name, payload: {"agent_name": name},
    )

    import_pod_bundle(client, pod_id="pod_1", source_dir=tmp_path)

    # Rich wraps console output, so compare on collapsed whitespace. Import
    # progress and warnings are diagnostics: stderr, not stdout.
    out = " ".join(capsys.readouterr().err.split())
    assert "revoking all 1 existing grant(s)" in out
    assert "Remove the `permissions` key to leave them alone" in out


# --------------------------------------------------------------------------- #
# file round trip: indexing must survive export -> import
# --------------------------------------------------------------------------- #
def test_import_indexes_files_when_the_manifest_says_nothing(tmp_path: Path, capsys):
    """A manifest entry with a null (or absent) `search_enabled` must still index.

    Export used to read the flag off the directory tree, which has no such field,
    so it wrote a null for every file. The importer's `bool(get(k, True))` then
    read that null as False — the default could never fire — and every
    round-tripped document came back unindexed. The copied pod's `files search`
    returned nothing while `doctor` reported ok.
    """
    files_root = tmp_path / "files" / "knowledge"
    files_root.mkdir(parents=True)
    (files_root / ".folder.json").write_text(
        json.dumps({"visibility": "POD"}), encoding="utf-8"
    )
    (files_root / "refund-policy.md").write_text("# Refunds\n", encoding="utf-8")
    (tmp_path / "files" / ".files.json").write_text(
        json.dumps(
            {
                "files": [
                    # As written by the buggy exporter.
                    {
                        "path": "/knowledge/refund-policy.md",
                        "description": None,
                        "visibility": "POD",
                        "search_enabled": None,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    uploads: list = []
    client = _bare_pod_client()
    client.files = SimpleNamespace(
        tree=lambda pod_id, root_path="/", files_per_directory=20: {
            "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
        },
        create_folder=lambda pod_id, path, description=None, visibility=None: {
            "path": path,
            "kind": "FOLDER",
        },
        upload=lambda pod_id, **kwargs: (
            uploads.append(kwargs) or {"path": kwargs.get("name")}
        ),
    )

    import_pod_bundle(client, pod_id="pod_1", source_dir=tmp_path, with_files=True)

    assert len(uploads) == 1
    assert uploads[0]["search_enabled"] is True


def test_import_honours_an_explicit_search_opt_out(tmp_path: Path):
    """`--no-search` at upload time must still round-trip as "don't index"."""
    files_root = tmp_path / "files" / "scratch"
    files_root.mkdir(parents=True)
    (files_root / ".folder.json").write_text(
        json.dumps({"visibility": "POD"}), encoding="utf-8"
    )
    (files_root / "data.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (tmp_path / "files" / ".files.json").write_text(
        json.dumps(
            {
                "files": [
                    {
                        "path": "/scratch/data.csv",
                        "visibility": "POD",
                        "search_enabled": False,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    uploads: list = []
    client = _bare_pod_client()
    client.files = SimpleNamespace(
        tree=lambda pod_id, root_path="/", files_per_directory=20: {
            "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
        },
        create_folder=lambda pod_id, path, description=None, visibility=None: {
            "path": path,
            "kind": "FOLDER",
        },
        upload=lambda pod_id, **kwargs: (
            uploads.append(kwargs) or {"path": kwargs.get("name")}
        ),
    )

    import_pod_bundle(client, pod_id="pod_1", source_dir=tmp_path, with_files=True)

    assert uploads[0]["search_enabled"] is False


def test_export_reads_search_enabled_from_the_file_not_the_tree(tmp_path: Path):
    """The tree has no `search_enabled`, so the exporter must ask the file."""
    tree = {
        "tree": {
            "path": "/",
            "name": "/",
            "kind": "FOLDER",
            "children": [
                {
                    "path": "/knowledge",
                    "name": "knowledge",
                    "kind": "FOLDER",
                    "visibility": "POD",
                    "children": [
                        {
                            "path": "/knowledge/policy.md",
                            "name": "policy.md",
                            "kind": "FILE",
                            "visibility": "POD",
                            "children": [],
                        }
                    ],
                }
            ],
        }
    }
    client = FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "kb"}),
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        schedules=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(list=lambda pod_id, limit=100: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: tree,
            download=lambda pod_id, path: b"# Policy\n",
            get=lambda pod_id, path: {"path": path, "search_enabled": True},
        ),
    )

    result = export_pod_bundle(
        client, pod_id="pod_1", output_dir=tmp_path, file_folders=["/knowledge"]
    )

    manifest = json.loads(
        (Path(result["path"]) / "files" / ".files.json").read_text(encoding="utf-8")
    )
    assert manifest["files"][0]["search_enabled"] is True


def test_with_data_says_when_it_skips_an_existing_table(tmp_path: Path, capsys):
    """`--with-data` seeds new tables only. The natural sequence — import the
    structure, then re-import with data — therefore seeds nothing, and used to
    say nothing, so `select count(*)` came back 0 with no hint why."""
    resource_dir = tmp_path / "tables" / "tickets"
    resource_dir.mkdir(parents=True)
    (resource_dir / "tickets.json").write_text(
        json.dumps({"name": "tickets", "columns": [{"name": "title", "type": "TEXT"}]}),
        encoding="utf-8",
    )
    (resource_dir / "data.csv").write_text("title\nfirst\n", encoding="utf-8")

    client = _bare_pod_client()
    client.tables = SimpleNamespace(
        list=lambda pod_id, limit=1000: {"items": [{"name": "tickets"}]},
        get=lambda pod_id, name: {
            "name": name,
            "columns": [{"name": "title", "type": "TEXT"}],
            "enable_rls": False,
        },
        update=lambda pod_id, name, payload: {"name": name},
        bulk_create=lambda pod_id, name, rows, upsert=False: pytest.fail(
            "must not seed an existing table"
        ),
    )

    result = import_pod_bundle(
        client, pod_id="pod_1", source_dir=tmp_path, with_data=True
    )

    out = " ".join(capsys.readouterr().err.split())
    assert "skipped the data seed" in out
    assert "lemma records import tickets" in out
    assert "data-skipped:tickets" in result["summary"]["tables"]


def test_with_data_is_quiet_when_a_table_has_no_seed_file(tmp_path: Path, capsys):
    resource_dir = tmp_path / "tables" / "tickets"
    resource_dir.mkdir(parents=True)
    (resource_dir / "tickets.json").write_text(
        json.dumps({"name": "tickets", "columns": []}), encoding="utf-8"
    )

    client = _bare_pod_client()
    client.tables = SimpleNamespace(
        list=lambda pod_id, limit=1000: {"items": [{"name": "tickets"}]},
        get=lambda pod_id, name: {"name": name, "columns": [], "enable_rls": False},
        update=lambda pod_id, name, payload: {"name": name},
    )

    import_pod_bundle(client, pod_id="pod_1", source_dir=tmp_path, with_data=True)

    assert "skipped the data seed" not in capsys.readouterr().err


def test_import_pod_bundle_uploads_a_no_build_app_as_source_and_dist(tmp_path: Path):
    """An HTML app's files ARE its source — there is no build step making one
    tree from another, so both archives must be uploaded.

    Sending only the dist left the pod with no source archive, and export falls
    back to writing `dist.zip` when there is none. So `html.html` went in and a
    dist zip came out: the round trip lost the thing the author actually edits.
    """
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}), encoding="utf-8"
    )
    app_dir = tmp_path / "apps" / "landing"
    app_dir.mkdir(parents=True)
    (app_dir / "html.html").write_text("<h1>hello</h1>", encoding="utf-8")
    (app_dir / "landing.json").write_text(
        json.dumps({"name": "landing", "description": "app"}), encoding="utf-8"
    )

    uploads: list[dict[str, object]] = []

    client = FakeClient(
        pods=SimpleNamespace(
            update=lambda pod_id, request: {"id": pod_id, **_plain(request)}
        ),
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, payload: {"name": _plain(payload)["name"]},
            upload_bundle=lambda pod_id, app_name, **kwargs: (
                uploads.append({"app_name": app_name, **kwargs}) or {"ok": True}
            ),
        ),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    from lemma_cli.cli_app import pod_bundle

    original_build = pod_bundle._build_app_bundle
    pod_bundle._build_app_bundle = lambda resource_dir, stream_output: (
        resource_dir / "dist.zip"
    )
    try:
        import_pod_bundle(client, pod_id="pod_123", source_dir=tmp_path)
    finally:
        pod_bundle._build_app_bundle = original_build

    assert len(uploads) == 1, uploads
    upload = uploads[0]
    assert upload["dist_archive"] == app_dir / "dist.zip"
    # The regression: this key used to be absent entirely.
    assert upload["source_archive"] == upload["dist_archive"]


def test_download_app_assets_writes_html_html_for_a_single_file_app(tmp_path: Path):
    """A no-build app comes back as the one file the author edits.

    A single-`index.html` source archive IS an `html.html` app: writing it to
    `source/index.html` is the form the round trip used to produce and the
    importer used to reject.
    """
    resource_dir = tmp_path / "apps" / "support_app"
    resource_dir.mkdir(parents=True)

    source_zip = BytesIO()
    with ZipFile(source_zip, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("index.html", "<h1>hello</h1>")

    client = FakeClient(
        apps=SimpleNamespace(
            download_source_archive=lambda pod_id, app_name: source_zip.getvalue(),
            download_dist_archive=lambda pod_id, app_name: b"pretend-dist",
        )
    )

    from lemma_cli.cli_app.pod_bundle import _ByteBudget, _download_app_assets

    _download_app_assets(
        client,
        "pod_123",
        "support_app",
        resource_dir,
        app_budget=_ByteBudget(per_item=10_000_000, total=20_000_000, warnings=[]),
    )

    assert (resource_dir / "html.html").read_text(encoding="utf-8") == "<h1>hello</h1>"
    assert not (resource_dir / "source").exists()
    assert not (resource_dir / "dist.zip").exists()


def test_import_pod_bundle_accepts_a_no_build_app_source_dir(tmp_path: Path):
    """`source/index.html` with no `package.json` is the documented no-build
    form, and the deploy path already accepts it. Validation used to demand a
    `package.json` there, so an exported bundle could not be re-imported."""
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "demo", "format_version": 1}), encoding="utf-8"
    )
    app_dir = tmp_path / "apps" / "support_app"
    source_dir = app_dir / "source"
    source_dir.mkdir(parents=True)
    (source_dir / "index.html").write_text("<h1>hello</h1>", encoding="utf-8")
    (app_dir / "support_app.json").write_text(
        json.dumps({"name": "support_app", "description": "app"}),
        encoding="utf-8",
    )

    client = _bare_pod_client()

    result = import_pod_bundle(
        client, pod_id="pod_123", source_dir=tmp_path, dry_run=True
    )

    assert result["errors"] == []
    assert result["ok"] is True
    assert result["summary"]["apps"] == ["created:support_app"]


def test_exported_no_build_app_re_imports(tmp_path: Path):
    """The round trip, end to end: export a no-build HTML app, then plan an
    import of exactly what export wrote.

    Export used to write `source/index.html` and the importer used to demand
    `source/package.json` there, so no exported bundle carrying an HTML app
    could ever be re-imported.
    """
    source_zip = BytesIO()
    with ZipFile(source_zip, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("index.html", "<h1>hello</h1>")

    exporter = FakeClient(
        pods=SimpleNamespace(get=lambda pod_id: {"id": pod_id, "name": "demo-pod"}),
        apps=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": [{"name": "support_app"}]},
            get=lambda pod_id, app_name: {
                "name": app_name,
                "description": "app",
                "public_slug": "support-app",
            },
            download_source_archive=lambda pod_id, app_name: source_zip.getvalue(),
            download_dist_archive=lambda pod_id, app_name: b"",
        ),
    )

    export_pod_bundle(
        exporter,
        pod_id="pod_123",
        output_dir=tmp_path,
        exclude={
            "tables",
            "functions",
            "agents",
            "workflows",
            "schedules",
            "surfaces",
            "files",
        },
    )

    bundle_root = tmp_path / "demo-pod"
    assert (bundle_root / "apps" / "support_app" / "html.html").exists()

    result = import_pod_bundle(
        _bare_pod_client(), pod_id="pod_456", source_dir=bundle_root, dry_run=True
    )

    assert result["errors"] == []
    assert result["ok"] is True
    assert result["summary"]["apps"] == ["created:support_app"]


def test_variable_applier_falls_back_to_a_free_variables_default(tmp_path: Path):
    """An app slug variable carries the slug it was exported with as its
    default; the server's import reads it, and so does this one, rather than
    dropping the slug and naming the app after itself."""
    from lemma_cli.cli_app.pod_bundle import _build_variable_applier

    (tmp_path / "pod.json").write_text(
        json.dumps(
            {
                "name": "demo",
                "variables": {
                    "meetings_slug": {"type": "app_slug", "default": "meetings"}
                },
            }
        ),
        encoding="utf-8",
    )

    def applier(overrides):
        return _build_variable_applier(
            client=None,
            pod_sdk=None,
            source_dir=tmp_path,
            var_overrides=overrides,
            member_override=None,
        )

    assert applier(None)({"public_slug": "${meetings_slug}"}) == {
        "public_slug": "meetings"
    }
    assert applier({"meetings_slug": "mine"})({"public_slug": "${meetings_slug}"}) == {
        "public_slug": "mine"
    }


def test_one_part_imported_alone_reads_its_bundles_variables_and_connectors(
    tmp_path: Path,
):
    """Importing `functions/due` on its own: its `${var}`s are declared in the
    bundle's pod.json, and its grant names a connector the bundle declares.
    Nothing that acts on the whole pod -- its name, what it owns, the app it
    opens on -- comes along."""
    from lemma_cli.cli_app.pod_bundle import _prepared_import_source

    bundle = tmp_path / "meetings"
    (bundle / "connectors" / "meet").mkdir(parents=True)
    (bundle / "connectors" / "meet" / "meet.json").write_text(
        json.dumps({"connector": "googlemeet", "mode": "PER_MEMBER"}), encoding="utf-8"
    )
    (bundle / "connectors" / "crm").mkdir(parents=True)
    (bundle / "connectors" / "crm" / "crm.json").write_text(
        json.dumps({"connector": "hubspot", "mode": "PER_MEMBER"}), encoding="utf-8"
    )
    function_dir = bundle / "functions" / "due"
    function_dir.mkdir(parents=True)
    (function_dir / "due.json").write_text(
        json.dumps(
            {
                "name": "due",
                "permissions": {
                    "grants": [
                        {
                            "resource_type": "connector",
                            "resource_name": "meet",
                            "permission_ids": ["connector.use"],
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    variables = {"meetings_slug": {"type": "app_slug", "default": "meetings"}}
    (bundle / "pod.json").write_text(
        json.dumps(
            {
                "format_version": 4,
                "name": "Meetings",
                "home_app": "meetings",
                "outcome": {"sentence": "Every meeting prepared", "kind": "rate"},
                "variables": variables,
            }
        ),
        encoding="utf-8",
    )

    with _prepared_import_source(function_dir) as root:
        assert json.loads((root / "pod.json").read_text()) == {
            "format_version": 4,
            "variables": variables,
        }
        assert (root / "functions" / "due" / "due.json").is_file()
        assert sorted(p.name for p in (root / "connectors").iterdir()) == ["meet"]


def test_an_existing_choice_column_gains_the_bundles_new_options(
    tmp_path: Path, capsys
):
    """ "updated" used to be said with the new options never added: the column
    diff did not look at a choice column's options at all."""
    resource_dir = tmp_path / "tables" / "deals"
    resource_dir.mkdir(parents=True)
    (resource_dir / "deals.json").write_text(
        json.dumps(
            {
                "name": "deals",
                "columns": [
                    {
                        "name": "stage",
                        "type": "ENUM",
                        "options": ["lead", "qualified", "won"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    widened: list[tuple[str, str, dict]] = []

    client = _bare_pod_client()
    client.tables = SimpleNamespace(
        list=lambda pod_id, limit=1000: {"items": [{"name": "deals"}]},
        get=lambda pod_id, name: {
            "name": name,
            "columns": [
                {"name": "stage", "type": "ENUM", "options": ["lead", "won", "lost"]}
            ],
            "enable_rls": False,
        },
        update=lambda pod_id, name, payload: {"name": name},
        update_column=lambda pod_id, table, column, request: widened.append(
            (table, column, _plain(request))
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_1", source_dir=tmp_path)

    assert widened == [
        ("deals", "stage", {"options": ["lead", "won", "lost", "qualified"]})
    ]
    assert "options:deals.stage" in result["summary"]["tables"]
    out = " ".join(capsys.readouterr().err.split())
    assert "kept option(s) lost" in out


def test_a_foreign_key_the_bundle_no_longer_declares_is_dropped(tmp_path: Path):
    resource_dir = tmp_path / "tables" / "deals"
    resource_dir.mkdir(parents=True)
    (resource_dir / "deals.json").write_text(
        json.dumps(
            {"name": "deals", "columns": [{"name": "customer_id", "type": "UUID"}]}
        ),
        encoding="utf-8",
    )
    changed: list[tuple[str, str, dict]] = []

    client = _bare_pod_client()
    client.tables = SimpleNamespace(
        list=lambda pod_id, limit=1000: {"items": [{"name": "deals"}]},
        get=lambda pod_id, name: {
            "name": name,
            "columns": [
                {
                    "name": "customer_id",
                    "type": "UUID",
                    "foreign_key": {"references": "customers.id"},
                }
            ],
            "enable_rls": False,
        },
        update=lambda pod_id, name, payload: {"name": name},
        update_column=lambda pod_id, table, column, request: changed.append(
            (table, column, _plain(request))
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_1", source_dir=tmp_path)

    assert changed == [("deals", "customer_id", {"drop_foreign_key": True})]
    assert "foreign-key-dropped:deals.customer_id" in result["summary"]["tables"]


def test_an_sdk_that_cannot_change_a_column_is_refused_at_the_plan(
    tmp_path: Path,
):
    """An older lemma-sdk has no column update: the import used to fail at
    that column, after the pod and its connectors and the table's other
    changes had been written. The plan says so, dry run or not."""
    resource_dir = tmp_path / "tables" / "deals"
    resource_dir.mkdir(parents=True)
    (resource_dir / "deals.json").write_text(
        json.dumps(
            {
                "name": "deals",
                "columns": [
                    {"name": "stage", "type": "ENUM", "options": ["lead", "won"]},
                    {"name": "note", "type": "TEXT"},
                ],
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "pod.json").write_text(json.dumps({"name": "Deals"}), encoding="utf-8")
    writes: list[str] = []

    client = _bare_pod_client()
    client.tables = SimpleNamespace(  # no update_column: an older SDK
        list=lambda pod_id, limit=1000: {"items": [{"name": "deals"}]},
        get=lambda pod_id, name: {
            "name": name,
            "columns": [{"name": "stage", "type": "ENUM", "options": ["lead"]}],
            "enable_rls": False,
        },
        update=lambda pod_id, name, payload: writes.append("table"),
        add_column=lambda pod_id, name, request: writes.append("column"),
    )
    client.pods = SimpleNamespace(
        get=lambda pod_id: {"id": pod_id, "config": {}},
        update=lambda pod_id, request: writes.append("pod"),
    )

    planned = import_pod_bundle(
        client, pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )
    assert planned["ok"] is False
    assert "deals.stage" in planned["errors"][0]["message"]

    with pytest.raises(ValueError, match=r"deals\.stage"):
        import_pod_bundle(
            client, pod_id="pod_1", source_dir=tmp_path, set_pod_meta=True
        )
    assert writes == []


def test_an_unreadable_table_manifest_is_an_issue_not_a_crash_on_an_older_sdk(
    tmp_path: Path,
):
    """The SDK check reads existing tables' manifests again; one that does not
    load is left to the manifest pass, which says so."""
    resource_dir = tmp_path / "tables" / "deals"
    resource_dir.mkdir(parents=True)
    (resource_dir / "deals.json").write_text("{not json", encoding="utf-8")

    client = _bare_pod_client()
    client.tables = SimpleNamespace(  # no update_column: an older SDK
        list=lambda pod_id, limit=1000: {"items": [{"name": "deals"}]},
        get=lambda pod_id, name: {"name": name, "columns": []},
    )

    planned = import_pod_bundle(
        client, pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert planned["ok"] is False
    assert any("deals" in error["path"] for error in planned["errors"])


def test_two_schedules_on_one_global_workflow_stop_the_import_before_writing(
    tmp_path: Path,
):
    """The second schedule used to be refused at its create, after the
    workflow and the first schedule had been written."""
    (tmp_path / "pod.json").write_text(
        json.dumps({"name": "tasks", "format_version": 3}), encoding="utf-8"
    )
    workflow_dir = tmp_path / "workflows" / "triage"
    workflow_dir.mkdir(parents=True)
    (workflow_dir / "triage.json").write_text(
        json.dumps({"name": "triage", "start": {"type": "MANUAL"}}), encoding="utf-8"
    )
    for name in ("on_ticket", "every_morning"):
        schedule_dir = tmp_path / "schedules" / name
        schedule_dir.mkdir(parents=True)
        (schedule_dir / f"{name}.json").write_text(
            json.dumps(
                {
                    "name": name,
                    "schedule_type": "TIME",
                    "config": {"cron": "0 9 * * *"},
                    "workflow_name": "triage",
                }
            ),
            encoding="utf-8",
        )
    client = _bare_pod_client()

    with pytest.raises(ValueError, match="workflow 'triage'"):
        import_pod_bundle(client, pod_id="pod_1", source_dir=tmp_path)


def test_import_creates_a_pod_machine_before_the_agent_that_runs_on_it(
    tmp_path: Path,
):
    root = tmp_path / "bundle"
    (root / "machines" / "builder").mkdir(parents=True)
    (root / "agents" / "coder").mkdir(parents=True)
    (root / "pod.json").write_text(json.dumps({"name": "dev"}), encoding="utf-8")
    (root / "machines" / "builder" / "builder.json").write_text(
        json.dumps(
            {
                "name": "builder",
                "template": "workspace-docker",
                "size": "4x8",
                "run_slots": 2,
            }
        ),
        encoding="utf-8",
    )
    (root / "agents" / "coder" / "coder.json").write_text(
        json.dumps(
            {"name": "coder", "instruction": "Write code.", "machine": "pod:builder"}
        ),
        encoding="utf-8",
    )
    calls: list[tuple[str, object]] = []

    class Machines(_NoPodMachines):
        def list(self, pod_id=None):
            return {"machines": []}

        def create(self, name, **kwargs):
            calls.append(("machine", {"name": name, **kwargs}))
            return {"name": name}

    client = FakeClient(
        machines=Machines(),
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, payload: (
                calls.append(("agent", _plain(payload))) or {"name": "coder"}
            ),
        ),
        workflows=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=root)

    assert result["ok"] is True, result
    assert result["summary"]["machines"] == ["created:builder"]
    assert [kind for kind, _ in calls] == ["machine", "agent"]
    assert calls[0][1] == {
        "name": "builder",
        "pod_id": "pod_123",
        "template": "workspace-docker",
        "size": "4x8",
        "run_slots": 2,
        "display_name": None,
    }
    assert calls[1][1]["machine"] == "pod:builder"


def test_a_bundled_machine_without_a_template_fails_the_plan(tmp_path: Path):
    root = tmp_path / "bundle"
    (root / "machines" / "builder").mkdir(parents=True)
    (root / "pod.json").write_text(json.dumps({"name": "dev"}), encoding="utf-8")
    (root / "machines" / "builder" / "builder.json").write_text(
        json.dumps({"name": "builder", "visibility": "pod"}), encoding="utf-8"
    )
    client = FakeClient(
        tables=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        functions=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        agents=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )

    result = import_pod_bundle(client, pod_id="pod_123", source_dir=root, dry_run=True)

    assert result["ok"] is False
    assert any("template" in error["message"] for error in result["errors"])


def test_a_table_whose_only_difference_is_kept_options_says_so(tmp_path: Path):
    """The bundle dropped an option; the import kept it (rows may hold it). That
    is not an update, and the summary used to say `updated:` all the same."""
    (tmp_path / "pod.json").write_text(json.dumps({"name": "Deals"}), "utf-8")
    resource_dir = tmp_path / "tables" / "deals"
    resource_dir.mkdir(parents=True)
    (resource_dir / "deals.json").write_text(
        json.dumps(
            {
                "name": "deals",
                "columns": [{"name": "stage", "type": "ENUM", "options": ["lead"]}],
            }
        ),
        encoding="utf-8",
    )
    client = _bare_pod_client()
    client.tables = SimpleNamespace(
        list=lambda pod_id, limit=1000: {"items": [{"name": "deals"}]},
        get=lambda pod_id, name: {
            "name": name,
            "columns": [{"name": "stage", "type": "ENUM", "options": ["lead", "lost"]}],
            "config": {},
            "enable_rls": False,
        },
        update=lambda pod_id, name, payload: {"name": name},
    )

    result = import_pod_bundle(client, pod_id="pod_1", source_dir=tmp_path)

    assert result["summary"]["tables"] == ["options-kept:deals.stage (lost)"]
    assert result["bundle_key"] == "deals"
    assert result["parts"] == [
        {"kind": "TABLE", "name": "deals", "origin": "adopted", "resource_id": None}
    ]


def _function_bundle(root: Path, code: str) -> None:
    (root / "pod.json").write_text(json.dumps({"name": "Ops"}), "utf-8")
    function_dir = root / "functions" / "triage"
    function_dir.mkdir(parents=True)
    (function_dir / "code.py").write_text(code, encoding="utf-8")
    (function_dir / "triage.json").write_text(
        json.dumps({"name": "triage", "code": {"$file": "code.py"}}),
        encoding="utf-8",
    )


_TRIAGE = (
    "#input_type_name: In\n#output_type_name: Out\n#function_name: triage\n\n"
    "from pydantic import BaseModel\n\nclass In(BaseModel):\n    pass\n\n"
    "class Out(BaseModel):\n    pass\n"
)


def _function_pod(live_code: str, sent: list[dict], **live_fields):
    client = _bare_pod_client()
    live = {
        "id": "fn-1",
        "name": "triage",
        "code": live_code,
        "revision_hash": "h1",
        **live_fields,
    }

    def update_graph(pod_id, name, **payload):
        sent.append(payload)
        return {**live, **payload, "revision_hash": "h2"}

    client.functions = SimpleNamespace(
        list=lambda pod_id, limit=1000: {"items": [{"name": "triage"}]},
        get=lambda pod_id, name: dict(live),
        update_graph=update_graph,
        revisions=lambda pod_id, name, limit=50: {
            "items": [
                {"revision_hash": "h2", "revision_number": 7, "is_live": True},
                {"revision_hash": "h1", "revision_number": 6, "is_live": False},
            ]
        },
    )
    return client


def test_a_function_whose_code_changed_reports_its_new_revision(tmp_path: Path):
    _function_bundle(tmp_path, _TRIAGE)
    sent: list[dict] = []

    result = import_pod_bundle(
        _function_pod("old code", sent), pod_id="pod_1", source_dir=tmp_path
    )

    assert result["summary"]["functions"] == ["updated:triage (r7)"]
    # Made against the revision read: a save in between is a 409, not lost.
    assert sent == [{"code": _TRIAGE, "expected_revision_hash": "h1"}]
    # The pod's own function, rewritten, is still not the bundle's to delete.
    assert result["parts"] == [
        {
            "kind": "FUNCTION",
            "name": "triage",
            "origin": "adopted",
            "resource_id": "fn-1",
        }
    ]


def test_a_function_config_tuned_in_the_pod_is_named_before_it_is_overwritten(
    tmp_path: Path, capsys
):
    _function_bundle(tmp_path, _TRIAGE)
    manifest = tmp_path / "functions" / "triage" / "triage.json"
    manifest.write_text(
        json.dumps(
            {"name": "triage", "code": {"$file": "code.py"}, "config": {"limit": 5}}
        ),
        encoding="utf-8",
    )
    sent: list[dict] = []

    import_pod_bundle(
        _function_pod(_TRIAGE, sent, config={"limit": 50}),
        pod_id="pod_1",
        source_dir=tmp_path,
    )

    assert sent == [{"config": {"limit": 5}, "expected_revision_hash": "h1"}]
    assert "config in the pod that differs" in _console_text(capsys)


def test_a_function_already_at_the_bundles_code_is_unchanged(tmp_path: Path):
    _function_bundle(tmp_path, _TRIAGE)
    sent: list[dict] = []

    result = import_pod_bundle(
        _function_pod(_TRIAGE, sent), pod_id="pod_1", source_dir=tmp_path
    )

    assert result["summary"]["functions"] == ["unchanged:triage"]
    assert sent == [], "identical code is not rebuilt"
    assert result["parts"][0]["origin"] == "adopted"


def test_inline_code_beside_a_code_py_is_refused(tmp_path: Path):
    """Only the inline string was read, so the code.py an author edited was
    dead and the import deployed the old code."""
    function_dir = tmp_path / "functions" / "triage"
    function_dir.mkdir(parents=True)
    (function_dir / "code.py").write_text(_TRIAGE, encoding="utf-8")
    (function_dir / "triage.json").write_text(
        json.dumps({"name": "triage", "code": "print('stale')"}), encoding="utf-8"
    )

    result = import_pod_bundle(
        _bare_pod_client(), pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert result["ok"] is False
    messages = " ".join(error["message"] for error in result["errors"])
    assert 'inline "code" and code.py' in messages


def test_the_import_plan_names_a_table_the_code_uses_without_a_grant(
    tmp_path: Path,
):
    function_dir = tmp_path / "functions" / "triage"
    function_dir.mkdir(parents=True)
    (function_dir / "code.py").write_text(
        _TRIAGE + "\ndef run(pod):\n    return pod.table('tickets').list()\n",
        encoding="utf-8",
    )
    (function_dir / "triage.json").write_text(
        json.dumps(
            {
                "name": "triage",
                "code": {"$file": "code.py"},
                "permissions": {"grants": []},
            }
        ),
        encoding="utf-8",
    )

    result = import_pod_bundle(
        _bare_pod_client(), pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    found = [a for a in result["advisories"] if "'tickets'" in a]
    assert len(found) == 1
    assert f"lemma functions grant --root {tmp_path} triage tickets:read" in found[0]
