"""Applier dispatch, substitution, CSV, and upsert idempotency with fakes."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.domain.errors import BadRequestError, DomainError
from app.modules.agent.domain.value_objects import AgentToolset
from app.modules.pod_bundle.domain.state import PlanStep, StepAction, StepKind
from app.modules.pod_bundle.domain.errors import PartKeptError
from app.modules.pod_bundle.infrastructure.kept_parts import CreatedParts
from app.modules.pod_bundle.infrastructure.applier import (
    BundleApplier,
    StepNotApplicableError,
    _grants_from_payload,
    _read_csv,
    _substitute,
)


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _step(
    kind: StepKind, name: str, *, action=StepAction.CREATE, destructive=False
) -> PlanStep:
    return PlanStep(
        index=0, kind=kind, name=name, action=action, destructive=destructive
    )


def _applier(root: Path, **kw) -> BundleApplier:
    return BundleApplier(
        uow=object(), ctx=object(), pod_id=_UUID, user_id=_UUID, bundle_root=root, **kw
    )


from uuid import uuid4  # noqa: E402

_UUID = uuid4()


def test_substitute_replaces_placeholders():
    node = {"a": "${x}", "b": ["${y}", "plain"], "c": 3}
    out = _substitute(node, {"x": "1", "y": "2"})
    assert out == {"a": "1", "b": ["2", "plain"], "c": 3}


def test_substitute_leaves_unresolved():
    assert _substitute("${missing}", {"x": "1"}) == "${missing}"


def test_read_csv_parses_rows(tmp_path):
    p = tmp_path / "data.csv"
    p.write_text("title,score\nfirst,1\nsecond,\n", encoding="utf-8")
    rows = _read_csv(p)
    assert rows == [
        {"title": "first", "score": "1"},
        {"title": "second", "score": None},
    ]


async def test_app_step_not_dispatched_by_applier(tmp_path):
    # APP is applied by the self-scoped AppStepRunner (it builds in a sandbox
    # with no pooled connection held), so the apply loop special-cases it and it
    # never reaches the applier dispatch — a direct call raises to make that clear.
    applier = _applier(tmp_path)
    with pytest.raises(StepNotApplicableError):
        await applier.apply_step(_step(StepKind.APP, "dashboard"))


async def test_function_step_not_dispatched_by_applier(tmp_path):
    applier = _applier(tmp_path)
    with pytest.raises(StepNotApplicableError):
        await applier.apply_step(_step(StepKind.FUNCTION, "triage"))


_DATASTORE = "app.modules.datastore.contracts.provisioning"
_AGENTS = "app.modules.agent.contracts.provisioning"
_FUNCTIONS = "app.modules.function.contracts.provisioning"
_WORKFLOWS = "app.modules.workflow.contracts.provisioning"
_SCHEDULES = "app.modules.schedule.contracts.provisioning"
_SURFACES = "app.modules.agent_surfaces.contracts.provisioning"
_CONNECTORS = "app.modules.connectors.contracts.provisioning"


class FakeTableOperations:
    """The four table operations the applier names when it upserts a table."""

    def __init__(self):
        self.created = []
        self.added = []
        self.removed = []
        self.widened = []
        self._existing = {}

    async def get_table(self, uow, *, pod_id, name, ctx):
        return self._existing.get(name)

    async def create_table(
        self,
        uow,
        *,
        pod_id,
        name,
        primary_key_column,
        columns,
        config,
        enable_rls,
        visibility,
        ctx,
        contact_owned=False,
        contact_columns=None,
    ):
        self.created.append((name, [c.name for c in columns]))
        self.contact_owned = (contact_owned, contact_columns)

    async def add_table_column(self, uow, *, pod_id, table_name, column, ctx):
        self.added.append(column.name)

    async def remove_table_column(self, uow, *, pod_id, table_name, column_name, ctx):
        self.removed.append(column_name)

    async def widen_enum_column(
        self, uow, *, pod_id, table_name, column_name, options, ctx
    ):
        self.widened.append((column_name, list(options)))

    def patch(self, monkeypatch) -> "FakeTableOperations":
        for name in (
            "get_table",
            "create_table",
            "add_table_column",
            "remove_table_column",
            "widen_enum_column",
        ):
            monkeypatch.setattr(f"{_DATASTORE}.{name}", getattr(self, name))
        return self


class FakeFileOperations:
    """The three file operations the applier names.

    ``file_exists`` answers the question directly. It used to be a
    ``get_file_by_path`` the applier wrapped in a bare ``except Exception``, so
    a double had to raise *something* to mean absence -- and the real service
    raising for any other reason meant "absent" too.
    """

    def __init__(self, existing=()):
        self.existing = set(existing)
        self.created_folders = []
        self.created_files = []

    async def file_exists(self, uow, *, pod_id, path, ctx):
        return path in self.existing

    async def create_folder(self, uow, *, pod_id, path, ctx, description, visibility):
        self.created_folders.append((path, description, visibility))

    async def create_file(
        self,
        uow,
        *,
        pod_id,
        name,
        content,
        ctx,
        description,
        directory_path,
        search_enabled,
        visibility,
    ):
        self.created_files.append(
            (name, content, directory_path, visibility, search_enabled)
        )

    def patch(self, monkeypatch) -> "FakeFileOperations":
        for name in ("file_exists", "create_folder", "create_file"):
            monkeypatch.setattr(f"{_DATASTORE}.{name}", getattr(self, name))
        return self


def _file_step(name, *, is_folder):
    return PlanStep(
        index=0,
        kind=StepKind.FILE,
        name=name,
        action=StepAction.CREATE,
        detail={"is_folder": is_folder},
    )


async def test_file_apply_creates_folder_and_file(tmp_path, monkeypatch):
    root = tmp_path / "bundle"
    _write(
        root / "files" / "docs" / ".folder.json",
        {"visibility": "POD", "description": "d"},
    )
    (root / "files" / "docs" / "guide.md").write_text("hi", encoding="utf-8")
    _write(
        root / "files" / ".files.json",
        {
            "files": [
                {
                    "path": "/docs/guide.md",
                    "description": "g",
                    "visibility": "POD",
                    "search_enabled": True,
                }
            ]
        },
    )
    fake = FakeFileOperations().patch(monkeypatch)

    applier = _applier(root)
    await applier.apply_step(_file_step("docs", is_folder=True))
    await applier.apply_step(_file_step("docs/guide.md", is_folder=False))

    assert fake.created_folders == [("/docs", "d", "POD")]
    assert fake.created_files == [("guide.md", b"hi", "/docs", "POD", True)]


async def test_file_apply_is_idempotent_when_path_exists(tmp_path, monkeypatch):
    root = tmp_path / "bundle"
    (root / "files" / "guide.md").parent.mkdir(parents=True, exist_ok=True)
    (root / "files" / "guide.md").write_text("hi", encoding="utf-8")
    fake = FakeFileOperations(existing={"/guide.md"}).patch(monkeypatch)
    await _applier(root).apply_step(_file_step("guide.md", is_folder=False))
    assert fake.created_files == []  # already present → no re-create


async def test_table_create_calls_service(tmp_path, monkeypatch):
    root = tmp_path / "bundle"
    _write(
        root / "tables" / "leads" / "leads.json",
        {
            "name": "leads",
            "primary_key_column": "id",
            "columns": [
                {"name": "id", "type": "UUID"},
                {"name": "title", "type": "TEXT"},
                {"name": "created_at", "type": "TIMESTAMP", "system": True},
            ],
        },
    )
    fake = FakeTableOperations().patch(monkeypatch)
    await _applier(root).apply_step(_step(StepKind.TABLE, "leads"))
    # System column dropped; only user columns created.
    assert fake.created == [("leads", ["id", "title"])]


async def test_table_create_keeps_contact_ownership(tmp_path, monkeypatch):
    # Dropped before: the table arrived as an ordinary one, so the contact
    # policy never existed and a re-import saw `contact_id` as a stray column.
    root = tmp_path / "bundle"
    _write(
        root / "tables" / "visitors" / "visitors.json",
        {
            "name": "visitors",
            "primary_key_column": "id",
            "enable_rls": False,
            "contact_owned": True,
            "contact_columns": ["title"],
            "columns": [
                {"name": "id", "type": "UUID"},
                {"name": "title", "type": "TEXT"},
            ],
        },
    )
    fake = FakeTableOperations().patch(monkeypatch)
    await _applier(root).apply_step(_step(StepKind.TABLE, "visitors"))
    assert fake.contact_owned == (True, ["title"])


async def test_table_create_defaults_to_not_contact_owned(tmp_path, monkeypatch):
    root = tmp_path / "bundle"
    _write(
        root / "tables" / "leads" / "leads.json",
        {"name": "leads", "columns": [{"name": "id", "type": "UUID"}]},
    )
    fake = FakeTableOperations().patch(monkeypatch)
    await _applier(root).apply_step(_step(StepKind.TABLE, "leads"))
    assert fake.contact_owned == (False, None)


async def test_table_update_adds_new_columns_only(tmp_path, monkeypatch):
    class Existing:
        primary_key_column = "id"

        class _C:
            def __init__(self, n):
                self.name = n
                self.type = None
                self.options = None

        columns = [_C("id"), _C("title")]

    root = tmp_path / "bundle"
    _write(
        root / "tables" / "leads" / "leads.json",
        {
            "name": "leads",
            "primary_key_column": "id",
            "columns": [
                {"name": "id", "type": "UUID"},
                {"name": "title", "type": "TEXT"},
                {"name": "score", "type": "INTEGER"},
            ],
        },
    )
    fake = FakeTableOperations().patch(monkeypatch)
    fake._existing["leads"] = Existing()
    # Non-destructive update: adds `score`, never creates or removes.
    await _applier(root).apply_step(
        _step(StepKind.TABLE, "leads", action=StepAction.UPDATE)
    )
    assert fake.added == ["score"]
    assert fake.created == []


async def test_a_table_never_loses_a_column_whatever_the_step_says(
    tmp_path, monkeypatch
):
    """The column the bundle lacks is the pod's own -- one a person added, say.

    ``destructive`` is how a plan used to ask for the drop, and one planned
    before an import kept what exists can still carry it."""

    class _C:
        def __init__(self, name):
            self.name = name
            self.type = None
            self.options = None

    existing = SimpleNamespace(
        primary_key_column="id", columns=[_C("id"), _C("title"), _C("score")]
    )
    root = tmp_path / "bundle"
    _write(
        root / "tables" / "leads" / "leads.json",
        {
            "name": "leads",
            "primary_key_column": "id",
            "columns": [
                {"name": "id", "type": "UUID"},
                {"name": "title", "type": "TEXT"},
            ],
        },
    )
    fake = FakeTableOperations().patch(monkeypatch)
    fake._existing["leads"] = existing

    await _applier(root).apply_step(
        _step(StepKind.TABLE, "leads", action=StepAction.UPDATE, destructive=True)
    )

    assert fake.removed == []
    assert fake.added == []
    assert fake.created == []


async def test_an_enum_column_gains_the_bundles_options_and_keeps_its_own(
    tmp_path, monkeypatch
):
    """An existing ENUM column is widened through the datastore's own column
    change; an option only the table has stays, since rows may hold it."""
    from app.modules.datastore.contracts import ColumnSchema

    existing = SimpleNamespace(
        primary_key_column="id",
        columns=[
            ColumnSchema(name="id", type="UUID"),
            ColumnSchema(name="stage", type="ENUM", options=["new", "lost"]),
        ],
    )
    root = tmp_path / "bundle"
    _write(
        root / "tables" / "leads" / "leads.json",
        {
            "name": "leads",
            "primary_key_column": "id",
            "columns": [
                {"name": "id", "type": "UUID"},
                {"name": "stage", "type": "ENUM", "options": ["new", "won"]},
            ],
        },
    )
    fake = FakeTableOperations().patch(monkeypatch)
    fake._existing["leads"] = existing

    await _applier(root).apply_step(
        _step(StepKind.TABLE, "leads", action=StepAction.UPDATE)
    )

    assert fake.widened == [("stage", ["new", "lost", "won"])]
    assert fake.added == []


async def test_a_table_made_since_the_plan_is_kept_whole(tmp_path, monkeypatch):
    """Planned missing and here when its step runs: someone else's, so it
    gains nothing either -- and its rows get none of the bundle's."""

    class _C:
        def __init__(self, name):
            self.name = name
            self.type = None
            self.options = None

    root = tmp_path / "bundle"
    _write(
        root / "tables" / "leads" / "leads.json",
        {
            "name": "leads",
            "primary_key_column": "id",
            "columns": [
                {"name": "id", "type": "UUID"},
                {"name": "stage", "type": "TEXT"},
            ],
        },
    )
    fake = FakeTableOperations().patch(monkeypatch)
    fake._existing["leads"] = SimpleNamespace(
        primary_key_column="id", columns=[_C("id")]
    )
    created = CreatedParts()

    with pytest.raises(PartKeptError):
        await _applier(root, created=created).apply_step(_step(StepKind.TABLE, "leads"))
    with pytest.raises(PartKeptError, match="rows are kept"):
        await _applier(root, created=created).apply_step(
            _step(StepKind.TABLE_DATA, "leads")
        )

    assert fake.added == []


