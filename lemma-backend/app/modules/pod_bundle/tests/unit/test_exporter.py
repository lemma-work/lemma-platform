"""Exporter assembly against faked services.

Exercises the real ``BundleExporter.export`` orchestration + packing while
stubbing the DB/service wiring: the lazily-imported service builders and the
per-module response-dict adapters are monkeypatched so the test runs with no
database, and asserts the produced archive (via ``lemma_pod_bundle`` extract) has
the expected layout, resource files, and portable-variable handling.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from lemma_pod_bundle import extract_bundle

import app.modules.pod_bundle.infrastructure.exporter as exporter_mod
from app.modules.agent.contracts import AgentKind
from app.modules.pod_bundle.infrastructure.bundle_contents import (
    archived_resource_count,
    resource_count,
)
from app.modules.pod_bundle.infrastructure.bundle_identity import read_bundle_id
from app.modules.pod_bundle.infrastructure.exporter import BundleExporter
from app.modules.pod_bundle.infrastructure.exporter_surfaces import export_surfaces


# --- fakes -------------------------------------------------------------------


@dataclass
class _Named:
    name: str
    id: Any = field(default_factory=uuid4)
    data: dict[str, Any] | None = None
    # Export filters the pod's own assistant out by kind, so the stand-in
    # carries one. Defaulting to USER keeps every existing case exporting.
    kind: AgentKind = AgentKind.USER
    #: An agent's `machine:` ref, when the case pins it to one.
    machine: str | None = None
    #: A table's columns; the export reads them to decide what seeds keep.
    columns: list[Any] = field(default_factory=list)


_DATASTORE = "app.modules.datastore.contracts.provisioning"
_CONNECTORS = "app.modules.connectors.contracts.bundles"

#: Ids the export must leave behind; their values are arbitrary.
_INBOX_INSTALL, _CRM_INSTALL, _SHARED_POD_ACCOUNT = (str(uuid4()) for _ in range(3))

#: The pod's connectors as `GET /pods/{pod}/connectors` returns them: one that
#: runs as a colleague's shared account, one per member.
_POD_CONNECTORS = [
    {
        "slug": "support-inbox",
        "auth_config_id": _INBOX_INSTALL,
        "installation_name": "gmail-acme",
        "connector_id": "gmail",
        "mode": "SHARED",
        "shared_pod_account_id": _SHARED_POD_ACCOUNT,
        "shared_account": {"email": "support@acme.example"},
        "required": False,
        "purpose": "The team mailbox.",
        "visibility": "POD",
        "status": "READY",
    },
    {
        "slug": "crm",
        "auth_config_id": _CRM_INSTALL,
        "connector_id": "hubspot",
        "mode": "PER_MEMBER",
        "required": True,
        "purpose": None,
        "visibility": "POD",
        "status": "READY",
    },
]
_SURFACES = "app.modules.agent_surfaces.contracts.provisioning"


class _FakeTableOperations:
    """The three table operations the exporter names, over a fixed set of tables.

    Nothing here knows that rows are addressed through a ``TableContext`` built
    from a schema name — which is what the datastore contract is for, and what
    the service-shaped double this replaced had to reproduce.
    """

    def __init__(self, tables, rows_by_table):
        self._tables = tables
        self._rows = rows_by_table

    async def list_table_names(self, uow, *, pod_id, ctx):
        return [str(table.name) for table in self._tables]

    async def get_table(self, uow, *, pod_id, name, ctx):
        return next((t for t in self._tables if t.name == name), None)

    async def read_table_rows(self, uow, *, pod_id, table, user_id, limit, offset):
        rows = self._rows.get(table.name, [])
        return list(rows[offset : offset + limit]), len(rows)


@dataclass
class _FakeFileEntity:
    path: str
    name: str
    kind: str  # "FOLDER" | "FILE"
    visibility: str = "POD"
    description: str | None = None
    size_bytes: int = 0
    search_enabled: bool = True

    @property
    def is_folder(self) -> bool:
        return self.kind == "FOLDER"

    @property
    def is_file(self) -> bool:
        return self.kind == "FILE"


class _FakeFileOperations:
    """Serves a fixed file tree (by directory) + file bytes for the with_files
    export path."""

    def __init__(
        self, by_dir: dict[str, list[_FakeFileEntity]], contents: dict[str, bytes]
    ):
        self._by_dir = by_dir
        self._contents = contents

    async def list_files(self, uow, *, pod_id, ctx, directory_path, limit, cursor):
        return list(self._by_dir.get(directory_path, [])), None

    async def download_file(self, uow, *, pod_id, path, ctx):
        return self._contents.get(path, b"")


def _patch_file_operations(monkeypatch, by_dir, contents) -> _FakeFileOperations:
    """Bind the two datastore file operations the file export names."""
    double = _FakeFileOperations(by_dir, contents)
    monkeypatch.setattr(f"{_DATASTORE}.list_files", double.list_files)
    monkeypatch.setattr(f"{_DATASTORE}.download_file", double.download_file)
    return double


_FUNCTIONS = "app.modules.function.contracts.provisioning"
_AGENTS = "app.modules.agent.contracts.provisioning"
_WORKFLOWS = "app.modules.workflow.contracts.provisioning"
_SCHEDULES = "app.modules.schedule.contracts.provisioning"
_APPS = "app.modules.apps.contracts.provisioning"
_MACHINES = "app.modules.workspace.contracts.pod_machines"


class _FakeNamedResource:
    """`list_<kind>_names` + `require_<kind>` over a fixed set of resources."""

    def __init__(self, items):
        self._items = items

    async def list_names(self, uow, *, pod_id, user_id, ctx):
        return [str(item.name) for item in self._items]

    async def require(self, uow, *, pod_id, name, user_id, ctx):
        return next(item for item in self._items if item.name == name)


async def _no_names(uow, *, pod_id, user_id=None, ctx=None):
    return []


async def _no_schedules(uow, *, pod_id, ctx=None):
    return []


async def _no_machines(uow, *, pod_id):
    return []


def _listing(items):
    """`list_agents` publishes entities, not names: the caller needs `kind`."""

    async def _list(uow, *, pod_id, user_id, ctx):
        return list(items)

    return _list


class _FakeAppOperations:
    """The app operations the exporter names, including the archive pair.

    A source or dist archive is either resolvable or absent; the double raises
    ``AppNotFoundError`` for absent exactly as the operation does.
    """

    def __init__(self, apps, *, source: bytes | None = None, dist: bytes | None = None):
        self._apps = apps
        self._source = source
        self._dist = dist

    async def list_app_names(self, uow, *, pod_id, user_id, ctx):
        return [str(app.name) for app in self._apps]

    async def require_app(self, uow, *, pod_id, name, user_id, ctx):
        return next(app for app in self._apps if app.name == name)

    async def resolve_app_source_archive(self, uow, *, pod_id, name, user_id, ctx):
        return self._resolve(self._source, name, "source/archive.zip")

    async def resolve_app_dist_archive(self, uow, *, pod_id, name, user_id, ctx):
        return self._resolve(self._dist, name, "releases/v1/dist/archive.zip")

    def _resolve(self, archive, name, path):
        from app.modules.apps.domain.errors import AppNotFoundError

        if archive is None:
            raise AppNotFoundError(f"no archive for {name}")
        return next(app for app in self._apps if app.name == name).id, path

    async def read_app_archive(self, uow, *, app_id, archive_path):
        return self._source if "source" in archive_path else self._dist

    def patch(self, monkeypatch) -> "_FakeAppOperations":
        for name in (
            "list_app_names",
            "require_app",
            "resolve_app_source_archive",
            "resolve_app_dist_archive",
            "read_app_archive",
        ):
            monkeypatch.setattr(f"{_APPS}.{name}", getattr(self, name))
        return self


def _zip_bytes(files: dict[str, str]) -> bytes:
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


@pytest.fixture
def patched_exporter(monkeypatch):
    """Patch the exporter's lazily-imported service builders + response adapters
    so ``export`` runs with fakes and no DB."""
    tables = [_Named("leads"), _Named("accounts")]
    functions = [_Named("enrich")]
    agents = [_Named("assistant")]
    rows_by_table = {
        "leads": [{"id": "1", "email": "a@x.com"}, {"id": "2", "email": "b@x.com"}]
    }

    # Every provider module's operations, bound where the exporter reads them.
    datastore = _FakeTableOperations(tables, rows_by_table)
    monkeypatch.setattr(f"{_DATASTORE}.list_table_names", datastore.list_table_names)
    monkeypatch.setattr(f"{_DATASTORE}.get_table", datastore.get_table)
    monkeypatch.setattr(f"{_DATASTORE}.read_table_rows", datastore.read_table_rows)

    function_ops = _FakeNamedResource(functions)
    monkeypatch.setattr(f"{_FUNCTIONS}.list_function_names", function_ops.list_names)
    monkeypatch.setattr(f"{_FUNCTIONS}.require_function", function_ops.require)

    agent_ops = _FakeNamedResource(agents)
    monkeypatch.setattr(f"{_AGENTS}.list_agents", _listing(agents))
    monkeypatch.setattr(f"{_AGENTS}.require_agent", agent_ops.require)

    async def _pod_connectors(uow, ctx, *, pod_id):
        del uow, ctx, pod_id
        return [dict(item) for item in _POD_CONNECTORS]

    monkeypatch.setattr(f"{_CONNECTORS}.exported_pod_connectors", _pod_connectors)
    monkeypatch.setattr(f"{_WORKFLOWS}.list_workflow_names", _no_names)
    monkeypatch.setattr(f"{_SCHEDULES}.list_schedules", _no_schedules)
    monkeypatch.setattr(f"{_MACHINES}.list_pod_machines", _no_machines)
    _FakeAppOperations([]).patch(monkeypatch)

    # Pod fetch: PodRepository(uow).get(pod_id) -> object with name.
    class _FakePodRepo:
        def __init__(self, uow):
            pass

        async def get(self, pod_id):
            return _Named("My CRM Pod")

    monkeypatch.setattr(
        "app.modules.pod.infrastructure.pod_repositories.PodRepository", _FakePodRepo
    )

    # Response-dict adapters: bypass pydantic response schemas, return the shape
    # the normalizers consume.
    monkeypatch.setattr(
        exporter_mod,
        "_pod_response_dict",
        lambda pod: {"name": pod.name, "description": None, "icon_url": None},
    )
    monkeypatch.setattr(
        exporter_mod,
        "_table_response_dict",
        lambda table: {
            "name": table.name,
            "columns": [
                {"name": "id", "type": "TEXT"},
                {"name": "email", "type": "TEXT"},
            ],
            "config": None,
            "enable_rls": True,
            "primary_key_column": "id",
            "visibility": "POD",
        },
    )
    monkeypatch.setattr(
        exporter_mod,
        "_function_response_dict",
        lambda function: {
            "name": function.name,
            "description": "enrich fn",
            "code": "# code\nprint('hi')\n",
        },
    )
    monkeypatch.setattr(
        exporter_mod,
        "_agent_response_dict",
        lambda agent: {
            "name": agent.name,
            "description": "an agent",
            "instruction": "You are helpful.",
            **({"machine": agent.machine} if agent.machine else {}),
        },
    )
    return BundleExporter()


# --- tests -------------------------------------------------------------------


async def _run_export(
    patched_exporter, *, include=None, data_tables=None, file_folders=None
):
    progress: list[tuple[int, int]] = []
    warnings_holder: list[list[str]] = []

    async def on_progress(done, total):
        progress.append((done, total))

    filename, zip_bytes, warnings = await patched_exporter.export(
        pod_id=uuid4(),
        user_id=uuid4(),
        data_tables=data_tables,
        file_folders=file_folders,
        include=include,
        ctx=object(),
        uow=object(),
        on_progress=on_progress,
    )
    warnings_holder.append(warnings)
    _run_export.last_warnings = warnings  # type: ignore[attr-defined]
    return filename, zip_bytes, progress


async def test_export_produces_expected_layout(patched_exporter, tmp_path):
    filename, zip_bytes, progress = await _run_export(
        patched_exporter, data_tables=["leads", "accounts"]
    )

    assert filename == "my-crm-pod.zip"
    root = extract_bundle(zip_bytes, tmp_path / "out")

    pod = json.loads((root / "pod.json").read_text())
    assert pod["name"] == "My CRM Pod"
    assert pod["format_version"] == 4

    # Tables present with normalized payloads.
    assert (root / "tables" / "leads" / "leads.json").is_file()
    assert (root / "tables" / "accounts" / "accounts.json").is_file()
    leads = json.loads((root / "tables" / "leads" / "leads.json").read_text())
    assert leads["name"] == "leads"
    assert leads["primary_key_column"] == "id"

    # Function code extracted to a sidecar with a $file ref.
    fn = json.loads((root / "functions" / "enrich" / "enrich.json").read_text())
    assert fn["code"] == {"$file": "code.py"}
    assert (
        root / "functions" / "enrich" / "code.py"
    ).read_text() == "# code\nprint('hi')\n"

    # Agent instruction extracted.
    agent = json.loads((root / "agents" / "assistant" / "assistant.json").read_text())
    assert agent["instruction"] == {"$file": "instruction.md"}
    assert (
        root / "agents" / "assistant" / "instruction.md"
    ).read_text() == "You are helpful."

    # Progress advanced to completion.
    assert progress[-1] == (progress[-1][1], progress[-1][1])
    assert progress[-1][1] >= 1


async def test_an_export_names_itself_inside_the_archive(patched_exporter, tmp_path):
    """An import sees only the archive. The export's id inside it is the one
    thing that says which export an import came from."""
    bundle_id = uuid4()

    async def on_progress(_done, _total):
        return None

    _, zip_bytes, _ = await patched_exporter.export(
        pod_id=uuid4(),
        user_id=uuid4(),
        include=None,
        ctx=object(),
        uow=object(),
        on_progress=on_progress,
        bundle_id=bundle_id,
    )
    stamped = extract_bundle(zip_bytes, tmp_path / "stamped")
    assert read_bundle_id(stamped) == bundle_id

    _, unnamed_bytes, _ = await _run_export(patched_exporter)
    assert read_bundle_id(extract_bundle(unnamed_bytes, tmp_path / "plain")) is None


async def test_an_exported_archive_counts_as_its_import_will_count_it(
    patched_exporter, tmp_path
):
    """The export reports the archive it packed, the import the tree it
    extracts. Over a real export the two agree, and neither is zero."""
    _filename, zip_bytes, _progress = await _run_export(patched_exporter)
    exported = archived_resource_count(zip_bytes)
    assert exported > 0
    assert exported == resource_count(extract_bundle(zip_bytes, tmp_path / "out"))


@pytest.mark.parametrize(
    "value",
    ["not-a-uuid", 42, None, {"id": "x"}],
    ids=["text", "number", "null", "object"],
)
def test_a_bundle_id_that_is_not_one_is_no_identity(tmp_path, value):
    """A bundle is a file anyone can edit; what it claims can never fail an
    import, only fail to join one."""
    (tmp_path / "pod.json").write_text(json.dumps({"name": "p", "bundle_id": value}))
    assert read_bundle_id(tmp_path) is None
    (tmp_path / "pod.json").write_text("{ not json")
    assert read_bundle_id(tmp_path) is None
    assert read_bundle_id(tmp_path / "missing") is None


async def test_a_bundle_without_connectors_is_written_as_format_3(
    patched_exporter, tmp_path
):
    """Format 4 only added ``connectors/``. A bundle declaring none is written
    as 3, so a reader of 3 -- an older CLI or server -- still reads it whole,
    as it read every such bundle before."""
    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, include=["tables"]
    )
    root = extract_bundle(zip_bytes, tmp_path / "out")
    assert json.loads((root / "pod.json").read_text())["format_version"] == 3


def _pod_owning(outcome):
    from datetime import date, datetime, timezone

    from app.modules.pod.domain.pod_entities import PodConfig

    now = datetime.now(timezone.utc)
    return SimpleNamespace(
        id=uuid4(),
        user_id=uuid4(),
        organization_id=uuid4(),
        name="My CRM Pod",
        description=None,
        icon_url=None,
        config=PodConfig(
            outcome=(
                None
                if outcome is None
                else {**outcome, "since": date(2026, 10, 5), "row_security_checked": []}
            )
        ),
        created_at=now,
        updated_at=now,
    )


def _exported_pod_json(pod) -> dict:
    """pod.json as the exporter writes it: the pod read the way the exporter
    reads it, through the normalizer it calls."""
    from lemma_pod_bundle.normalize import _normalize_pod_payload

    return _normalize_pod_payload(exporter_mod._pod_response_dict(pod))


def test_what_the_pod_owns_is_exported_as_a_template_writes_it():
    """The keys a shipped template carries, and nothing that belongs to the
    pod that took it on: when, and which tables its measure was checked on."""
    owned = {
        "sentence": "Every lead hears back within two days.",
        "kind": "week",
        "target": 90,
        "unit": "%",
        "measure": "SELECT 100.0 * count(*) FILTER (WHERE answered) / count(*) FROM leads",
    }

    assert _exported_pod_json(_pod_owning(owned))["outcome"] == {
        **owned,
        "target": 90.0,
    }


def test_a_pod_that_owns_nothing_exports_no_outcome():
    assert "outcome" not in _exported_pod_json(_pod_owning(None))


async def test_each_pod_connector_exports_without_its_installation_or_account(
    patched_exporter, tmp_path
):
    """A bundle names the catalog connector and the mode. The installation it
    was mapped to and the colleague's account a SHARED one ran as belong to
    the organization the bundle leaves, so neither is written."""
    _filename, zip_bytes, _progress = await _run_export(patched_exporter)
    root = extract_bundle(zip_bytes, tmp_path / "out")

    shared = json.loads(
        (root / "connectors" / "support-inbox" / "support-inbox.json").read_text()
    )
    assert shared == {
        "connector": "gmail",
        "mode": "SHARED",
        "required": False,
        "purpose": "The team mailbox.",
    }
    per_member = json.loads((root / "connectors" / "crm" / "crm.json").read_text())
    assert per_member == {
        "connector": "hubspot",
        "mode": "PER_MEMBER",
        "required": True,
    }
    raw = zip_bytes.decode("latin-1")
    for org_id in ("0c3a1f8e", "6e1f2a3b", "gmail-acme", "support@acme"):
        assert org_id not in raw


async def test_with_data_writes_data_csv(patched_exporter, tmp_path):
    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, data_tables=["leads", "accounts"]
    )
    root = extract_bundle(zip_bytes, tmp_path / "out")

    data_csv = root / "tables" / "leads" / "data.csv"
    assert data_csv.is_file()
    text = data_csv.read_text()
    assert "email" in text.splitlines()[0]
    assert "a@x.com" in text
    # accounts table has no rows -> no data.csv.
    assert not (root / "tables" / "accounts" / "data.csv").exists()


async def test_without_data_skips_data_csv(patched_exporter, tmp_path):
    _filename, zip_bytes, _progress = await _run_export(patched_exporter)
    root = extract_bundle(zip_bytes, tmp_path / "out")
    assert not (root / "tables" / "leads" / "data.csv").exists()
    # Table schema is still exported without data.
    assert (root / "tables" / "leads" / "leads.json").is_file()


async def test_data_tables_seeds_only_named_table(patched_exporter, tmp_path):
    # with_data off, but leads named explicitly → leads.data.csv is written.
    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, data_tables=["leads"]
    )
    root = extract_bundle(zip_bytes, tmp_path / "out")
    assert (root / "tables" / "leads" / "data.csv").is_file()
    assert "a@x.com" in (root / "tables" / "leads" / "data.csv").read_text()


async def test_data_tables_leaves_unnamed_row_bearing_table_unseeded(
    patched_exporter, tmp_path
):
    # Only 'accounts' requested → leads (which HAS rows) is NOT seeded. Proves the
    # selection is per-table, not all-or-nothing.
    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, data_tables=["accounts"]
    )
    root = extract_bundle(zip_bytes, tmp_path / "out")
    assert not (root / "tables" / "leads" / "data.csv").exists()
    # Both schemas are still exported.
    assert (root / "tables" / "leads" / "leads.json").is_file()
    assert (root / "tables" / "accounts" / "accounts.json").is_file()


async def test_data_tables_unknown_name_warns(patched_exporter, tmp_path):
    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, data_tables=["ghost"]
    )
    warnings = _run_export.last_warnings  # type: ignore[attr-defined]
    assert any("ghost" in w and "not found" in w for w in warnings)
    root = extract_bundle(zip_bytes, tmp_path / "out")
    assert not (root / "tables" / "leads" / "data.csv").exists()


async def test_table_data_byte_budget_truncates_rows(
    patched_exporter, tmp_path, monkeypatch
):
    # leads has 2 rows; a per-item byte cap that fits only header + 1 row →
    # data.csv is trimmed to 1 row with a truncation warning.
    monkeypatch.setattr(
        exporter_mod.pod_bundle_settings, "pod_bundle_export_max_file_bytes", 22
    )
    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, data_tables=["leads", "accounts"]
    )
    warnings = _run_export.last_warnings  # type: ignore[attr-defined]
    root = extract_bundle(zip_bytes, tmp_path / "out")

    lines = (root / "tables" / "leads" / "data.csv").read_text().splitlines()
    assert len(lines) == 2  # header + 1 row
    assert any("truncated to 1 of 2 rows" in w and "leads" in w for w in warnings)


async def test_named_folder_exports_its_subtree_bytes_and_manifest(
    patched_exporter, tmp_path, monkeypatch
):
    folder = _FakeFileEntity(path="/docs", name="docs", kind="FOLDER", description="d")
    doc = _FakeFileEntity(
        path="/docs/guide.md", name="guide.md", kind="FILE", size_bytes=5
    )
    private = _FakeFileEntity(
        path="/secret.txt",
        name="secret.txt",
        kind="FILE",
        visibility="PRIVATE",
        size_bytes=3,
    )
    by_dir = {"/": [folder, private], "/docs": [doc]}
    contents = {"/docs/guide.md": b"hello", "/secret.txt": b"no!"}
    _patch_file_operations(monkeypatch, by_dir, contents)

    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, file_folders=["/docs"]
    )
    root = extract_bundle(zip_bytes, tmp_path / "out")

    assert (root / "files" / "docs" / ".folder.json").is_file()
    assert (root / "files" / "docs" / "guide.md").read_bytes() == b"hello"
    # PRIVATE files never travel.
    assert not (root / "files" / "secret.txt").exists()
    manifest = json.loads((root / "files" / ".files.json").read_text())
    assert [e["path"] for e in manifest["files"]] == ["/docs/guide.md"]


async def test_a_folder_outside_the_named_ones_is_not_exported(
    patched_exporter, tmp_path, monkeypatch
):
    """Naming one folder must not drag its siblings along — that is the whole
    point of naming them."""
    docs = _FakeFileEntity(path="/docs", name="docs", kind="FOLDER")
    other = _FakeFileEntity(path="/private-notes", name="private-notes", kind="FOLDER")
    doc = _FakeFileEntity(
        path="/docs/guide.md", name="guide.md", kind="FILE", size_bytes=5
    )
    note = _FakeFileEntity(
        path="/private-notes/salaries.csv",
        name="salaries.csv",
        kind="FILE",
        size_bytes=4,
    )
    by_dir = {
        "/": [docs, other],
        "/docs": [doc],
        "/private-notes": [note],
    }
    contents = {"/docs/guide.md": b"hello", "/private-notes/salaries.csv": b"1234"}
    _patch_file_operations(monkeypatch, by_dir, contents)

    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, file_folders=["/docs"]
    )
    root = extract_bundle(zip_bytes, tmp_path / "out")

    assert (root / "files" / "docs" / "guide.md").is_file()
    assert not (root / "files" / "private-notes").exists()


async def test_naming_the_root_folder_is_refused(
    patched_exporter, tmp_path, monkeypatch
):
    """`/` would be "every file" spelled differently."""
    docs = _FakeFileEntity(path="/docs", name="docs", kind="FOLDER")
    doc = _FakeFileEntity(
        path="/docs/guide.md", name="guide.md", kind="FILE", size_bytes=5
    )
    _patch_file_operations(
        monkeypatch, {"/": [docs], "/docs": [doc]}, {"/docs/guide.md": b"hello"}
    )

    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, file_folders=["/"]
    )
    root = extract_bundle(zip_bytes, tmp_path / "out")
    warnings = _run_export.last_warnings  # type: ignore[attr-defined]

    assert not (root / "files" / ".files.json").exists()
    assert any("not exportable" in w for w in warnings)


async def test_unknown_folder_warns_rather_than_failing(
    patched_exporter, tmp_path, monkeypatch
):
    _patch_file_operations(monkeypatch, {"/": []}, {})

    await _run_export(patched_exporter, file_folders=["/nope"])
    warnings = _run_export.last_warnings  # type: ignore[attr-defined]
    assert any("/nope" in w and "not found" in w for w in warnings)


async def test_naming_no_folder_writes_no_file_bytes(patched_exporter, tmp_path):
    _filename, zip_bytes, _progress = await _run_export(patched_exporter)
    root = extract_bundle(zip_bytes, tmp_path / "out")
    # files/ dir exists for layout parity but carries no manifest/content.
    assert not (root / "files" / ".files.json").exists()


async def test_per_table_record_cap_truncates_with_warning(
    patched_exporter, tmp_path, monkeypatch
):
    # leads has 2 rows; cap at 1 → data.csv has 1 row + a truncation warning.
    monkeypatch.setattr(
        exporter_mod.pod_bundle_settings, "pod_bundle_export_max_records_per_table", 1
    )
    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, data_tables=["leads", "accounts"]
    )
    warnings = _run_export.last_warnings  # type: ignore[attr-defined]
    root = extract_bundle(zip_bytes, tmp_path / "out")

    data_rows = (root / "tables" / "leads" / "data.csv").read_text().splitlines()
    assert len(data_rows) == 2  # header + 1 row
    assert any("truncated to 1 of 2 rows" in w and "leads" in w for w in warnings)


async def test_overall_record_budget_makes_later_tables_schema_only(
    patched_exporter, tmp_path, monkeypatch
):
    # Total budget = 2: 'accounts' (sorted first) has no rows, 'leads' has 2 →
    # leads still fits. Set budget to 0 so ALL table data is omitted.
    monkeypatch.setattr(
        exporter_mod.pod_bundle_settings, "pod_bundle_export_max_records_total", 0
    )
    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, data_tables=["leads", "accounts"]
    )
    warnings = _run_export.last_warnings  # type: ignore[attr-defined]
    root = extract_bundle(zip_bytes, tmp_path / "out")

    assert not (root / "tables" / "leads" / "data.csv").exists()
    assert (root / "tables" / "leads" / "leads.json").is_file()  # schema still exported
    assert any("budget reached" in w and "leads" in w for w in warnings)


def test_byte_budget_helper():
    warnings: list[str] = []
    budget = exporter_mod._ByteBudget(per_file=100, total=150, warnings=warnings)
    assert budget.allow(name="a", size=80) is True
    assert budget.allow(name="big", size=200) is False  # over per-item
    assert budget.allow(name="b", size=80) is False  # over remaining (150-80=70)
    assert any("big" in w and "per-item" in w for w in warnings)
    assert any("budget reached" in w and "'b'" in w for w in warnings)


async def test_include_filters_resource_types(patched_exporter, tmp_path):
    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, include=["tables"]
    )
    root = extract_bundle(zip_bytes, tmp_path / "out")
    assert (root / "tables" / "leads" / "leads.json").is_file()
    # agents/functions excluded when include=['tables'].
    assert not (root / "functions" / "enrich").exists()
    assert not (root / "agents" / "assistant").exists()


async def test_app_source_exported_and_slug_tokenized(
    patched_exporter, tmp_path, monkeypatch
):
    app = _Named("dashboard")
    source = _zip_bytes({"index.html": "<h1>hi</h1>", "package.json": "{}"})
    _FakeAppOperations([app], source=source).patch(monkeypatch)
    monkeypatch.setattr(
        exporter_mod,
        "_app_response_dict",
        lambda a: {
            "name": a.name,
            "public_slug": "dashboard",
            "description": None,
            "visibility": "POD",
        },
    )
    _filename, zip_bytes, _progress = await _run_export(patched_exporter)
    root = extract_bundle(zip_bytes, tmp_path / "out")

    # Source archive extracted into a git-friendly tree; no dist fallback written.
    assert (root / "apps" / "dashboard" / "dashboard.json").is_file()
    assert (
        root / "apps" / "dashboard" / "source" / "index.html"
    ).read_text() == "<h1>hi</h1>"
    assert (root / "apps" / "dashboard" / "source" / "package.json").is_file()
    assert not (root / "apps" / "dashboard" / "dist.zip").exists()

    # public_slug tokenized into a variable with the original as its default.
    manifest = json.loads((root / "apps" / "dashboard" / "dashboard.json").read_text())
    assert manifest["public_slug"] == "${dashboard_slug}"
    pod = json.loads((root / "pod.json").read_text())
    assert pod["variables"]["dashboard_slug"]["type"] == "app_slug"
    assert pod["variables"]["dashboard_slug"]["default"] == "dashboard"


async def test_app_dist_fallback_when_no_source(
    patched_exporter, tmp_path, monkeypatch
):
    app = _Named("widget")
    dist = _zip_bytes({"index.html": "<h1>widget</h1>"})
    _FakeAppOperations([app], source=None, dist=dist).patch(monkeypatch)
    monkeypatch.setattr(
        exporter_mod,
        "_app_response_dict",
        lambda a: {
            "name": a.name,
            "public_slug": "widget",
            "description": None,
            "visibility": "POD",
        },
    )
    _filename, zip_bytes, _progress = await _run_export(patched_exporter)
    root = extract_bundle(zip_bytes, tmp_path / "out")

    # No source → the built dist travels as dist.zip instead.
    assert (root / "apps" / "widget" / "dist.zip").is_file()
    assert not (root / "apps" / "widget" / "source").exists()


async def test_app_asset_over_byte_budget_is_skipped(
    patched_exporter, tmp_path, monkeypatch
):
    app = _Named("big_app")
    source = _zip_bytes({"index.html": "x" * 5000})
    _FakeAppOperations([app], source=source).patch(monkeypatch)
    monkeypatch.setattr(
        exporter_mod,
        "_app_response_dict",
        lambda a: {"name": a.name, "public_slug": "big-app", "visibility": "POD"},
    )
    # Per-app budget below the archive size → source is skipped with a warning,
    # but the manifest (metadata) is still exported.
    monkeypatch.setattr(
        exporter_mod.pod_bundle_settings, "pod_bundle_export_max_app_bytes", 100
    )
    _filename, zip_bytes, _progress = await _run_export(patched_exporter)
    warnings = _run_export.last_warnings  # type: ignore[attr-defined]
    root = extract_bundle(zip_bytes, tmp_path / "out")

    assert (root / "apps" / "big_app" / "big_app.json").is_file()
    assert not (root / "apps" / "big_app" / "source").exists()
    assert any("per-item limit" in w for w in warnings)


# --- resource-grant export ---------------------------------------------------


async def test_resource_grants_payload_serializes_grants_by_name(monkeypatch):
    """Grants export in the portable ``{"grants": [...]}`` shape the applier +
    CLI consume, keyed by resource_name (never a source-org id)."""
    from app.core.authorization.context import ResourceType

    async def _fake_list(session, *, pod_id, grantee_type, grantee_id):
        return {(ResourceType.DATASTORE_TABLE, "leads"): ["write", "read", "read"]}

    monkeypatch.setattr(
        "app.core.authorization.grants.list_grantee_resource_grants", _fake_list
    )
    out = await exporter_mod._resource_grants_payload(
        SimpleNamespace(session=object()),
        pod_id=uuid4(),
        grantee_type="AGENT",
        grantee_id=uuid4(),
        warnings=[],
        grantee_name="triage",
    )
    assert out == {
        "grants": [
            {
                "resource_type": "datastore_table",
                "resource_name": "leads",
                "permission_ids": ["read", "write"],
            }
        ]
    }


async def test_resource_grants_payload_is_empty_list_when_no_grants(monkeypatch):
    """A grantee that holds nothing exports an EMPTY grant list, not None.

    The bundle format distinguishes the two: omitting `permissions` means "leave
    the target's grants alone", while `{"grants": []}` means "this workload holds
    nothing". Returning None here collapsed them, so the same pod produced
    different bundles from the backend exporter and the CLI one — and importing
    the backend's silently kept grants the source had removed."""

    async def _fake_list(session, *, pod_id, grantee_type, grantee_id):
        return {}

    monkeypatch.setattr(
        "app.core.authorization.grants.list_grantee_resource_grants", _fake_list
    )
    out = await exporter_mod._resource_grants_payload(
        SimpleNamespace(session=object()),
        pod_id=uuid4(),
        grantee_type="FUNCTION",
        grantee_id=uuid4(),
        warnings=[],
        grantee_name="score_lead",
    )
    assert out == {"grants": []}


