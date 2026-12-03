"""A client-side import recorded as a bundle install; upgrade, uninstall, list.

The server's ``pod.bundle_installs`` facade is faked: the server decides what an
upgrade or uninstall may remove, so these tests give its plan and check the CLI
follows it.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from lemma_sdk.errors import LemmaAPIError, LemmaNotFoundError
from typer.testing import CliRunner

from lemma_cli.cli_app.pod_bundle import held_table_grants, import_pod_bundle
from lemma_cli.cli_app.pod_bundle_installs import (
    edited_parts,
    overwrite_note,
    record_install,
)
from lemma_cli.cli_core.app import app
from lemma_cli.cli_core.commands import pods
from tests.test_pod_bundle import FakeClient

pytestmark = pytest.mark.unit

runner = CliRunner()
POD_UUID = "11111111-1111-1111-1111-111111111111"


class FakeInstalls:
    """``pod.bundle_installs``, flattened (``pod_id`` first) like the fakes'."""

    def __init__(
        self, installed=None, plan_steps=None, record_error=None, replan_steps=None
    ):
        self.installed = installed
        self.plan_steps = plan_steps or []
        #: The plan from the second dry run on: the pod changed meanwhile.
        self.replan_steps = replan_steps
        self.record_error = record_error
        self.recorded: list[tuple[str, list[dict], str | None]] = []
        self.forgotten: list[tuple[str, list[dict]]] = []
        self.uninstalls: list[dict] = []
        self.claims: list[tuple[str, list[dict], bool]] = []

    def get(self, pod_id, key):
        if self.installed is None:
            raise LemmaNotFoundError(status_code=404, message="not installed")
        return self.installed

    def list(self, pod_id):
        return {"items": [dict(self.installed, parts=[])] if self.installed else []}

    def record_parts(self, pod_id, key, parts, *, version=None, digest=None, forget=()):
        if self.record_error:
            raise self.record_error
        if parts:
            self.recorded.append((key, list(parts), version))
        if forget:
            self.forgotten.append((key, list(forget)))
        return {"bundle_key": key}

    def claim_parts(self, pod_id, key, parts=(), *, all_adopted=False):
        self.claims.append((key, list(parts), all_adopted))
        return {
            "bundle_key": key,
            "parts": [
                {"kind": "FUNCTION", "name": "triage", "origin": "created"},
            ],
        }

    def uninstall(self, pod_id, key, *, drop_data=False, dry_run=False):
        self.uninstalls.append({"drop_data": drop_data, "dry_run": dry_run})
        planned = self.plan_steps
        if self.replan_steps is not None and len(self.uninstalls) > 1:
            planned = self.replan_steps
        steps = [
            dict(step, status="PLANNED" if dry_run else "DONE") for step in planned
        ]
        return {
            "bundle_key": key,
            "dry_run": dry_run,
            "completed": not dry_run,
            "steps": steps,
            "warnings": [],
        }


class Confirm:
    """Says ``answer`` to the removal question, noting what it was shown."""

    def __init__(self, answer: bool = True):
        self.answer = answer
        self.shown: list[list[str]] = []

    def __call__(self, labels):
        self.shown.append(list(labels))
        return self.answer


def _bundle(root: Path, *, version: str | None = "2.0.0") -> None:
    manifest: dict[str, object] = {"name": "Support Inbox"}
    if version:
        manifest["version"] = version
    (root / "pod.json").write_text(json.dumps(manifest), "utf-8")
    table = root / "tables" / "tickets"
    table.mkdir(parents=True)
    (table / "tickets.json").write_text(
        json.dumps({"name": "tickets", "columns": [{"name": "title", "type": "TEXT"}]}),
        "utf-8",
    )