async def test_rows_load_once_into_a_table_this_import_made(tmp_path, monkeypatch):
    root = tmp_path / "bundle"
    _write(
        root / "tables" / "leads" / "leads.json",
        {"name": "leads", "primary_key_column": "id", "columns": []},
    )
    (root / "tables" / "leads" / "data.csv").write_text("title\nAcme\n", "utf-8")
    seeded: list[list[dict[str, object]]] = []

    async def _get_table(uow, *, pod_id, name, ctx):
        return SimpleNamespace(name=name)

    async def _seed(uow, *, pod_id, table, rows, user_id):
        seeded.append(rows)
        return len(rows)

    monkeypatch.setattr(f"{_DATASTORE}.get_table", _get_table)
    monkeypatch.setattr(f"{_DATASTORE}.seed_table_rows", _seed)
    created = CreatedParts(["TABLE:leads"])

    await _applier(root, created=created).apply_step(
        _step(StepKind.TABLE_DATA, "leads")
    )
    with pytest.raises(PartKeptError, match="earlier attempt"):
        await _applier(root, created=created).apply_step(
            _step(StepKind.TABLE_DATA, "leads")
        )

    assert seeded == [[{"title": "Acme"}]]
    assert created.made(StepKind.TABLE_DATA, "leads")


# --- grants ------------------------------------------------------------------


_AGENT_ID = uuid4()


class _FakeUow:
    """Applier grant paths need ``uow.session``; the bare ``object()`` used by
    the table tests has none."""

    def __init__(self):
        self.session = object()


#: The importer's context, which the grant write is bounded by.
_IMPORTER_CTX = object()


def _grant_applier(root: Path, *, made: tuple[str, ...] = ()) -> BundleApplier:
    """``made``: the parts this import created, as ``KIND:name``. A grants step
    writes only to a function or agent the import created."""
    return BundleApplier(
        uow=_FakeUow(),
        ctx=_IMPORTER_CTX,
        pod_id=_UUID,
        user_id=_UUID,
        bundle_root=root,
        created=CreatedParts(list(made)),
    )