async def test_resource_grants_payload_is_best_effort_on_error(monkeypatch):
    """A grant-read failure must not sink the whole export — it degrades to no
    grants for that resource, and says so.

    Degrading silently is the bug: the bundle then omits `permissions`, so the
    imported agent runs on whatever grants the target pod already gives it —
    usually none — and neither side of the transfer shows anything wrong."""

    async def _boom(session, *, pod_id, grantee_type, grantee_id):
        raise RuntimeError("db down")

    monkeypatch.setattr(
        "app.core.authorization.grants.list_grantee_resource_grants", _boom
    )
    warnings: list[str] = []
    out = await exporter_mod._resource_grants_payload(
        SimpleNamespace(session=object()),
        pod_id=uuid4(),
        grantee_type="AGENT",
        grantee_id=uuid4(),
        warnings=warnings,
        grantee_name="triage",
    )
    assert out is None
    assert len(warnings) == 1
    assert "triage" in warnings[0]
    assert "permissions" in warnings[0]


class _SelfListingFiles:
    """A ``list_files`` whose home folder lists itself.

    Not hypothetical: a pod's per-user home folder answers its own listing with
    itself, which is what sent the walk infinite.
    """

    def __init__(self):
        self.calls: list[str] = []

    async def list_files(self, uow, *, pod_id, ctx, directory_path, limit, cursor):
        del uow, pod_id, ctx, limit, cursor
        self.calls.append(directory_path)
        entries = {
            "/": [
                SimpleNamespace(path="/home", is_folder=True, is_file=False),
                SimpleNamespace(path="/reports", is_folder=True, is_file=False),
            ],
            # The self-reference.
            "/home": [SimpleNamespace(path="/home", is_folder=True, is_file=False)],
            "/reports": [
                SimpleNamespace(path="/reports/notes.md", is_folder=False, is_file=True)
            ],
        }
        return entries.get(directory_path, []), None