def _client(installs: FakeInstalls, deleted: list[tuple[str, str]]) -> FakeClient:
    def deleter(kind):
        def delete(pod_id, name):
            deleted.append((kind, name))

        return delete

    return FakeClient(
        bundle_installs=installs,
        tables=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []},
            create=lambda pod_id, payload: {"name": "tickets"},
            delete=deleter("TABLE"),
        ),
        functions=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []}, delete=deleter("FUNCTION")
        ),
        agents=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []}, delete=deleter("AGENT")
        ),
        workflows=SimpleNamespace(
            list=lambda pod_id, limit=1000: {"items": []}, delete=deleter("WORKFLOW")
        ),
        schedules=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        surfaces=SimpleNamespace(list=lambda pod_id, limit=100: {"items": []}),
        apps=SimpleNamespace(list=lambda pod_id, limit=1000: {"items": []}),
        files=SimpleNamespace(
            tree=lambda pod_id, root_path="/", files_per_directory=20: {
                "tree": {"path": "/", "name": "/", "kind": "FOLDER", "children": []}
            }
        ),
    )


def test_a_first_import_records_its_parts_under_the_bundle_key(tmp_path: Path):
    installs = FakeInstalls()
    deleted: list[tuple[str, str]] = []
    _bundle(tmp_path)

    result = import_pod_bundle(
        _client(installs, deleted), pod_id="pod_1", source_dir=tmp_path
    )

    assert result["bundle_key"] == "support-inbox"
    assert result["recorded"] is True
    assert result["upgrade"] is None
    assert installs.recorded == [
        (
            "support-inbox",
            [{"kind": "TABLE", "name": "tickets", "origin": "created"}],
            "2.0.0",
        )
    ]
    assert installs.uninstalls == [], "a first install removes nothing"
    assert deleted == []


def test_a_record_the_server_refuses_is_a_warning_not_a_failure(tmp_path: Path):
    installs = FakeInstalls(
        record_error=LemmaAPIError(status_code=400, message="unknown part")
    )
    _bundle(tmp_path, version=None)

    result = import_pod_bundle(
        _client(installs, []), pod_id="pod_1", source_dir=tmp_path
    )

    assert result["ok"] is True
    assert result["recorded"] is False
    assert any("recording it as bundle" in note for note in result["warnings"])


_PREVIOUS = {
    "bundle_key": "support-inbox",
    "version": "1.0.0",
    "part_count": 5,
    "parts": [
        {"kind": "TABLE", "name": "tickets", "origin": "created"},
        {"kind": "FUNCTION", "name": "old_triage", "origin": "created"},
        {"kind": "TABLE", "name": "old_log", "origin": "created"},
        {"kind": "AGENT", "name": "edited_agent", "origin": "created"},
        {"kind": "SCHEDULE", "name": "nightly", "origin": "created"},
    ],
}

#: The server's uninstall plan for the whole install; the CLI acts only on the
#: dropped parts' rows of it.
_PLAN = [
    {
        "kind": "SCHEDULE",
        "name": "nightly",
        "action": "KEEP",
        "reason": "a schedule is not removed with its bundle",
    },
    {
        "kind": "AGENT",
        "name": "edited_agent",
        "action": "KEEP",
        "reason": "the agent was changed after the bundle installed it",
    },
    {
        "kind": "FUNCTION",
        "name": "old_triage",
        "action": "DELETE",
        "reason": "created by this bundle and unchanged since",
    },
    {
        "kind": "TABLE",
        "name": "old_log",
        "action": "DETACH",
        "reason": "kept with its rows",
    },
    {
        "kind": "TABLE",
        "name": "tickets",
        "action": "DETACH",
        "reason": "kept with its rows",
    },
]