def _patch_grant_layer(monkeypatch) -> dict:
    """Stub the shared authorization grant functions (imported lazily inside the
    applier) and record the calls. Returns the recorder dict."""
    calls: dict = {}

    async def _hold(*_args, **_kwargs) -> None:
        return None

    monkeypatch.setattr(
        "app.modules.connectors.contracts.bundles.hold_grants_until_declared", _hold
    )
    monkeypatch.setattr(
        "app.core.authorization.pending_grants.lock_grantee_pending_keys", _hold
    )

    def _validate(grants):
        calls["validated"] = list(grants)

    async def _normalize(session, *, pod_id, grants):
        calls["normalized"] = list(grants)
        calls["normalize_pod_id"] = pod_id
        return ["NORMALIZED"]

    async def _replace(
        session,
        *,
        ctx,
        pod_id,
        grantee_type,
        grantee_id,
        grants,
        created_by_user_id,
        action,
    ):
        calls["replace"] = {
            "ctx": ctx,
            "grantee_type": grantee_type,
            "grantee_id": grantee_id,
            "grants": grants,
            "created_by_user_id": created_by_user_id,
        }

    monkeypatch.setattr(
        "app.core.authorization.grants.validate_pod_resource_grant_permissions",
        _validate,
    )
    monkeypatch.setattr(
        "app.core.authorization.grants.normalize_pod_resource_grants", _normalize
    )
    monkeypatch.setattr(
        "app.core.authorization.grants.replace_grantee_resource_grants", _replace
    )

    # The `/memory` folder and grant the MEMORY toolset implies. A separate
    # collaborator with its own datastore call, recorded here rather than run:
    # the stubs above hand back sentinel strings, and the real one reads
    # `.resource_id` off what `normalize` returns.
    async def _sync_memory(uow, *, pod_id, agent_id, toolsets, ctx, created_by_user_id):
        calls.setdefault("memory_sync", []).append(
            {"agent_id": agent_id, "toolsets": list(toolsets or [])}
        )

    monkeypatch.setattr(f"{_AGENTS}.sync_agent_memory_grant", _sync_memory)
    return calls


def test_grants_from_payload_parses_and_skips_invalid():
    from app.core.authorization.context import ResourceType

    grants = _grants_from_payload(
        {
            "permissions": {
                "grants": [
                    {
                        "resource_type": "datastore_table",
                        "resource_name": "tickets",
                        "permission_ids": [
                            "datastore.record.read",
                            "datastore.record.write",
                        ],
                    },
                    # Unknown resource_type -> skipped, not fatal.
                    {"resource_type": "nonsense", "resource_name": "x"},
                    # Missing resource_name -> skipped.
                    {"resource_type": "function", "permission_ids": []},
                ]
            }
        }
    )
    assert len(grants) == 1
    assert grants[0].resource_type == ResourceType.DATASTORE_TABLE
    assert grants[0].resource_name == "tickets"
    assert grants[0].permission_ids == [
        "datastore.record.read",
        "datastore.record.write",
    ]


def test_grants_from_payload_accepts_bare_grants_list():
    from app.core.authorization.context import ResourceType

    grants = _grants_from_payload(
        {
            "grants": [
                {
                    "resource_type": "function",
                    "resource_name": "triage",
                    "permission_ids": ["function.execute"],
                }
            ]
        }
    )
    assert len(grants) == 1
    assert grants[0].resource_type == ResourceType.FUNCTION
    assert _grants_from_payload({}) == []


class FakeAgentService:
    class _Agent:
        id = _AGENT_ID
        # Named, like the entity this stands in for. An email surface's address
        # is built from the agent's *name*, so a nameless stub silently minted
        # the pod-assistant form and any assertion about the address was really
        # asserting the fake's own gap.
        name = "Reporter"

    async def get_agent(self, uow, *, pod_id, name, ctx=None):
        return self._Agent()


def _patch_agent_lookup(monkeypatch) -> FakeAgentService:
    double = FakeAgentService()
    monkeypatch.setattr(f"{_AGENTS}.get_agent", double.get_agent)
    return double


async def test_agent_grants_step_applies_grants(tmp_path, monkeypatch):
    root = tmp_path / "bundle"
    _write(
        root / "agents" / "support" / "support.json",
        {
            "name": "support",
            "permissions": {
                "grants": [
                    {
                        "resource_type": "function",
                        "resource_name": "triage",
                        "permission_ids": ["function.execute"],
                    }
                ]
            },
        },
    )
    _patch_agent_lookup(monkeypatch)
    calls = _patch_grant_layer(monkeypatch)

    await _grant_applier(root, made=("AGENT:support",)).apply_step(
        _step(StepKind.AGENT_GRANTS, "support", action=StepAction.UPDATE)
    )

    assert calls["replace"]["grantee_type"] == "AGENT"
    assert calls["replace"]["grantee_id"] == _AGENT_ID
    assert calls["replace"]["grants"] == ["NORMALIZED"]
    # Bounded by the importer: the writer checks what they could confer.
    assert calls["replace"]["ctx"] is _IMPORTER_CTX


_FUNCTION_ID = uuid4()


class FakeFunctionLookup:
    class _Function:
        id = _FUNCTION_ID

    async def get_function(
        self, uow, *, pod_id, name, user_id, ctx=None, include_code=True
    ):
        return self._Function()


async def test_an_imported_agent_carries_the_toolsets_its_grant_is_derived_from(
    tmp_path, monkeypatch
):
    """The applier hands the service the toolsets; the service derives from them.

    The `/memory` derivation used to live only in the agent HTTP controller, so
    an agent created straight through the service -- which is what this applier
    does -- got MEMORY in its toolsets and no folder to write to. Dormant until
    MEMORY became a default for new agents (#476), and then fatal: exporting a
    pod and importing it back died on `Unknown resource name(s): folder:/memory`.

    The floor now lives in `AgentService.create_agent` (see
    `app.modules.agent.services.agent_memory_grant`), so what is left for the applier to get
    right is passing the toolsets through at all -- without them the service has
    nothing to derive from and the same bug returns by a different route.
    """
    root = tmp_path / "bundle"
    _write(
        root / "agents" / "reporter" / "reporter.json",
        {"name": "reporter", "instruction": "Report.", "toolsets": ["MEMORY"]},
    )
    seen: dict = {}

    class _CreatingAgentService:
        """A pod that does not have this agent yet -- an import's own case."""

        async def get_agent(self, uow, *, pod_id, name, ctx=None):
            return None

        async def create_agent(self, uow, **kwargs):
            seen.update(kwargs)
            return FakeAgentService._Agent()

    creating = _CreatingAgentService()
    monkeypatch.setattr(f"{_AGENTS}.get_agent", creating.get_agent)
    monkeypatch.setattr(f"{_AGENTS}.create_agent", creating.create_agent)
    _patch_grant_layer(monkeypatch)

    await _grant_applier(root).apply_step(
        _step(StepKind.AGENT, "reporter", action=StepAction.CREATE)
    )

    assert [str(toolset) for toolset in (seen.get("toolsets") or [])] == [
        str(AgentToolset.MEMORY)
    ]
    # ...and a ctx, without which the service skips the derivation entirely.
    assert seen.get("ctx") is not None


def _agent_writes(tmp_path, monkeypatch) -> tuple[Path, list[dict[str, object]]]:
    """A bundled `support` agent, a pod that has one, and every write to it."""
    root = tmp_path / "bundle"
    _write(
        root / "agents" / "support" / "support.json",
        {"name": "support", "instruction": "The bundle's words."},
    )
    _patch_agent_lookup(monkeypatch)
    written: list[dict[str, object]] = []

    async def _written(uow, **kwargs):
        written.append(kwargs)

    monkeypatch.setattr(f"{_AGENTS}.create_agent", _written)
    monkeypatch.setattr(f"{_AGENTS}.update_agent", _written)
    return root, written


async def test_an_agent_someone_else_made_is_kept_and_said_so(tmp_path, monkeypatch):
    """Planned missing, here when its step runs: made between the plan and
    now. Its instructions, toolsets and runtime are its maker's, so the step
    writes nothing and is skipped with the reason."""
    root, written = _agent_writes(tmp_path, monkeypatch)
    created = CreatedParts()

    with pytest.raises(PartKeptError, match="kept as it is"):
        await _applier(root, created=created).apply_step(
            _step(StepKind.AGENT, "support")
        )

    assert written == []
    assert not created.made(StepKind.AGENT, "support")


async def test_an_agent_this_import_made_before_a_crash_is_its_own(
    tmp_path, monkeypatch
):
    """Interrupted after its write committed and before its checkpoint: the
    step runs again, finds the agent, and counts it as made here, so its
    grants step still writes."""
    root, written = _agent_writes(tmp_path, monkeypatch)
    created = CreatedParts()

    await _applier(root, created=created, resumed=True).apply_step(
        _step(StepKind.AGENT, "support")
    )

    assert written == []
    assert created.made(StepKind.AGENT, "support")