async def test_a_folder_that_lists_itself_does_not_sink_the_file_export(monkeypatch):
    """Regression: the walk recursed until RecursionError, which the best-effort
    caller swallowed — so every pod with a home folder exported an empty
    `files/` and said nothing. Every real pod has one."""
    from app.modules.pod_bundle.infrastructure.exporter_files import walk_pod_files

    listing = _SelfListingFiles()
    monkeypatch.setattr(f"{_DATASTORE}.list_files", listing.list_files)

    entities = await walk_pod_files(object(), uuid4(), object())

    paths = sorted(str(e.path) for e in entities)
    assert paths == ["/home", "/reports", "/reports/notes.md"]
    # Each directory is listed once; the self-reference is not followed twice.
    assert listing.calls.count("/home") == 1


async def test_the_pods_own_assistant_is_never_exported(
    patched_exporter, tmp_path, monkeypatch
):
    """A bundle carries the agents somebody made, and not the one nobody did.

    Every pod mints its own assistant, so exporting one would either collide
    with the target pod's on import or silently overwrite it -- and what the
    assistant *is* comes from constants rather than from a row worth copying.
    """
    monkeypatch.setattr(
        f"{_AGENTS}.list_agents",
        _listing(
            [
                _Named("assistant"),
                _Named("pod_default", kind=AgentKind.POD_DEFAULT),
            ]
        ),
    )

    _filename, zip_bytes, _progress = await _run_export(
        patched_exporter, include=["agents"]
    )
    root = extract_bundle(zip_bytes, tmp_path / "out")

    assert (root / "agents" / "assistant" / "assistant.json").is_file()
    assert not (root / "agents" / "pod_default").exists()