def test_an_upgrade_removes_only_what_the_server_would_and_the_bundle_dropped(
    tmp_path: Path,
):
    installs = FakeInstalls(installed=_PREVIOUS, plan_steps=_PLAN)
    deleted: list[tuple[str, str]] = []
    confirm = Confirm()
    _bundle(tmp_path)

    result = import_pod_bundle(
        _client(installs, deleted),
        pod_id="pod_1",
        source_dir=tmp_path,
        confirm_removal=confirm,
    )

    assert confirm.shown == [["function 'old_triage'"]]
    # Planned, confirmed, then planned again right before removing.
    assert installs.uninstalls == [{"drop_data": False, "dry_run": True}] * 2
    assert deleted == [("FUNCTION", "old_triage")], (
        "tickets is still in the bundle; the edited agent and the schedule stay"
    )
    assert result["upgrade"] == {
        "removed": ["FUNCTION:old_triage"],
        "detached": ["TABLE:old_log"],
        "kept": [
            "SCHEDULE:nightly (a schedule is not removed with its bundle)",
            "AGENT:edited_agent (the agent was changed after the bundle installed it)",
        ],
    }
    assert any("--drop-data" in note for note in result["warnings"])
    # Every dropped part dealt with is no longer the bundle's: a later
    # `uninstall --drop-data` must not drop the detached table.
    assert installs.forgotten == [
        (
            "support-inbox",
            [
                {"kind": "SCHEDULE", "name": "nightly"},
                {"kind": "AGENT", "name": "edited_agent"},
                {"kind": "FUNCTION", "name": "old_triage"},
                {"kind": "TABLE", "name": "old_log"},
            ],
        )
    ]


def test_a_part_whose_removal_failed_stays_recorded(tmp_path: Path):
    installs = FakeInstalls(installed=_PREVIOUS, plan_steps=_PLAN)
    client = _client(installs, [])

    def refuse(pod_id, name):
        raise LemmaAPIError(status_code=403, message="not yours")

    client.functions.delete = refuse
    _bundle(tmp_path)

    result = import_pod_bundle(
        client, pod_id="pod_1", source_dir=tmp_path, confirm_removal=Confirm()
    )

    [(_key, forgotten)] = installs.forgotten
    assert {"kind": "FUNCTION", "name": "old_triage"} not in forgotten
    assert any("old_triage" in label for label in result["upgrade"]["kept"])


def test_an_import_names_the_edited_parts_it_overwrites():
    previous = {
        "parts": [
            {"kind": "FUNCTION", "name": "own", "origin": "created", "edited": False},
            {
                "kind": "FUNCTION",
                "name": "changed",
                "origin": "created",
                "edited": True,
            },
            {"kind": "AGENT", "name": "gone", "origin": "adopted", "edited": None},
        ]
    }

    assert edited_parts(previous) == [("FUNCTION", "changed")]
    assert edited_parts(None) == []
    assert "overwrites" in overwrite_note("FUNCTION", "changed")


def test_drop_data_deletes_a_dropped_table_the_server_plans_to_delete(tmp_path: Path):
    plan = [
        dict(step, action="DELETE") if step["name"] == "old_log" else step
        for step in _PLAN
    ]
    installs = FakeInstalls(installed=_PREVIOUS, plan_steps=plan)
    deleted: list[tuple[str, str]] = []
    confirm = Confirm()
    _bundle(tmp_path)

    result = import_pod_bundle(
        _client(installs, deleted),
        pod_id="pod_1",
        source_dir=tmp_path,
        drop_data=True,
        confirm_removal=confirm,
    )

    assert installs.uninstalls == [{"drop_data": True, "dry_run": True}] * 2
    assert "table 'old_log' and all its rows" in confirm.shown[0]
    assert ("TABLE", "old_log") in deleted
    assert ("TABLE", "tickets") not in deleted
    assert "TABLE:old_log" in result["upgrade"]["removed"]


def test_a_dry_run_previews_the_upgrade_and_changes_nothing(tmp_path: Path):
    installs = FakeInstalls(installed=_PREVIOUS, plan_steps=_PLAN)
    deleted: list[tuple[str, str]] = []
    _bundle(tmp_path)

    result = import_pod_bundle(
        _client(installs, deleted), pod_id="pod_1", source_dir=tmp_path, dry_run=True
    )

    assert result["upgrade"] == {
        "remove": ["FUNCTION:old_triage"],
        "detach": ["TABLE:old_log"],
        "keep": [
            "AGENT:edited_agent (the agent was changed after the bundle installed it)"
        ],
    }
    assert deleted == [] and installs.recorded == []