async def test_a_grants_step_leaves_alone_an_agent_this_import_did_not_make(
    tmp_path, monkeypatch
):
    """The bundle's grant list would replace its access whole."""
    root = tmp_path / "bundle"
    _write(
        root / "agents" / "support" / "support.json",
        {"name": "support", "permissions": {"grants": []}},
    )
    _patch_agent_lookup(monkeypatch)
    calls = _patch_grant_layer(monkeypatch)

    with pytest.raises(PartKeptError, match="access is kept"):
        await _grant_applier(root).apply_step(
            _step(StepKind.AGENT_GRANTS, "support", action=StepAction.CREATE)
        )

    assert calls == {}


async def test_the_grants_step_puts_the_derived_memory_grant_back(
    tmp_path, monkeypatch
):
    """The bundle's grant list replaces every grant the agent holds.

    So a derived grant applied at create time is the first thing the deferred
    step wipes. The controller has the same ordering problem on its permissions
    endpoint and solves it the same way -- re-derive afterwards, from the agent
    as saved rather than from the request.
    """
    root = tmp_path / "bundle"
    _write(
        root / "agents" / "support" / "support.json",
        {
            "name": "support",
            "permissions": {
                "grants": [
                    {
                        "resource_type": "function",
                        "resource_name": "triage",
                        "permission_ids": ["function.execute"],
                    }
                ]
            },
        },
    )
    _patch_agent_lookup(monkeypatch)
    calls = _patch_grant_layer(monkeypatch)

    await _grant_applier(root, made=("AGENT:support",)).apply_step(
        _step(StepKind.AGENT_GRANTS, "support", action=StepAction.UPDATE)
    )

    assert calls["replace"]["grants"] == ["NORMALIZED"]
    assert calls.get("memory_sync"), (
        "the grants step replaced every grant without re-deriving memory's"
    )


async def test_a_grant_naming_something_the_pod_lacks_fails_terminally(
    tmp_path, monkeypatch
):
    """The applier propagates a grant failure rather than swallowing it.

    Scoped deliberately, and narrower than it first looks. The grant layer is
    stubbed here, so this does **not** cover the type the raise site now uses --
    that is asserted against the real functions in
    `pod/tests/unit/test_core_authorization_permissions.py`, which fails if
    `resolve_resource_ids_by_names` goes back to `fastapi.HTTPException`.

    What this covers is the applier's own half: that whatever grant resolution
    raises reaches the caller with its message intact. Both halves are needed.
    The pod bundle handlers branch on `DomainError` to mark an import FAILED
    with the real reason; anything else is called transient, re-raised, and
    retried by streaq against inputs that cannot change -- which is how an
    import naming a folder the target pod did not have came back as "Apply
    failed due to a transient error", with `Unknown resource name(s):
    folder:/memory` logged at DEBUG and never shown.
    """
    root = tmp_path / "bundle"
    _write(
        root / "agents" / "support" / "support.json",
        {
            "name": "support",
            "permissions": {
                "grants": [
                    {
                        "resource_type": "folder",
                        "resource_name": "/memory",
                        "permission_ids": ["folder.write"],
                    }
                ]
            },
        },
    )
    _patch_agent_lookup(monkeypatch)
    _patch_grant_layer(monkeypatch)

    async def _unresolvable(session, *, pod_id, grants):
        raise BadRequestError(
            "Unknown resource name(s): folder:/memory",
            code="UNKNOWN_RESOURCE_NAME",
        )

    monkeypatch.setattr(
        "app.core.authorization.grants.normalize_pod_resource_grants", _unresolvable
    )

    with pytest.raises(DomainError) as raised:
        await _grant_applier(root, made=("AGENT:support",)).apply_step(
            _step(StepKind.AGENT_GRANTS, "support", action=StepAction.UPDATE)
        )

    # The reason has to survive, or the import reports nothing usable.
    assert "folder:/memory" in str(raised.value)
    assert raised.value.status_code == 400


async def test_function_grants_are_a_deferred_step(tmp_path, monkeypatch):
    """Function grants apply from their own late step, like agent grants.

    They used to be written inline by the FUNCTION step's runner, which runs
    before agents, apps, and files — so a function granted a folder or another
    function that the same bundle creates was resolving names that did not exist
    yet, and lost the grant.
    """
    root = tmp_path / "bundle"
    _write(
        root / "functions" / "maybe_rewrite_lesson" / "maybe_rewrite_lesson.json",
        {
            "name": "maybe_rewrite_lesson",
            "permissions": {
                "grants": [
                    {
                        "resource_type": "function",
                        "resource_name": "write_lesson",
                        "permission_ids": ["function.execute"],
                    }
                ]
            },
        },
    )
    monkeypatch.setattr(f"{_FUNCTIONS}.get_function", FakeFunctionLookup().get_function)
    invalidated: dict = {}

    async def _invalidate(*, pod_id, function_id):
        invalidated["function_id"] = function_id

    # On the contract the applier imports, not on the service module behind it:
    # `workspace/contracts/tooling.py` binds the name at import time, so patching
    # the service module is a patch nothing reads. It only worked while the
    # applier reached this through `app/composition/pod_bundle_apps.py`, whose
    # own import was deferred to the call.
    monkeypatch.setattr(
        "app.modules.workspace.contracts.tooling."
        "invalidate_function_workspace_env_cache",
        _invalidate,
    )
    calls = _patch_grant_layer(monkeypatch)

    await _grant_applier(root, made=("FUNCTION:maybe_rewrite_lesson",)).apply_step(
        _step(
            StepKind.FUNCTION_GRANTS, "maybe_rewrite_lesson", action=StepAction.UPDATE
        )
    )

    assert calls["replace"]["grantee_type"] == "FUNCTION"
    assert calls["replace"]["grantee_id"] == _FUNCTION_ID
    assert calls["replace"]["grants"] == ["NORMALIZED"]
    # A grant change alters the env the function's workspace tools run with.
    assert invalidated["function_id"] == _FUNCTION_ID


# --- workflows + schedules ---------------------------------------------------


class FakeWorkflowOperations:
    def __init__(self):
        self.created = []

    async def workflow_exists(self, uow, *, pod_id, name, ctx=None):
        return False

    async def create_workflow(self, uow, **kwargs):
        self.created.append(kwargs["name"])

    def patch(self, monkeypatch) -> "FakeWorkflowOperations":
        monkeypatch.setattr(f"{_WORKFLOWS}.workflow_exists", self.workflow_exists)
        monkeypatch.setattr(f"{_WORKFLOWS}.create_workflow", self.create_workflow)
        return self


async def test_workflow_apply_creates_when_absent(tmp_path, monkeypatch):
    root = tmp_path / "bundle"
    _write(
        root / "workflows" / "score_flow" / "score_flow.json",
        {
            "name": "score_flow",
            "start": {"type": "MANUAL"},
            "nodes": [{"id": "n", "type": "END"}],
            "edges": [],
        },
    )
    fake = FakeWorkflowOperations().patch(monkeypatch)
    await _grant_applier(root).apply_step(_step(StepKind.WORKFLOW, "score_flow"))
    # Regression: an absent workflow must not be read as "exists".
    assert fake.created == ["score_flow"]


class FakeScheduleOperations:
    def __init__(self):
        self.created = []

    async def get_schedule_by_name(self, uow, *, pod_id, name, ctx=None):
        return None

    async def create_schedule(self, uow, schedule, *, ctx=None):
        self.created.append(schedule)

    def patch(self, monkeypatch) -> "FakeScheduleOperations":
        monkeypatch.setattr(
            f"{_SCHEDULES}.get_schedule_by_name", self.get_schedule_by_name
        )
        monkeypatch.setattr(f"{_SCHEDULES}.create_schedule", self.create_schedule)
        return self