# --- surface export is best-effort, but audible ------------------------------


class _FakeSurface:
    """The shape `_surface_response` is handed: a surface row with a name."""

    def __init__(self, name: str, *, platform: str = "SLACK"):
        self.name = name
        self._platform = platform

    def model_dump(self, mode: str | None = None) -> dict[str, Any]:
        return {"name": self.name, "platform": self._platform, "status": "ACTIVE"}


async def test_surface_export_warns_when_the_pod_s_surfaces_cannot_be_listed(
    monkeypatch, tmp_path
):
    """A bundle with no `surfaces/` looks exactly like a pod that has none.

    Best-effort is right — one unreadable surface must not sink an export — but
    it has to be audible, or the person importing finds out when the surface
    never answers."""

    async def _boom(uow, *, pod_id):
        raise RuntimeError("surface service down")

    monkeypatch.setattr(f"{_SURFACES}.list_surfaces", _boom)
    warnings: list[str] = []
    await export_surfaces(
        tmp_path, SimpleNamespace(session=object()), uuid4(), warnings
    )

    assert not (tmp_path / "surfaces").exists()
    assert len(warnings) == 1
    assert "surface export skipped" in warnings[0]


async def test_one_unserializable_surface_warns_and_the_rest_still_export(
    monkeypatch, tmp_path
):
    """One bad surface is not fatal, but it is named in the warnings."""

    async def _list(uow, *, pod_id):
        return [_FakeSurface("support_bot"), _FakeSurface("sales_bot")]

    monkeypatch.setattr(f"{_SURFACES}.list_surfaces", _list)

    def _respond(surface):
        if surface.name == "sales_bot":
            raise ValueError("no connector row")
        return surface

    monkeypatch.setattr(f"{_SURFACES}.surface_response", _respond)
    warnings: list[str] = []
    await export_surfaces(
        tmp_path, SimpleNamespace(session=object()), uuid4(), warnings
    )

    assert (tmp_path / "surfaces" / "support_bot" / "support_bot.json").is_file()
    assert not (tmp_path / "surfaces" / "sales_bot").exists()
    assert len(warnings) == 1
    assert "sales_bot" in warnings[0]