def test_an_unconfirmed_upgrade_removes_and_forgets_nothing(tmp_path: Path):
    """A bundle is known by its pod.json name alone: an unrelated bundle of the
    same name must not delete the first one's parts unasked."""
    installs = FakeInstalls(installed=_PREVIOUS, plan_steps=_PLAN)
    deleted: list[tuple[str, str]] = []
    _bundle(tmp_path)

    declined = import_pod_bundle(
        _client(installs, deleted),
        pod_id="pod_1",
        source_dir=tmp_path,
        confirm_removal=Confirm(answer=False),
    )
    unasked = import_pod_bundle(
        _client(installs, deleted), pod_id="pod_1", source_dir=tmp_path
    )

    assert deleted == [] and installs.forgotten == []
    for result in (declined, unasked):
        assert result["upgrade"]["removed"] == []
        assert (
            "FUNCTION:old_triage (removal not confirmed)" in (result["upgrade"]["kept"])
        )
        assert any("--yes" in note for note in result["warnings"])


def test_a_part_edited_after_the_removal_was_confirmed_is_kept(tmp_path: Path):
    replan = [
        dict(step, action="KEEP", reason="the function was changed")
        if step["name"] == "old_triage"
        else step
        for step in _PLAN
    ]
    installs = FakeInstalls(installed=_PREVIOUS, plan_steps=_PLAN, replan_steps=replan)
    deleted: list[tuple[str, str]] = []
    _bundle(tmp_path)

    result = import_pod_bundle(
        _client(installs, deleted),
        pod_id="pod_1",
        source_dir=tmp_path,
        confirm_removal=Confirm(),
    )

    assert deleted == []
    assert "FUNCTION:old_triage (the function was changed)" in result["upgrade"]["kept"]


def test_a_part_planned_for_deletion_only_after_the_question_is_kept(tmp_path: Path):
    replan = [
        dict(step, action="DELETE") if step["name"] == "edited_agent" else step
        for step in _PLAN
    ]
    installs = FakeInstalls(installed=_PREVIOUS, plan_steps=_PLAN, replan_steps=replan)
    deleted: list[tuple[str, str]] = []
    _bundle(tmp_path)

    result = import_pod_bundle(
        _client(installs, deleted),
        pod_id="pod_1",
        source_dir=tmp_path,
        confirm_removal=Confirm(),
    )

    assert deleted == [("FUNCTION", "old_triage")]
    assert (
        "AGENT:edited_agent (not in the confirmed list)" in (result["upgrade"]["kept"])
    )
    [(_key, forgotten)] = installs.forgotten
    assert {"kind": "AGENT", "name": "edited_agent"} not in forgotten


def _existing_tickets_client(installs: FakeInstalls) -> FakeClient:
    """A pod that already has a `tickets` table, without the bundle's column."""
    client = _client(installs, [])
    client.tables = SimpleNamespace(
        list=lambda pod_id, limit=1000: {"items": [{"name": "tickets"}]},
        get=lambda pod_id, name: {
            "name": name,
            "columns": [{"name": "body", "type": "TEXT"}],
            "config": {},
        },
        update=lambda pod_id, name, payload: {"name": name},
        add_column=lambda pod_id, name, request: None,
        remove_column=lambda pod_id, name, column: None,
    )
    return client


def test_the_pods_own_table_rewritten_by_an_import_stays_adopted(tmp_path: Path):
    """Adding a column to a hand-built table does not make it the bundle's:
    an uninstall --drop-data would otherwise drop it and all its rows."""
    installs = FakeInstalls()
    _bundle(tmp_path)

    result = import_pod_bundle(
        _existing_tickets_client(installs), pod_id="pod_1", source_dir=tmp_path
    )

    assert result["summary"]["tables"] == ["updated:tickets"]
    assert installs.recorded[0][1] == [
        {"kind": "TABLE", "name": "tickets", "origin": "adopted"}
    ]