@pytest.mark.parametrize(
    ("is_active", "created_active"), [(False, False), (True, True), (None, True)]
)
async def test_a_paused_schedule_is_imported_paused(
    tmp_path, monkeypatch, is_active, created_active
):
    """A schedule the bundle carries paused was created live and fired in the
    new pod. It is now created off, so it is never live (firing, arming and
    table watching all select active rows only), with no update after."""
    root = tmp_path / "bundle"
    manifest = {
        "name": "nightly",
        "schedule_type": "TIME",
        "workflow_name": "score_flow",
        "config": {"cron": "0 2 * * *"},
    }
    if is_active is not None:
        manifest["is_active"] = is_active
    _write(root / "schedules" / "nightly" / "nightly.json", manifest)
    fake = FakeScheduleOperations().patch(monkeypatch)

    await _grant_applier(root).apply_step(_step(StepKind.SCHEDULE, "nightly"))

    assert len(fake.created) == 1
    assert fake.created[0].is_active is created_active


async def test_schedule_apply_maps_manifest_to_entity(tmp_path, monkeypatch):
    root = tmp_path / "bundle"
    _write(
        root / "schedules" / "nightly" / "nightly.json",
        {
            "name": "nightly",
            "schedule_type": "TIME",
            "workflow_name": "score_flow",
            "config": {"cron": "0 2 * * *"},
        },
    )
    fake = FakeScheduleOperations().patch(monkeypatch)
    await _grant_applier(root).apply_step(_step(StepKind.SCHEDULE, "nightly"))
    assert len(fake.created) == 1
    entity = fake.created[0]
    assert entity.name == "nightly"
    assert entity.schedule_type.value == "TIME"
    assert entity.workflow_name == "score_flow"
    assert entity.config == {"cron": "0 2 * * *"}


async def test_a_one_time_schedule_that_already_ran_is_left_out(tmp_path, monkeypatch):
    """A pod exported after its one-time schedule fired carries it; creating
    one in the past is refused, which used to fail the import half applied."""
    root = tmp_path / "bundle"
    _write(
        root / "schedules" / "launch" / "launch.json",
        {
            "name": "launch",
            "schedule_type": "TIME",
            "workflow_name": "score_flow",
            "config": {"scheduled_at": "2020-01-01T09:00:00"},
        },
    )
    _write(
        root / "schedules" / "later" / "later.json",
        {
            "name": "later",
            "schedule_type": "TIME",
            "workflow_name": "score_flow",
            "config": {"scheduled_at": "2999-01-01T09:00:00Z"},
        },
    )
    fake = FakeScheduleOperations().patch(monkeypatch)
    applier = _grant_applier(root)
    await applier.apply_step(_step(StepKind.SCHEDULE, "launch"))
    await applier.apply_step(_step(StepKind.SCHEDULE, "later"))
    assert [entity.name for entity in fake.created] == ["later"]


async def test_schedule_apply_carries_its_connector_and_trigger_fields(
    tmp_path, monkeypatch
):
    """The pod connector rides by slug -- portable as it stands, no account
    variable to fill -- with the trigger and filter fields that were once
    dropped on apply."""
    root = tmp_path / "bundle"
    _write(
        root / "schedules" / "on_ticket" / "on_ticket.json",
        {
            "name": "on_ticket",
            "schedule_type": "WEBHOOK",
            "config": {},
            "pod_connector": "jira",
            "connector_trigger_id": "jira_new_issue",
            "filter_instruction": "only urgent tickets",
            "filter_output_schema": {"type": "object"},
        },
    )
    fake = FakeScheduleOperations().patch(monkeypatch)
    await _grant_applier(root).apply_step(_step(StepKind.SCHEDULE, "on_ticket"))

    assert len(fake.created) == 1
    entity = fake.created[0]
    assert entity.pod_connector_slug == "jira"
    assert entity.connector_trigger_id == "jira_new_issue"
    assert entity.filter_instruction == "only urgent tickets"
    assert entity.filter_output_schema == {"type": "object"}


def _account_schedule(root: Path) -> None:
    _write(
        root / "schedules" / "on_ticket" / "on_ticket.json",
        {
            "name": "on_ticket",
            "schedule_type": "WEBHOOK",
            "config": {},
            "account_id": "${on_ticket_account}",
            "connector_trigger_id": "jira_new_issue",
        },
    )


async def test_a_bundled_schedule_naming_an_account_listens_through_its_connector(
    tmp_path, monkeypatch
):
    """A bundle from before pod connectors pins a raw account. Deprecated, and
    still imported: the account becomes the pod connector serving it to the
    importer, and the import says so."""
    root = tmp_path / "bundle"
    _account_schedule(root)
    fake = FakeScheduleOperations().patch(monkeypatch)
    account_id = uuid4()
    asked = []

    async def serving(_uow, _ctx, *, pod_id, account_id):
        asked.append((pod_id, account_id))
        return SimpleNamespace(slug="jira", pod_account_id=uuid4())

    monkeypatch.setattr(
        "app.modules.connectors.contracts.pod_connectors.pod_connector_for_account",
        serving,
    )
    warnings: list[str] = []
    applier = _applier(
        root, replacements={"on_ticket_account": str(account_id)}, warnings=warnings
    )

    await applier.apply_step(_step(StepKind.SCHEDULE, "on_ticket"))

    assert asked == [(_UUID, account_id)]
    [created] = fake.created
    assert created.pod_connector_slug == "jira"
    assert any("deprecated" in warning for warning in warnings)


async def test_a_bundled_schedule_with_no_account_given_is_left_out(
    tmp_path, monkeypatch
):
    """Without an account there is nothing for it to listen through: it is left
    out and said so, rather than failing the whole import."""
    root = tmp_path / "bundle"
    _account_schedule(root)
    fake = FakeScheduleOperations().patch(monkeypatch)
    warnings: list[str] = []
    applier = _applier(root, replacements={"on_ticket_account": ""}, warnings=warnings)

    await applier.apply_step(_step(StepKind.SCHEDULE, "on_ticket"))

    assert fake.created == []
    assert any("on_ticket" in warning for warning in warnings)


async def test_schedule_apply_round_trips_a_pod_default_target(tmp_path, monkeypatch):
    """An exported Lem schedule has to import back as one.

    The assistant has no agent row, so an export cannot record an `agent_id`
    for it — it records the selector under `agent_name`, and this is the half
    that turns that back into a target. `instruction` rides in the same
    allow-list, and without it the create path would refuse the schedule the
    export came from.
    """
    root = tmp_path / "bundle"
    _write(
        root / "schedules" / "overnight" / "overnight.json",
        {
            "name": "overnight",
            "schedule_type": "TIME",
            "agent_name": "POD_DEFAULT",
            "config": {"cron": "0 9 * * *"},
            "instruction": "Check the overnight queue.",
        },
    )
    fake = FakeScheduleOperations().patch(monkeypatch)
    await _grant_applier(root).apply_step(_step(StepKind.SCHEDULE, "overnight"))

    assert len(fake.created) == 1
    entity = fake.created[0]
    assert entity.agent_name == "POD_DEFAULT"
    assert entity.instruction == "Check the overnight queue."


async def test_an_exported_schedule_imports_rather_than_being_left_out(
    tmp_path, monkeypatch
):
    """Exported from the API's own response, imported by the real applier.

    The response carries the deprecated `account_id` as null. The exporter
    copied it through, and the applier read any `account_id` key as a schedule
    from before pod connectors with no account given -- so every schedule an
    export wrote was left out of its import, with a warning about an account
    nobody had named. It also dropped `include_outside_rows`.
    """
    from datetime import UTC, datetime

    from app.modules.schedule.contracts import ScheduleResponse
    from lemma_pod_bundle.normalize import _normalize_schedule_payload

    now = datetime.now(UTC)
    response = ScheduleResponse.model_validate(
        {
            "id": uuid4(),
            "pod_id": uuid4(),
            "user_id": uuid4(),
            "name": "new_leads",
            "schedule_type": "DATASTORE",
            "agent_id": uuid4(),
            "agent_name": "triage",
            "workflow_id": None,
            "config": {"table_name": "leads", "operations": ["INSERT"]},
            "instruction": "Triage the new lead.",
            "connector_trigger_id": None,
            "filter_instruction": None,
            "filter_output_schema": None,
            "include_outside_rows": True,
            "visibility": "POD",
            "is_active": True,
            "is_internal": False,
            "created_at": now,
            "updated_at": now,
            "next_fire_at": now,
        }
    )
    root = tmp_path / "bundle"
    _write(
        root / "schedules" / "new_leads" / "new_leads.json",
        _normalize_schedule_payload(response.model_dump(mode="json")),
    )
    fake = FakeScheduleOperations().patch(monkeypatch)
    warnings: list[str] = []

    await _applier(root, warnings=warnings).apply_step(
        _step(StepKind.SCHEDULE, "new_leads")
    )

    assert warnings == []
    assert len(fake.created) == 1
    assert fake.created[0].include_outside_rows is True