# --- machines round-trip -------------------------------------------------------


async def test_a_machine_and_the_agent_on_it_round_trip_through_a_bundle(
    patched_exporter, tmp_path, monkeypatch
):
    """Export a pod machine and an agent pinned to it, then plan and apply the
    bundle into another pod.

    The agent's ref names the *source* pod, which means nothing in the target,
    so the bundle carries it as `pod:<name>`; the machine is planned before the
    agent and before the grants that name it, so both resolve when they run.
    """
    from app.modules.pod_bundle.domain.state import StepKind
    from app.modules.pod_bundle.infrastructure.applier import BundleApplier
    from app.modules.pod_bundle.infrastructure.grants import grants_from_payload
    from app.modules.pod_bundle.infrastructure.plan_builder import PlanBuilder
    from app.modules.workspace.contracts.pod_machines import PodMachineSpec

    from lemma_pod_bundle import load_resource_payload

    from .test_plan_builder import FakeExisting

    source_pod = uuid4()

    async def _machines(uow, *, pod_id):
        assert pod_id == source_pod
        return [
            PodMachineSpec(
                name="builder",
                display_name="builder",
                template="workspace-docker",
                size="4x8",
                run_slots=2,
            )
        ]

    monkeypatch.setattr(f"{_MACHINES}.list_pod_machines", _machines)
    pinned = _FakeNamedResource(
        [_Named("assistant", machine=f"pod:{source_pod}/builder")]
    )
    monkeypatch.setattr(f"{_AGENTS}.require_agent", pinned.require)

    async def _grants(session, *, pod_id, grantee_type, grantee_id):
        from app.core.authorization import ResourceType

        return {(ResourceType.MACHINE, "builder"): ["machine.use"]}

    monkeypatch.setattr(
        "app.core.authorization.grants.list_grantee_resource_grants", _grants
    )

    async def on_progress(done, total):
        return None

    _name, zip_bytes, warnings = await patched_exporter.export(
        pod_id=source_pod,
        user_id=uuid4(),
        include=["machines", "agents"],
        ctx=object(),
        uow=SimpleNamespace(session=object()),
        on_progress=on_progress,
    )
    assert warnings == []
    root = extract_bundle(zip_bytes, tmp_path / "out")

    machine = json.loads((root / "machines" / "builder" / "builder.json").read_text())
    assert machine == {
        "name": "builder",
        "template": "workspace-docker",
        "size": "4x8",
        "run_slots": 2,
    }
    agent = load_resource_payload(
        root / "agents" / "assistant", "assistant", resource_type="agents"
    )
    assert agent["machine"] == "pod:builder"
    [grant] = grants_from_payload(agent)
    assert (grant.resource_type.value, grant.resource_name) == ("machine", "builder")

    plan = await PlanBuilder(FakeExisting()).build_plan(bundle_root=root)
    order = [step.kind for step in plan.steps]
    assert order.index(StepKind.MACHINE) < order.index(StepKind.AGENT)
    assert order.index(StepKind.MACHINE) < order.index(StepKind.AGENT_GRANTS)

    target_pod = uuid4()
    upserted: dict[str, Any] = {}
    created: dict[str, Any] = {}

    async def _upsert(uow, **kwargs):
        upserted.update(kwargs)
        return True

    async def _no_agent(uow, *, pod_id, name, ctx=None):
        return None

    async def _create_agent(uow, **kwargs):
        created.update(kwargs)
        return SimpleNamespace(id=uuid4(), name=kwargs["name"])

    async def _no_machines(uow, *, pod_id):
        return set()

    monkeypatch.setattr(f"{_MACHINES}.list_pod_machine_names", _no_machines)
    monkeypatch.setattr(f"{_MACHINES}.upsert_pod_machine", _upsert)
    monkeypatch.setattr(f"{_AGENTS}.get_agent", _no_agent)
    monkeypatch.setattr(f"{_AGENTS}.create_agent", _create_agent)
    applier = BundleApplier(
        uow=object(),
        ctx=object(),
        pod_id=target_pod,
        user_id=uuid4(),
        bundle_root=root,
    )
    for step in plan.steps:
        if step.kind in (StepKind.MACHINE, StepKind.AGENT):
            await applier.apply_step(step)

    assert upserted["pod_id"] == target_pod
    assert {k: upserted[k] for k in ("name", "template", "size")} == {
        "name": "builder",
        "template": "workspace-docker",
        "size": "4x8",
    }
    assert upserted["run_slots"] == 2
    assert created["machine"] == "pod:builder"