def test_a_table_the_bundle_made_earlier_stays_the_bundles(tmp_path: Path):
    installs = FakeInstalls(
        installed={
            "bundle_key": "support-inbox",
            "parts": [{"kind": "TABLE", "name": "tickets", "origin": "created"}],
        }
    )
    _bundle(tmp_path)

    import_pod_bundle(
        _existing_tickets_client(installs), pod_id="pod_1", source_dir=tmp_path
    )

    assert installs.recorded[0][1] == [
        {"kind": "TABLE", "name": "tickets", "origin": "created"}
    ]


# -- commands --------------------------------------------------------------------


@pytest.fixture
def installs(patch_run):
    fake = FakeInstalls(
        installed={
            "bundle_key": "support-inbox",
            "version": "1.0.0",
            "part_count": 1,
            "updated_at": "2026-11-28T09:00:00Z",
            "parts": [{"kind": "FUNCTION", "name": "triage", "origin": "created"}],
        },
        plan_steps=[
            {
                "kind": "FUNCTION",
                "name": "triage",
                "action": "DELETE",
                "reason": "created by this bundle and unchanged since",
            }
        ],
    )
    state = SimpleNamespace(
        config={"defaults": {"pod_id": POD_UUID}}, output="pretty", server="local"
    )
    patch_run(pods, client=SimpleNamespace(bundle_installs=fake), state=state)
    return fake


def test_installed_lists_the_pods_bundles(installs):
    result = runner.invoke(app, ["pods", "installed"], env={"COLUMNS": "200"})

    assert result.exit_code == 0, result.output
    assert "support-inbox" in result.stdout