# --- surfaces (connectors) ---------------------------------------------------


class FakeSurfaceService:
    def __init__(self, existing=None, existing_mailbox=None):
        self._existing = existing
        self._existing_mailbox = existing_mailbox
        self.created: dict | None = None
        self.updated: dict | None = None

    async def get_surface_by_name_in_pod(self, *, pod_id, name):
        from app.modules.agent_surfaces.domain.errors import AgentSurfaceNotFoundError

        if self._existing is None:
            raise AgentSurfaceNotFoundError(name)
        return self._existing

    async def create_surface(
        self,
        *,
        pod_id,
        agent_id,
        platform,
        name,
        config,
        credential_mode,
        pod_connector_slug,
        surface_identity_email=None,
        contacts_chosen=None,
        ctx=None,
    ):
        from types import SimpleNamespace
        from uuid import uuid4 as _uuid4

        self.created = {
            "platform": platform.value,
            "name": name,
            "agent_id": agent_id,
            "pod_connector_slug": pod_connector_slug,
            "credential_mode": credential_mode,
            "surface_identity_email": surface_identity_email,
            "config": config,
        }
        return SimpleNamespace(id=_uuid4(), config=config)

    async def create_surface_minting_address(self, *, agent_id, agent_name, **kwargs):
        """What the applier calls, routed through the real minting function.

        Delegating straight to `create_surface` was simpler and tested nothing:
        it skipped the whole email branch, so a bundle importing a Resend
        surface exercised no more of the code than a Slack one did. The real
        function decides the name and whether to adopt an existing mailbox,
        which is exactly the part the applier depends on and the part that
        broke.

        The agent arrives as an id and a name, as it now does through
        `agent_surfaces/contracts/provisioning.py::create_surface`: the entity
        used to travel this far so two `getattr` calls could take it apart here.
        """
        from types import SimpleNamespace

        from app.modules.agent_surfaces.services.email_surface_provisioning import (
            create_surface_on_minted_address,
        )

        session = SimpleNamespace(begin_nested=_null_savepoint)
        return await create_surface_on_minted_address(
            self,
            SimpleNamespace(session=session),
            agent_id=agent_id,
            agent_name=agent_name,
            **kwargs,
        )

    async def resend_surface_for_agent(self, *, pod_id, agent_id):
        """The mailbox this agent already holds — an agent has one from birth."""
        return self._existing_mailbox

    async def update_surface(self, **kwargs):
        from types import SimpleNamespace

        self.updated = kwargs
        return SimpleNamespace(id=kwargs.get("surface_id"), config=None)


def _patch_surface_operations(monkeypatch, service) -> None:
    """Bind the surface operations the applier names to a stand-in service.

    The double stays service-shaped because one of its methods routes through
    the real address-minting function -- the part the applier depends on -- so
    these adapters do what the contract does and nothing more.
    """
    from app.modules.agent_surfaces.domain.errors import AgentSurfaceNotFoundError

    async def _get(uow, *, pod_id, name):
        try:
            return await service.get_surface_by_name_in_pod(pod_id=pod_id, name=name)
        except AgentSurfaceNotFoundError:
            return None

    async def _create(uow, **kwargs):
        return await service.create_surface_minting_address(**kwargs)

    async def _update(uow, **kwargs):
        return await service.update_surface(**kwargs)

    monkeypatch.setattr(f"{_SURFACES}.get_surface_by_name", _get)
    monkeypatch.setattr(f"{_SURFACES}.create_surface", _create)
    monkeypatch.setattr(f"{_SURFACES}.update_surface", _update)


def _null_savepoint():
    """A savepoint that does nothing, for a fake with no real transaction."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _cm():
        yield

    return _cm()


async def test_surface_apply_binds_the_pod_connector_the_bundle_names(
    tmp_path, monkeypatch
):
    """A bundle's surface names the importing pod's connector by slug; the
    account behind it is that pod's, and none travels in the bundle."""
    root = tmp_path / "bundle"
    _write(
        root / "surfaces" / "slack" / "slack.json",
        {
            "name": "slack",
            "platform": "SLACK",
            "pod_connector": "support-slack",
            "is_enabled": True,
        },
    )
    surface_fake = FakeSurfaceService()
    _patch_surface_operations(monkeypatch, surface_fake)
    _patch_agent_lookup(monkeypatch)
    applier = _applier(root)
    await applier.apply_step(_step(StepKind.SURFACE, "slack"))

    assert surface_fake.created is not None
    assert surface_fake.created["platform"] == "SLACK"
    assert surface_fake.created["pod_connector_slug"] == "support-slack"
    assert surface_fake.updated is None  # created, not updated


def _account_surface(root: Path) -> None:
    """A surface exported before pod connectors, naming its account."""
    _write(
        root / "surfaces" / "slack" / "slack.json",
        {"name": "slack", "platform": "SLACK", "account_id": "${slack_account}"},
    )


async def test_a_bundled_surface_naming_an_account_runs_as_its_connector(
    tmp_path, monkeypatch
):
    """Translated as a schedule's is: the account the importer gave becomes
    the pod connector serving it to them, and the import says so. It used to
    be dropped without a word, while lemma-cli's import warned."""
    root = tmp_path / "bundle"
    _account_surface(root)
    account_id = uuid4()
    asked = []

    async def serving(_uow, _ctx, *, pod_id, account_id):
        asked.append((pod_id, account_id))
        return SimpleNamespace(slug="support-slack", pod_account_id=uuid4())

    monkeypatch.setattr(
        "app.modules.connectors.contracts.pod_connectors.pod_connector_for_account",
        serving,
    )
    surface_fake = FakeSurfaceService()
    _patch_surface_operations(monkeypatch, surface_fake)
    warnings: list[str] = []
    applier = _applier(
        root, replacements={"slack_account": str(account_id)}, warnings=warnings
    )

    await applier.apply_step(_step(StepKind.SURFACE, "slack"))

    assert asked == [(_UUID, account_id)]
    assert surface_fake.created is not None
    assert surface_fake.created["pod_connector_slug"] == "support-slack"
    assert any("deprecated" in w and "support-slack" in w for w in warnings)


async def test_a_surface_the_pod_has_is_kept_as_it_is(tmp_path, monkeypatch):
    """Nothing is written over its settings, and the account its bundled copy
    names is not turned into a pod connector it would never use."""
    root = tmp_path / "bundle"
    _account_surface(root)
    asked = []

    async def serving(_uow, _ctx, *, pod_id, account_id):
        asked.append(account_id)
        return SimpleNamespace(slug="support-slack", pod_account_id=uuid4())

    monkeypatch.setattr(
        "app.modules.connectors.contracts.pod_connectors.pod_connector_for_account",
        serving,
    )
    surface_fake = FakeSurfaceService(existing=SimpleNamespace(id=uuid4(), config={}))
    _patch_surface_operations(monkeypatch, surface_fake)
    warnings: list[str] = []
    applier = _applier(
        root, replacements={"slack_account": str(uuid4())}, warnings=warnings
    )

    with pytest.raises(PartKeptError):
        await applier.apply_step(_step(StepKind.SURFACE, "slack"))

    assert surface_fake.created is None
    assert surface_fake.updated is None
    assert asked == []
    assert warnings == []


async def test_the_mailbox_an_imported_agent_was_born_with_takes_the_bundle(
    tmp_path, monkeypatch
):
    """An agent is born with its email surface. When the import created the
    agent, the bundle's surface of that name is that mailbox -- the import's
    own -- and takes the bundle's settings rather than being kept."""
    root = tmp_path / "bundle"
    _write(
        root / "surfaces" / "resend-reporter" / "resend-reporter.json",
        {
            "name": "resend-reporter",
            "platform": "RESEND",
            "default_agent_name": "Reporter",
            "is_enabled": False,
        },
    )
    mailbox = SimpleNamespace(id=uuid4(), pod_id=_UUID, agent_id=_AGENT_ID, config={})
    surface_fake = FakeSurfaceService(existing=mailbox)
    _patch_surface_operations(monkeypatch, surface_fake)
    _patch_agent_lookup(monkeypatch)

    async def _settled_config(uow, **kwargs):
        return {"settled": True}

    monkeypatch.setattr(f"{_SURFACES}.apply_surface_config", _settled_config)
    created = CreatedParts(["AGENT:Reporter"])

    await _applier(root, created=created).apply_step(
        _step(StepKind.SURFACE, "resend-reporter")
    )

    assert surface_fake.created is None
    assert surface_fake.updated is not None
    assert surface_fake.updated["surface_id"] == mailbox.id
    assert surface_fake.updated["is_active"] is False
    assert created.made(StepKind.SURFACE, "resend-reporter")


async def test_a_bundled_surface_with_no_account_given_says_so(tmp_path, monkeypatch):
    """Without an account the surface still imports, on the platform's own
    bot -- and the import says that, rather than nothing."""
    root = tmp_path / "bundle"
    _account_surface(root)
    surface_fake = FakeSurfaceService()
    _patch_surface_operations(monkeypatch, surface_fake)
    warnings: list[str] = []
    applier = _applier(root, replacements={"slack_account": ""}, warnings=warnings)

    await applier.apply_step(_step(StepKind.SURFACE, "slack"))

    assert surface_fake.created is not None
    assert surface_fake.created["pod_connector_slug"] is None
    assert any("'slack'" in w and "own bot" in w for w in warnings)


async def test_a_whatsapp_reengage_template_survives_export_and_import(
    tmp_path, monkeypatch
):
    """Exported by the real exporter, imported by the real applier.

    The exporter's normaliser kept channels, identity and the Telegram app and
    dropped everything else, so an imported WhatsApp surface lost the template
    a closed 24-hour window is reopened with -- and refused every message to a
    member who had not written in a day.
    """
    from types import SimpleNamespace

    from app.modules.agent_surfaces.domain.entities import (
        AgentSurfaceEntity,
        SurfaceConfig,
        SurfacePlatform,
    )
    from app.modules.agent_surfaces.domain.surface_config import (
        ReengageTemplate,
        SurfaceWhatsAppConfig,
    )
    from app.modules.pod_bundle.infrastructure.exporter_surfaces import (
        export_surfaces,
    )

    exported = AgentSurfaceEntity.create(
        pod_id=uuid4(),
        surface_type=SurfacePlatform.WHATSAPP,
        name="support_line",
        agent_id=uuid4(),
        config=SurfaceConfig(
            whatsapp=SurfaceWhatsAppConfig(
                reengage_template="lemma_reengage", language="pt_BR"
            )
        ),
    )

    async def _list(uow, *, pod_id):
        return [exported]

    monkeypatch.setattr(f"{_SURFACES}.list_surfaces", _list)
    root = tmp_path / "bundle"
    warnings: list[str] = []
    await export_surfaces(root, SimpleNamespace(session=object()), uuid4(), warnings)
    assert warnings == []

    surface_fake = FakeSurfaceService()
    _patch_surface_operations(monkeypatch, surface_fake)
    _patch_agent_lookup(monkeypatch)
    await _applier(root).apply_step(_step(StepKind.SURFACE, "support_line"))

    assert surface_fake.created is not None
    imported = surface_fake.created["config"]
    assert imported.whatsapp.template() == ReengageTemplate(
        name="lemma_reengage", language="pt_BR"
    )


async def test_a_surface_whose_app_is_not_deployed_imports_without_it(
    tmp_path, monkeypatch
):
    """Apps import before surfaces but may still be building; the server
    refuses a surface naming an app that is not deployed, so the import leaves
    the setting out and says so rather than failing."""
    root = tmp_path / "bundle"
    _write(
        root / "surfaces" / "desk" / "desk.json",
        {
            "name": "desk",
            "platform": "SLACK",
            "config": {"slack": {"app_name": "dash"}},
        },
    )

    async def _not_ready(*, uow, pod_id, app_name, ctx=None):
        return None

    monkeypatch.setattr(
        "app.modules.apps.contracts.get_ready_pod_app_by_name", _not_ready
    )
    surface_fake = FakeSurfaceService()
    _patch_surface_operations(monkeypatch, surface_fake)
    _patch_agent_lookup(monkeypatch)
    warnings: list[str] = []

    await _applier(root, warnings=warnings).apply_step(_step(StepKind.SURFACE, "desk"))

    assert surface_fake.created is not None
    assert surface_fake.created["config"].slack.app_name in (None, "")
    assert any("'dash'" in w for w in warnings)


async def test_whom_a_surface_answers_survives_export_and_import(tmp_path, monkeypatch):
    """Exported by the real exporter, imported by the real applier.

    The export records everything whom the surface answers; the import applies
    only what narrows it. A bot that answered only members in its groups still
    does, but one that answered contacts or wrote first comes back doing
    neither, with a note: opening a surface to strangers is the importing
    pod's decision, as it is for a function (`functions_open_to_contacts`).
    """
    from types import SimpleNamespace

    from app.modules.agent_surfaces.contracts import SurfaceCreateRequest
    from app.modules.agent_surfaces.domain.entities import (
        AgentSurfaceEntity,
        SurfaceConfig,
        SurfaceGroupPolicy,
        SurfacePlatform,
        SurfaceSendPolicy,
    )
    from app.modules.agent_surfaces.domain.surface_config import (
        ContactAnswer,
        SurfaceContactPolicy,
    )
    from app.modules.pod_bundle.infrastructure.exporter_surfaces import (
        export_surfaces,
    )
    from lemma_pod_bundle import load_resource_payload
    from lemma_pod_bundle.apply_fields import SURFACE_APPLY_FIELDS

    exported = AgentSurfaceEntity.create(
        pod_id=uuid4(),
        surface_type=SurfacePlatform.TELEGRAM,
        name="desk",
        agent_id=uuid4(),
        config=SurfaceConfig(
            groups=SurfaceGroupPolicy(answers_outsiders=False),
            send_policy=SurfaceSendPolicy(allow_send=True),
            contacts=SurfaceContactPolicy(
                answer=ContactAnswer.KNOWN, looked_after_by=uuid4()
            ),
        ),
    )

    async def _list(uow, *, pod_id):
        return [exported]

    monkeypatch.setattr(f"{_SURFACES}.list_surfaces", _list)
    root = tmp_path / "bundle"
    warnings: list[str] = []
    await export_surfaces(root, SimpleNamespace(session=object()), uuid4(), warnings)
    assert warnings == []

    # Whom it answers in private chats travels; who looks after them does not.
    payload = load_resource_payload(root / "surfaces" / "desk", "desk")
    request = SurfaceCreateRequest.model_validate(
        {
            "platform": payload["platform"],
            "name": payload["name"],
            **{k: v for k, v in payload.items() if k in SURFACE_APPLY_FIELDS},
        }
    )
    assert request.config.contacts.answer is ContactAnswer.KNOWN
    assert request.config.contacts.looked_after_by is None

    # Imported through the whole path, contacts included: nothing is opened,
    # so nobody is made to look after strangers' chats.
    surface_fake = FakeSurfaceService()
    _patch_surface_operations(monkeypatch, surface_fake)
    _patch_agent_lookup(monkeypatch)
    await _applier(root).apply_step(_step(StepKind.SURFACE, "desk"))

    assert surface_fake.created is not None
    imported = surface_fake.created["config"]
    assert imported.groups.answers_outsiders is False
    assert imported.send_policy.allow_send is False
    assert imported.contacts.answer is ContactAnswer.OFF
    assert imported.contacts.looked_after_by is None

    from lemma_pod_bundle import surfaces_open_to_outsiders

    notes = surfaces_open_to_outsiders(root)
    assert len(notes) == 2
    assert "answered known contacts" in notes[0]
    assert "write to people first" in notes[1]