def test_installed_with_a_key_shows_its_parts_as_json(installs):
    result = runner.invoke(app, ["--json", "pods", "installed", "support-inbox"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["parts"][0]["name"] == "triage"


def test_uninstall_dry_run_only_plans(installs):
    result = runner.invoke(
        app, ["--json", "pods", "uninstall", "support-inbox", "--dry-run"]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["steps"][0]["status"] == "PLANNED"
    assert installs.uninstalls == [{"drop_data": False, "dry_run": True}]


def test_uninstall_plans_then_removes_with_yes(installs):
    result = runner.invoke(
        app, ["pods", "uninstall", "support-inbox", "--drop-data", "--yes"]
    )

    assert result.exit_code == 0, result.output
    assert installs.uninstalls == [
        {"drop_data": True, "dry_run": True},
        {"drop_data": True, "dry_run": False},
    ]
    assert "Uninstalled" in result.stdout


def test_import_drop_data_without_yes_in_a_pipe_imports_nothing(installs, tmp_path):
    _bundle(tmp_path)

    result = runner.invoke(app, ["pods", "import", str(tmp_path), "--drop-data"])

    assert result.exit_code != 0
    assert "--yes" in result.output
    assert installs.recorded == [] and installs.uninstalls == []


def test_uninstall_without_yes_in_a_pipe_removes_nothing(installs):
    result = runner.invoke(app, ["pods", "uninstall", "support-inbox"])

    assert result.exit_code != 0
    assert installs.uninstalls == [{"drop_data": False, "dry_run": True}]


def test_installed_claim_all_hands_adopted_parts_to_the_bundle(installs):
    result = runner.invoke(
        app, ["--json", "pods", "installed", "claim", "support-inbox", "--all"]
    )

    assert result.exit_code == 0, result.output
    assert installs.claims == [("support-inbox", [], True)]
    assert json.loads(result.stdout)["parts"][0]["origin"] == "created"


def test_installed_claim_names_parts_as_kind_and_name(installs):
    result = runner.invoke(
        app,
        [
            "pods",
            "installed",
            "claim",
            "support-inbox",
            "--part",
            "function:triage",
            "--part",
            "TABLE:tickets",
        ],
        env={"COLUMNS": "200"},
    )

    assert result.exit_code == 0, result.output
    assert installs.claims == [
        (
            "support-inbox",
            [
                {"kind": "FUNCTION", "name": "triage"},
                {"kind": "TABLE", "name": "tickets"},
            ],
            False,
        )
    ]
    assert "Claimed" in result.stdout


@pytest.mark.parametrize(
    "args",
    [
        ["claim", "support-inbox"],
        ["claim", "support-inbox", "--all", "--part", "TABLE:tickets"],
        ["claim", "support-inbox", "--part", "tickets"],
        ["claim", "support-inbox", "--part", "MACHINE:box"],
        ["claim", "--all"],
        ["support-inbox", "--all"],
    ],
)
def test_installed_claim_refuses_an_unclear_request(installs, args):
    result = runner.invoke(app, ["pods", "installed", *args])

    assert result.exit_code != 0
    assert installs.claims == []


class _Refusing(FakeInstalls):
    """Refuses a record naming a part the pod lacks, as the server does."""

    def record_parts(self, pod_id, key, parts, *, version=None, digest=None, forget=()):
        names = {p["name"] for p in parts}
        if "ghost" in names:
            raise LemmaAPIError(
                status_code=400,
                message="This pod has no function 'ghost'",
                code="BUNDLE_INSTALL_PART_UNKNOWN",
                details={"missing": ["function 'ghost'"]},
            )
        return super().record_parts(pod_id, key, parts, version=version)


def test_a_record_refused_for_one_missing_part_records_the_rest():
    installs = _Refusing()
    pod_sdk = SimpleNamespace(
        bundle_installs=SimpleNamespace(
            record_parts=lambda key, parts, version=None: installs.record_parts(
                "pod", key, parts, version=version
            )
        )
    )

    note = record_install(
        pod_sdk,
        "support-inbox",
        [
            {"kind": "TABLE", "name": "tickets", "origin": "created"},
            {"kind": "FUNCTION", "name": "ghost", "origin": "created"},
        ],
        version="2.0.0",
    )

    assert installs.recorded == [
        (
            "support-inbox",
            [{"kind": "TABLE", "name": "tickets", "origin": "created"}],
            "2.0.0",
        )
    ]
    assert note is not None and "function 'ghost'" in note


def test_a_record_that_fails_outright_is_said_loudly(tmp_path: Path):
    installs = FakeInstalls(
        record_error=LemmaAPIError(status_code=503, message="unavailable")
    )
    _bundle(tmp_path, version=None)

    result = import_pod_bundle(
        _client(installs, []), pod_id="pod_1", source_dir=tmp_path
    )

    [note] = [n for n in result["warnings"] if "RECORDING FAILED" in n]
    assert "lemma pods installed claim support-inbox" in note


def test_an_import_that_stops_part_way_records_what_it_wrote(tmp_path: Path):
    """A failure after the table landed leaves it in the pod: it is recorded
    as the bundle's, so importing again finishes it."""
    installs = FakeInstalls()
    _bundle(tmp_path)
    agent = tmp_path / "agents" / "helper"
    agent.mkdir(parents=True)
    (agent / "helper.json").write_text(
        json.dumps({"name": "helper", "instruction": "Help."}), "utf-8"
    )
    client = _client(installs, [])

    def refuse(pod_id, payload):
        raise LemmaAPIError(status_code=500, message="boom")

    client.agents.create = refuse

    with pytest.raises(LemmaAPIError):
        import_pod_bundle(client, pod_id="pod_1", source_dir=tmp_path)

    assert installs.recorded == [
        (
            "support-inbox",
            [{"kind": "TABLE", "name": "tickets", "origin": "created"}],
            None,
        )
    ]


def test_held_table_grants_are_read_off_the_replace():
    assert held_table_grants(
        {"waiting": [{"resource_name": "later", "permission_ids": ["x"]}]}
    ) == ["later"]
    assert held_table_grants({"grants": []}) == []
    assert held_table_grants(None) == []