def _patch_resend_minting(monkeypatch, surface_fake, *, pod_name="Acme"):
    """Wire a bundle apply at a deployment that has an inbound mail domain."""
    from app.modules.agent_surfaces.config import surface_settings
    from app.modules.agent_surfaces.services import email_surface_provisioning

    monkeypatch.setattr(surface_settings, "resend_inbound_domain", "ops.lemma.work")
    monkeypatch.setattr(
        email_surface_provisioning,
        "pod_name_for",
        AsyncMock(return_value=pod_name),
    )
    _patch_surface_operations(monkeypatch, surface_fake)
    _patch_agent_lookup(monkeypatch)


async def test_a_bundle_s_email_surface_gets_a_readable_address(tmp_path, monkeypatch):
    """The applier's own email path, which had no test at all.

    Its fake used to answer `create_surface_minting_address` by calling
    `create_surface` directly, so the entire minting branch — the name, the
    address, the adoption check — was skipped and a Resend bundle proved
    nothing a Slack one did not.
    """
    root = tmp_path / "bundle"
    _write(
        root / "surfaces" / "inbox" / "inbox.json",
        {
            "name": "inbox",
            "platform": "RESEND",
            "default_agent_name": "Reporter",
            "is_enabled": True,
        },
    )
    surface_fake = FakeSurfaceService()
    _patch_resend_minting(monkeypatch, surface_fake)

    await _applier(root).apply_step(_step(StepKind.SURFACE, "inbox"))

    assert surface_fake.created is not None
    assert surface_fake.created["platform"] == "RESEND"
    # Readable, and under the deployment's own domain — not `pod-<32 hex>@`.
    assert (
        surface_fake.created["surface_identity_email"] == "reporter.acme@ops.lemma.work"
    )


async def test_importing_a_named_surface_leaves_the_agent_s_mailbox_alone(
    tmp_path, monkeypatch
):
    """A bundle names its surfaces, and a name means "a distinct thing".

    Connecting email without a name adopts the mailbox the agent already holds
    — that is what "connect email" means from the UI. A bundle is not that: its
    upsert is keyed on the name it carries, so adopting here would quietly
    rewrite the agent's existing mailbox with the bundle's config and leave the
    surface the bundle actually declared uncreated.
    """
    from types import SimpleNamespace

    existing = SimpleNamespace(
        id=uuid4(), surface_identity_email="reporter.acme@x.test"
    )
    root = tmp_path / "bundle"
    _write(
        root / "surfaces" / "inbox" / "inbox.json",
        {"name": "inbox", "platform": "RESEND", "default_agent_name": "Reporter"},
    )
    surface_fake = FakeSurfaceService(existing_mailbox=existing)
    _patch_resend_minting(monkeypatch, surface_fake)

    await _applier(root).apply_step(_step(StepKind.SURFACE, "inbox"))

    assert surface_fake.created is not None, "the bundle's surface was never created"
    assert surface_fake.created["name"] == "inbox"
    assert surface_fake.updated is None, (
        "the agent's existing mailbox was rewritten instead"
    )


async def test_surface_apply_rejects_missing_platform(tmp_path, monkeypatch):
    """A surface manifest with no platform must fail loudly, not silently fall
    back to guessing the platform from the resource's directory name."""
    from app.modules.pod_bundle.domain.errors import PodBundleDomainError

    root = tmp_path / "bundle"
    _write(
        root / "surfaces" / "slack" / "slack.json",
        {"name": "slack", "pod_connector": "support-slack", "is_enabled": True},
    )
    _patch_surface_operations(monkeypatch, FakeSurfaceService())
    _patch_agent_lookup(monkeypatch)
    with pytest.raises(PodBundleDomainError, match="platform"):
        await _applier(root).apply_step(_step(StepKind.SURFACE, "slack"))


# --- account-binding validation on import ------------------------------------


async def test_an_explicitly_empty_grant_list_clears_the_target_s_grants(
    tmp_path, monkeypatch
):
    """`{"grants": []}` is a write meaning "this workload holds nothing".

    The exporter goes out of its way to keep it distinct from an absent
    `permissions` key ("leave the target's grants alone"), because collapsing
    the two lets an export silently change an imported workload's access. The
    applier discarded the distinction at the other end: it parsed the manifest
    first and returned on an empty list, so importing a bundle that says an
    agent holds nothing into a pod whose same-named agent holds something left
    those grants in place."""
    root = tmp_path / "bundle"
    _write(
        root / "agents" / "support" / "support.json",
        {"name": "support", "permissions": {"grants": []}},
    )
    _patch_agent_lookup(monkeypatch)
    calls = _patch_grant_layer(monkeypatch)

    await _grant_applier(root, made=("AGENT:support",)).apply_step(
        _step(StepKind.AGENT_GRANTS, "support", action=StepAction.UPDATE)
    )

    # The replace ran with nothing to write, which is what clears the row set;
    # `grants` on the call is the normalize stub's sentinel, so the empty input
    # is what the assertion has to look at.
    assert calls["replace"]["grantee_id"] == _AGENT_ID
    assert calls["normalized"] == []


async def test_an_agent_manifest_without_permissions_leaves_grants_alone(
    tmp_path, monkeypatch
):
    """The other half of the distinction: no `permissions` key is not a write."""
    root = tmp_path / "bundle"
    _write(root / "agents" / "support" / "support.json", {"name": "support"})
    _patch_agent_lookup(monkeypatch)
    calls = _patch_grant_layer(monkeypatch)

    await _grant_applier(root, made=("AGENT:support",)).apply_step(
        _step(StepKind.AGENT_GRANTS, "support", action=StepAction.UPDATE)
    )

    assert "replace" not in calls


async def test_an_unreadable_files_manifest_is_reported_not_silently_defaulted(
    tmp_path, monkeypatch
):
    """A malformed `.files.json` imports every file with default description,
    `visibility="POD"` and search on.

    POD is the conservative direction, so the import is not wrong -- but it is a
    silent default on a visibility field, and returning `{}` mutely left nobody
    with any way to know the bundle had said otherwise. Reported once for the
    manifest, not once per file it describes."""
    root = tmp_path / "bundle"
    (root / "files").mkdir(parents=True, exist_ok=True)
    (root / "files" / ".files.json").write_text("{ not json", encoding="utf-8")
    for name in ("guide.md", "notes.md"):
        (root / "files" / name).write_text("hi", encoding="utf-8")
    fake = FakeFileOperations().patch(monkeypatch)

    warnings: list[str] = []
    applier = _applier(root, warnings=warnings)
    await applier.apply_step(_file_step("guide.md", is_folder=False))
    await applier.apply_step(_file_step("notes.md", is_folder=False))

    assert len(fake.created_files) == 2
    assert len(warnings) == 1
    assert ".files.json" in warnings[0]


async def test_a_bundle_with_no_files_manifest_warns_about_nothing(
    tmp_path, monkeypatch
):
    """Absent is normal -- a bundle need not carry layout metadata at all."""
    root = tmp_path / "bundle"
    (root / "files").mkdir(parents=True, exist_ok=True)
    (root / "files" / "guide.md").write_text("hi", encoding="utf-8")
    fake = FakeFileOperations().patch(monkeypatch)

    warnings: list[str] = []
    await _applier(root, warnings=warnings).apply_step(
        _file_step("guide.md", is_folder=False)
    )

    assert fake.created_files == [("guide.md", b"hi", "/", "POD", True)]
    assert warnings == []
